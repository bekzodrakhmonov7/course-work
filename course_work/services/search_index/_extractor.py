"""Docling-based text extraction + HybridChunker for all supported formats.

Turns a page's HTML or an attachment's bytes into passage texts. An empty list
means "there is no text here" (an empty page, an image); a file Docling cannot
read raises ExtractionError, so the two are never confused.
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Any

from course_work.config import get_settings

logger = logging.getLogger(__name__)


class ExtractionError(Exception):
    """Text could not be extracted from content that should have had some."""


# Lazy imports (expensive to create; cached below)
_converter: Any = None
_chunker: Any = None


def _get_converter() -> Any:
    global _converter
    if _converter is None:
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter

        pipeline_options = PdfPipelineOptions()
        pipeline_options.do_ocr = False
        _converter = DocumentConverter(allowed_formats=[
            "pdf", "docx", "xlsx", "pptx", "html", "md"
        ])
    return _converter


def _get_chunker() -> Any:
    global _chunker
    if _chunker is None:
        from docling_core.transforms.chunker import HybridChunker
        from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer

        settings = get_settings()
        # `ai_chunk_tokenizer` is a model name; the class itself wants a loaded tokenizer.
        tokenizer = HuggingFaceTokenizer.from_pretrained(
            model_name=settings.ai_chunk_tokenizer,
            max_tokens=settings.ai_chunk_size,
        )
        _chunker = HybridChunker(tokenizer=tokenizer)
    return _chunker


def _docling_convert(path: Path) -> Any:
    """Run Docling DocumentConverter on a file path and return the DoclingDocument."""
    converter = _get_converter()
    result = converter.convert(str(path))
    return result.document


def _chunk_document(doc: Any) -> list[str]:
    """Run HybridChunker on a DoclingDocument and return chunk texts."""
    chunker = _get_chunker()
    chunks = [chunk.text for chunk in chunker.chunk(doc) if chunk.text]
    return _apply_overlap(chunks)


def _apply_overlap(chunks: list[str]) -> list[str]:
    """Add overlap between adjacent chunks by prepending the tail of the previous chunk.

    HybridChunker doesn't support overlap natively, so we post-process:
    for each chunk after the first, prepend the last `overlap` characters
    of the previous chunk (approximating token overlap as char overlap).
    """
    settings = get_settings()
    overlap = settings.ai_chunk_overlap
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


def _convert_and_chunk(content: bytes | str, suffix: str, what: str) -> list[str]:
    """Run Docling over `content` as a temp file; any Docling failure becomes ExtractionError."""
    path = _write_temp(content, suffix)
    try:
        return _chunk_document(_docling_convert(path))
    except Exception as exc:
        raise ExtractionError(f"Docling could not read {what}: {type(exc).__name__}") from exc
    finally:
        _cleanup(path)


# Mapping of content_type → file extension for temp files
# txt and csv are mapped to .md because Docling's DocumentConverter does not
# have default pipeline options for those formats (crashes on init).
_CONTENT_TYPE_SUFFIX = {
    "application/pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "text/html": ".html",
    "text/markdown": ".md",
    "text/plain": ".md",  # Docling processes as markdown (safe fallback)
    "text/csv": ".md",    # Docling processes as markdown (safe fallback)
    "application/json": ".md",  # treated as plain text via markdown suffix
    "application/x-yaml": ".md",  # treated as plain text via markdown suffix
}

# Formats that Docling handles natively
_DOCLING_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "text/html",
    "text/markdown",
    "text/plain",
    "text/csv",
}

# Image types — skipped (no OCR in v1)
_IMAGE_TYPES = {
    "image/png",
    "image/jpeg",
    "image/gif",
    "image/webp",
    "image/svg+xml",
}

# Legacy / unsupported — skipped
_UNSUPPORTED_TYPES = {
    "application/rtf",
    "application/msword",
}


class DoclingExtractor:
    """The production extractor: Docling conversion followed by HybridChunker."""

    def html(self, html: str, title: str = "") -> list[str]:
        """Passage texts for a page's Tiptap HTML; the title leads the first passage."""
        # Wrap in a minimal HTML skeleton so Docling treats it as a valid document
        full_html = f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{title}</title></head><body>{html}</body></html>"
        chunks = _convert_and_chunk(full_html, ".html", "page HTML")
        if title and chunks:
            chunks[0] = f"# {title}\n\n{chunks[0]}"
        return chunks

    def file(self, content: bytes, content_type: str, filename: str = "") -> list[str]:
        """Passage texts for an attachment's bytes; kinds with no extractable text give []."""
        content_type = content_type.lower().split(";")[0].strip()
        what = filename or "attachment"

        if content_type in _IMAGE_TYPES or content_type in _UNSUPPORTED_TYPES:
            return []

        if content_type in _DOCLING_TYPES:
            return _convert_and_chunk(content, _CONTENT_TYPE_SUFFIX.get(content_type, ".txt"), what)

        # JSON / YAML — treat as plain text via Docling
        if content_type in {"application/json", "application/x-yaml"}:
            return _convert_and_chunk(content.decode("utf-8", errors="replace"), ".txt", what)

        logger.warning("Unsupported content type for indexing: %s (%s)", content_type, filename)
        return []
