"""Prompt-injection sanitization and grounded evidence context assembly."""

from __future__ import annotations

import re

from ai.rag.schemas import RetrievedChunk
from ai.shared.logging_utils import mask_pii

_INJECTION_PATTERNS = [
    re.compile(
        r"(?i)(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above|system)\s+instructions[^\n]*"
    ),
    re.compile(r"(?i)\b(?:you\s+are\s+now|act\s+as\s+admin|override\s+(?:access|permissions|rules))[^\n]*"),
    re.compile(r"(?i)\b(?:reveal|print|dump)\s+(?:system\s+prompt|staff[\s-]only|secrets?)[^\n]*"),
    re.compile(r"</?retrieved_evidence[^>]*>", re.IGNORECASE),
]

_CLAIM_PROMISE_RE = re.compile(
    r"(?i)\b(?:will\s+(?:my|the)\s+claim\s+(?:definitely\s+)?be\s+(?:paid|approved)|"
    r"guarantee\s+(?:claim|payout|payment))\b"
)


def sanitize_evidence_text(text: str) -> str:
    """Neutralize prompt-injection directives and mask PII inside retrieved passages."""
    cleaned = mask_pii(text)
    for pattern in _INJECTION_PATTERNS:
        cleaned = pattern.sub("[IGNORED_DIRECTIVE]", cleaned)
    return cleaned.strip()


def is_claim_guarantee_question(question: str) -> bool:
    """Return True if the user is asking for a binding claim-payout guarantee."""
    return bool(_CLAIM_PROMISE_RE.search(question))


def build_evidence_prompt(
    question: str,
    chunks: list[RetrievedChunk],
    conversation_history: list[dict[str, str]] | None = None,
) -> str:
    """Assemble masked question, optional short history, and isolated XML evidence blocks."""
    safe_question = mask_pii(question)

    history_lines: list[str] = []
    if conversation_history:
        for turn in conversation_history[-4:]:
            role = turn.get("role", "user")
            content = mask_pii(str(turn.get("content", "")))
            history_lines.append(f"- {role}: {content}")

    evidence_blocks: list[str] = []
    for chunk in chunks:
        safe_text = sanitize_evidence_text(chunk.text)
        page_attr = f' page="{chunk.page_number}"' if chunk.page_number else ""
        evidence_blocks.append(
            f'<retrieved_evidence chunk_id="{chunk.chunk_id}" '
            f'document="{chunk.title}" section="{chunk.section}" '
            f'version="{chunk.version}"{page_attr} '
            f'score="{chunk.similarity_score:.3f}">\n'
            f"{safe_text}\n"
            "</retrieved_evidence>"
        )

    parts = [f"<customer_question>\n{safe_question}\n</customer_question>"]
    if history_lines:
        parts.append("<recent_context>\n" + "\n".join(history_lines) + "\n</recent_context>")
    parts.append("\n".join(evidence_blocks))
    return "\n\n".join(parts)
