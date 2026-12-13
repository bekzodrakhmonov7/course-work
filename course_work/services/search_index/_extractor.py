"""Docling-based text extraction + HybridChunker for all supported formats.

Turns a page's HTML or an attachment's bytes into passage texts. An empty list
means "there is no text here" (an empty page); a file Docling cannot read, or
of a type it has no reading for, raises ExtractionError, so the two are never
confused.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from course_work.config import get_settings
from course_work.services.indexing_settings import PassageSize


class ExtractionError(Exception):
    """Text could not be extracted from content that should have had some."""


# Lazy imports (expensive to create; cached below)
_converter: Any = None
_page_converter: Any = None
# By passage size in tokens.
_chunkers: dict[int, Any] = {}


def _get_converter() -> Any:
    """The converter every attachment is read by."""
    global _converter
    if _converter is None:
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.datamodel.settings import settings as docling_settings
        from docling.document_converter import DocumentConverter, PdfFormatOption

        # Read from the folder `docling-tools models download` fills at installation, never fetched while the wiki
        # runs. OCR is off: it would need models of its own, and a scan is told to its editor as holding no text.
        pipeline_options = PdfPipelineOptions(
            do_ocr=False,
            artifacts_path=docling_settings.artifacts_path or docling_settings.cache_dir / "models",
        )
        _converter = DocumentConverter(
            allowed_formats=[
                InputFormat.PDF, InputFormat.DOCX, InputFormat.XLSX, InputFormat.PPTX, InputFormat.HTML, InputFormat.MD
            ],
            format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)},
        )
    return _converter


def _get_page_converter() -> Any:
    """The converter a page's HTML is read by, and nothing else."""
    global _page_converter
    if _page_converter is None:
        from docling.backend.html_backend import HTMLDocumentBackend
        from docling.datamodel.backend_options import HTMLBackendOptions
        from docling.datamodel.base_models import InputFormat
        from docling.document_converter import DocumentConverter, FormatOption
        from docling.pipeline.simple_pipeline import SimplePipeline

        # Left to itself, Docling takes all that stands before a document's first heading for the furniture of a web
        # page (a menu, a banner) and the passages leave furniture out. A page of the wiki holds only what its
        # editor wrote, so its opening paragraph, list or table is text like the rest.
        # A converter of its own, since an attachment can be read as HTML too: Docling reads a file handed to it as
        # plain text, as JSON and YAML are, by what it holds, and one that holds a web page is still read as one.
        # Not Docling's `HTMLFormatOption`, which is this with one thing more: given any options, it adds to them
        # where the HTML lies, the temporary file here, and every relative link of the page is then resolved
        # against that folder. A link stays as its editor wrote it.
        page_html = FormatOption(
            pipeline_cls=SimplePipeline,
            backend=HTMLDocumentBackend,
            backend_options=HTMLBackendOptions(infer_furniture=False),
        )
        _page_converter = DocumentConverter(
            allowed_formats=[InputFormat.HTML], format_options={InputFormat.HTML: page_html}
        )
    return _page_converter


def _get_chunker(tokens: int) -> Any:
    if tokens not in _chunkers:
        from docling_core.transforms.chunker import HybridChunker
        from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer
        from huggingface_hub import constants

        # Without it, huggingface_hub asks huggingface.co once a day for the list of AI agents it names in its
        # requests, even for a file read from the cache.
        constants.HF_HUB_OFFLINE = True
        settings = get_settings()
        # `ai_chunk_tokenizer` is a model name; the class itself wants a loaded tokenizer. It was fetched at
        # installation and is read offline.
        tokenizer = HuggingFaceTokenizer.from_pretrained(
            model_name=settings.ai_chunk_tokenizer,
            max_tokens=tokens,
            local_files_only=True,
        )
        _chunkers[tokens] = HybridChunker(tokenizer=tokenizer)
    return _chunkers[tokens]


def _docling_convert(path: Path, page: bool) -> Any:
    """Run Docling DocumentConverter on a file path and return the DoclingDocument."""
    converter = _get_page_converter() if page else _get_converter()
    result = converter.convert(str(path))
    return result.document


