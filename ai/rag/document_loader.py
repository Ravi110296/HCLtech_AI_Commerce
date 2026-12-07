"""PDF and Markdown policy document loader with deterministic content hashing."""

from __future__ import annotations

import hashlib
from pathlib import Path

from pypdf import PdfReader

from ai.rag.schemas import DocumentPage
from ai.shared.exceptions import ValidationError


def normalize_text(text: str) -> str:
    """Normalize line endings and whitespace identically across ingestion and query."""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in cleaned.split("\n")]
    return "\n".join(lines).strip()


def compute_content_hash(pages: list[DocumentPage]) -> str:
    """Compute SHA-256 hash over normalized document text for idempotency."""
    joined = "\n\n".join(normalize_text(page.text) for page in pages)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def load_policy_document(document_path: str | Path) -> list[DocumentPage]:
    """Load an approved Markdown, text, or PDF policy document into DocumentPages."""
    path = Path(document_path)
    if not path.exists() or not path.is_file():
        raise ValidationError(f"Policy document not found: {path}")

    suffix = path.suffix.lower()
    if suffix in {".md", ".markdown", ".txt"}:
        text = normalize_text(path.read_text(encoding="utf-8"))
        if not text:
            raise ValidationError(f"Policy document is empty: {path}")
        return [DocumentPage(text=text, page_number=None)]

    if suffix == ".pdf":
        reader = PdfReader(str(path))
        pages: list[DocumentPage] = []
        for idx, page in enumerate(reader.pages, start=1):
            extracted = normalize_text(page.extract_text() or "")
            if extracted:
                pages.append(DocumentPage(text=extracted, page_number=idx))
        if not pages:
            raise ValidationError(f"No extractable text found in PDF: {path}")
        return pages

    raise ValidationError(
        f"Unsupported document format '{suffix}'. Supported formats: PDF, Markdown (.md), TXT."
    )
