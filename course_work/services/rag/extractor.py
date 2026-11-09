"""Docling-based text extraction + HybridChunker for all supported formats."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Any

from course_work.config import get_settings

logger = logging.getLogger(__name__)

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
    mode = "w" if isinstance(content, str) else "wb"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False, mode=mode) as f:
        f.write(content)
        return Path(f.name)


def _cleanup(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def extract_and_chunk_html(html: str, title: str = "") -> list[str]:
    """Extract text chunks from Tiptap HTML content via Docling."""
    # Wrap in a minimal HTML skeleton so Docling treats it as a valid document
    full_html = f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{title}</title></head><body>{html}</body></html>"
    path = _write_temp(full_html, ".html")
    try:
        doc = _docling_convert(path)
        chunks = _chunk_document(doc)
        if title and chunks:
            chunks[0] = f"# {title}\n\n{chunks[0]}"
        return chunks
    except Exception:
        logger.exception("Docling extraction failed for page HTML")
        return []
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


def extract_and_chunk_bytes(content: bytes, content_type: str, filename: str = "") -> list[str]:
    """Extract text chunks from attachment bytes via Docling (or plain text fallback)."""
    content_type = content_type.lower().split(";")[0].strip()

    if content_type in _IMAGE_TYPES or content_type in _UNSUPPORTED_TYPES:
        return []

    suffix = _CONTENT_TYPE_SUFFIX.get(content_type, ".txt")

    if content_type in _DOCLING_TYPES:
        path = _write_temp(content, suffix)
        try:
            doc = _docling_convert(path)
            return _chunk_document(doc)
        except Exception:
            logger.exception("Docling extraction failed for %s", filename or "attachment")
            return []
        finally:
            _cleanup(path)

    # JSON / YAML — treat as plain text via Docling
    if content_type in {"application/json", "application/x-yaml"}:
        text = content.decode("utf-8", errors="replace")
        path = _write_temp(text, ".txt")
        try:
            doc = _docling_convert(path)
            return _chunk_document(doc)
        except Exception:
            logger.exception("Docling extraction failed for %s", filename or "attachment")
            return []
        finally:
            _cleanup(path)

    logger.warning("Unsupported content type for RAG indexing: %s (%s)", content_type, filename)
    return []