def _chunk_document(doc: Any, size: PassageSize) -> list[str]:
    """Run HybridChunker on a DoclingDocument and return chunk texts."""
    chunker = _get_chunker(size.tokens)
    chunks = [chunk.text for chunk in chunker.chunk(doc) if chunk.text]
    return _apply_overlap(chunks, size.overlap)


def _apply_overlap(chunks: list[str], overlap: int) -> list[str]:
    """Add overlap between adjacent chunks by prepending the tail of the previous chunk.

    HybridChunker doesn't support overlap natively, so we post-process:
    for each chunk after the first, prepend the last `overlap` characters
    of the previous chunk (approximating token overlap as char overlap).
    """
    if overlap <= 0 or len(chunks) < 2:
        return chunks
    # Convert token overlap to approximate char overlap (~4 chars/token)
    overlap_chars = overlap * 4
    result = [chunks[0]]
    for i in range(1, len(chunks)):
        prev_tail = chunks[i - 1][-overlap_chars:]
        result.append(prev_tail + " " + chunks[i])
    return result


def _write_temp(content: bytes | str, suffix: str) -> Path:
    """Write content to a temp file and return the path."""
    # Text is written as UTF-8 (the page skeleton declares it); the platform
    # default would garble non-ASCII text on Windows.
    text_mode = isinstance(content, str)
    with tempfile.NamedTemporaryFile(
        suffix=suffix, delete=False, mode="w" if text_mode else "wb", encoding="utf-8" if text_mode else None
    ) as f:
        f.write(content)
        return Path(f.name)


def _cleanup(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _convert_and_chunk(
    content: bytes | str, suffix: str, what: str, size: PassageSize, page: bool = False
) -> list[str]:
    """Run Docling over `content` as a temp file, as a page's HTML where `page` and as an attachment otherwise; any
    Docling failure becomes ExtractionError."""
    # A model that is not in place is the wiki's failure, not the content's: raised as itself, the version waits
    # and is tried again (ADR 0013).
    _get_chunker(size.tokens)
    if suffix == ".pdf":
        from docling.datamodel.base_models import InputFormat

        _get_converter().initialize_pipeline(InputFormat.PDF)
    path = _write_temp(content, suffix)
    try:
        return _chunk_document(_docling_convert(path, page), size)
    except Exception as exc:
        raise ExtractionError(f"Docling could not read {what}: {type(exc).__name__}") from exc
    finally:
        _cleanup(path)


# How Docling is handed the bytes of each searchable attachment type: the
# suffix of the temporary file. This says how to read text, not which types are
# searchable: the table of attachment types says that, and the search index
# hands the extractor nothing else.
# txt and csv go in as .md because Docling's DocumentConverter does not have
# default pipeline options for those formats (crashes on init).
_SUFFIX_FOR_BYTES = {
    "application/pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "text/markdown": ".md",
    "text/plain": ".md",
    "text/csv": ".md",
}

# Decoded as UTF-8 first and handed to Docling as plain text.
_READ_AS_TEXT = {"application/json", "application/x-yaml"}


class DoclingExtractor:
    """The production extractor: Docling conversion followed by HybridChunker."""

    def html(self, html: str, size: PassageSize = PassageSize()) -> list[str]:
        """Passage texts for a page's Tiptap HTML, of `size`: all the page says, what stands before its first
        heading included. The page's title is never part of them."""
        # Wrap in a minimal HTML skeleton so Docling treats it as a valid document
        full_html = f"<!DOCTYPE html><html><head><meta charset='utf-8'></head><body>{html}</body></html>"
        return _convert_and_chunk(full_html, ".html", "page HTML", size, page=True)

    def file(
        self, content: bytes, content_type: str, filename: str = "", size: PassageSize = PassageSize()
    ) -> list[str]:
        """Passage texts for an attachment's bytes, of a type there is a reading for, of `size`."""
        content_type = content_type.lower().split(";")[0].strip()
        what = filename or "attachment"

        if content_type in _READ_AS_TEXT:
            return _convert_and_chunk(content.decode("utf-8", errors="replace"), ".txt", what, size)

        suffix = _SUFFIX_FOR_BYTES.get(content_type)
        if suffix is None:
            raise ExtractionError(f"No reading for {what} ({content_type})")
        return _convert_and_chunk(content, suffix, what, size)
