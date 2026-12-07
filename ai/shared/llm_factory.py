"""LLM client abstraction and Gemini adapter with structured validation & retry."""

from __future__ import annotations

import json
import re
import time
from typing import Protocol, TypeVar

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError as PydanticValidationError

from ai.shared.config import AISettings, get_settings
from ai.shared.exceptions import LLMUnavailableError
from ai.shared.logging_utils import get_logger, mask_pii

T = TypeVar("T", bound=BaseModel)
logger = get_logger(__name__)

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)


class LLMClientProtocol(Protocol):
    """Protocol implemented by GeminiLLMClient and unit-test mocks."""

    def invoke_structured(
        self, system_prompt: str, user_prompt: str, schema: type[T]
    ) -> T:
        """Return a validated Pydantic instance from the LLM."""

    def invoke_text(self, system_prompt: str, user_prompt: str) -> str:
        """Return a plain-text response from the LLM."""


def extract_json_payload(raw_text: str) -> str:
    """Strip markdown code fences if present and return the JSON payload string."""
    match = _JSON_FENCE_RE.search(raw_text)
    if match:
        return match.group(1).strip()
    return raw_text.strip()


class GeminiLLMClient:
    """Google Gemini chat adapter built on langchain-google-genai."""

    def __init__(self, settings: AISettings | None = None) -> None:
        self.settings = settings or get_settings()
        if not self.settings.google_api_key:
            raise LLMUnavailableError(
                "GOOGLE_API_KEY / GEMINI_API_KEY is not configured."
            )

        from langchain_google_genai import ChatGoogleGenerativeAI

        self._model = ChatGoogleGenerativeAI(
            model=self.settings.llm_model,
            google_api_key=self.settings.google_api_key,
            temperature=self.settings.llm_temperature,
            timeout=self.settings.llm_timeout_seconds,
            max_retries=self.settings.llm_max_retries,
        )

    def invoke_text(self, system_prompt: str, user_prompt: str) -> str:
        """Invoke the LLM with masked prompts and return plain text."""
        safe_user = mask_pii(user_prompt)
        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=safe_user),
        ]
        response = None
        for attempt in range(2):
            try:
                response = self._model.invoke(messages)
                break
            except Exception as exc:
                err_txt = str(exc)
                if attempt == 0 and ("503" in err_txt or "UNAVAILABLE" in err_txt):
                    logger.warning("Transient Gemini 503 error; retrying once...")
                    time.sleep(1.0)
                    continue
                logger.warning("Gemini text invocation failed: %s", type(exc).__name__)
                raise LLMUnavailableError(f"LLM invocation failed: {exc}") from exc

        content = getattr(response, "content", response)
        if isinstance(content, list):
            parts = [
                part.get("text", "") if isinstance(part, dict) else str(part)
                for part in content
            ]
            return "".join(parts).strip()
        return str(content).strip()

    def invoke_structured(
        self, system_prompt: str, user_prompt: str, schema: type[T]
    ) -> T:
        """Invoke the LLM and validate JSON output against `schema` with one retry."""
        safe_user = mask_pii(user_prompt)
        schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=True)
        augmented_system = (
            f"{system_prompt}\n\n"
            "Respond ONLY with valid JSON matching this JSON schema:\n"
            f"{schema_json}"
        )

        last_error: Exception | None = None
        attempts = 1 + self.settings.llm_max_retries
        prompt_to_send = safe_user

        for attempt in range(attempts):
            raw = self.invoke_text(augmented_system, prompt_to_send)
            cleaned = extract_json_payload(raw)
            try:
                return schema.model_validate_json(cleaned)
            except (PydanticValidationError, ValueError) as exc:
                last_error = exc
                logger.warning(
                    "Structured output validation failed on attempt %d/%d: %s",
                    attempt + 1,
                    attempts,
                    exc,
                )
                prompt_to_send = (
                    f"{safe_user}\n\n"
                    f"Your previous output was invalid JSON or failed schema validation ({exc}). "
                    "Return ONLY valid JSON matching the schema."
                )

        raise LLMUnavailableError(
            f"LLM returned invalid structured output after {attempts} attempt(s): {last_error}"
        )


def build_default_llm_client(
    settings: AISettings | None = None,
) -> LLMClientProtocol | None:
    """Return a GeminiLLMClient if an API key is configured, else None for safe fallback."""
    resolved = settings or get_settings()
    if not resolved.google_api_key:
        return None
    try:
        return GeminiLLMClient(resolved)
    except LLMUnavailableError:
        return None
