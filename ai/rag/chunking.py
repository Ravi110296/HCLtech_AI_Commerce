"""Section-aware policy document chunking with configurable token overlap."""

from __future__ import annotations

import re
from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter

from ai.rag.schemas import DocumentPage

_MD_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
_SECTION_LABEL_RE = re.compile(r"^(?:Section\s*:\s*|(?:\d+(?:\.\d+)*)\s+)([A-Z][^\n]{2,80})$")


@dataclass(frozen=True)
class TextChunk:
    """Section-preserving chunk prior to embedding."""

    section: str
    text: str
    page_number: int | None
    token_count: int
    chunk_index: int


def approximate_token_count(text: str) -> int:
    """Estimate token count consistently without external tokenizer network downloads."""
    words = text.split()
    return max(1, int(round(len(words) * 1.25)))


def _detect_heading(line: str) -> str | None:
    stripped = line.strip()
    if not stripped:
        return None
    md_match = _MD_HEADING_RE.match(stripped)
    if md_match:
        return md_match.group(2).strip()
    sec_match = _SECTION_LABEL_RE.match(stripped)
    if sec_match and not stripped.endswith("."):
        return sec_match.group(1).strip()
    return None


def _split_pages_into_sections(
    pages: list[DocumentPage], default_section: str = "General"
) -> list[tuple[str, str, int | None]]:
    """Group page lines under their active section heading while preserving page numbers."""
    sections: list[tuple[str, str, int | None]] = []
    current_section = default_section

    for page in pages:
        current_lines: list[str] = []
        for line in page.text.split("\n"):
            heading = _detect_heading(line)
            if heading:
                if current_lines:
                    body = "\n".join(current_lines).strip()
                    if body:
                        sections.append((current_section, body, page.page_number))
                    current_lines = []
                current_section = heading
            else:
                current_lines.append(line)

        if current_lines:
            body = "\n".join(current_lines).strip()
            if body:
                sections.append((current_section, body, page.page_number))

    return sections


def chunk_document_pages(
    pages: list[DocumentPage],
    *,
    chunk_size_tokens: int = 200,
    chunk_overlap_tokens: int = 35,
    default_section: str = "Overview",
) -> list[TextChunk]:
    """Split pages into overlapping section-aware chunks keeping section headings intact."""
    sections = _split_pages_into_sections(pages, default_section=default_section)
    # Approximate ~4.5 chars per token for RecursiveCharacterTextSplitter sizing
    max_chars = max(200, int(chunk_size_tokens * 4.5))
    overlap_chars = max(0, min(max_chars // 2, int(chunk_overlap_tokens * 4.5)))

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_chars,
        chunk_overlap=overlap_chars,
        separators=["\n\n", "\n", ". ", " ", ""],
    )

    chunks: list[TextChunk] = []
    chunk_idx = 0

    for section_name, body, page_number in sections:
        sub_texts = splitter.split_text(body)
        for sub in sub_texts:
            cleaned_sub = sub.strip()
            if not cleaned_sub:
                continue
            # Keep the section heading attached to every chunk
            chunk_text = f"Section: {section_name}\n{cleaned_sub}"
            chunks.append(
                TextChunk(
                    section=section_name,
                    text=chunk_text,
                    page_number=page_number,
                    token_count=approximate_token_count(chunk_text),
                    chunk_index=chunk_idx,
                )
            )
            chunk_idx += 1

    return chunks
