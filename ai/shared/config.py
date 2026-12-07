"""Centralized runtime configuration loaded from environment variables."""

from __future__ import annotations

import os
from functools import lru_cache

from dotenv import load_dotenv
from pydantic import BaseModel, Field, model_validator


class AISettings(BaseModel):
    """Configuration for AI-A (Hybrid Advisor) and AI-B (Policy RAG)."""

    # LLM settings
    google_api_key: str | None = Field(default=None)
    llm_model: str = Field(default="gemini-3.5-flash-lite")
    llm_temperature: float = Field(default=0.0, ge=0.0, le=1.0)
    llm_timeout_seconds: float = Field(default=15.0, gt=0.0)
    llm_max_retries: int = Field(default=1, ge=0, le=3)

    # AI-A Hybrid Recommender settings
    advisor_content_weight: float = Field(default=0.80, ge=0.0, le=1.0)
    advisor_collaborative_weight: float = Field(default=0.20, ge=0.0, le=1.0)
    advisor_min_interactions_for_cf: int = Field(default=3, ge=1)
    advisor_max_recommendations: int = Field(default=5, ge=1, le=20)
    interaction_weights: dict[str, float] = Field(
        default_factory=lambda: {
            "viewed": 1.0,
            "compared": 2.0,
            "shortlisted": 3.0,
            "saved": 3.0,
            "quote_started": 4.0,
            "quote_saved": 4.0,
        }
    )

    # AI-B RAG & Embedding settings
    embedding_model_name: str = Field(
        default="sentence-transformers/all-MiniLM-L6-v2"
    )
    embedding_dimension: int = Field(default=384, ge=1)
    rag_chunk_size_tokens: int = Field(default=200, ge=50, le=512)
    rag_chunk_overlap_tokens: int = Field(default=35, ge=0, le=200)
    rag_top_k: int = Field(default=5, ge=1, le=20)
    rag_high_confidence_threshold: float = Field(default=0.55, ge=0.0, le=1.0)
    rag_medium_confidence_threshold: float = Field(default=0.48, ge=0.0, le=1.0)

    # Shared PostgreSQL connection string (optional until Person 2 wiring)
    database_url: str | None = Field(default=None)

    @model_validator(mode="after")
    def _validate_consistency(self) -> "AISettings":
        if self.rag_chunk_overlap_tokens >= self.rag_chunk_size_tokens:
            raise ValueError(
                "rag_chunk_overlap_tokens must be strictly smaller than rag_chunk_size_tokens."
            )
        if self.rag_medium_confidence_threshold > self.rag_high_confidence_threshold:
            raise ValueError(
                "rag_medium_confidence_threshold cannot exceed rag_high_confidence_threshold."
            )
        total_weight = self.advisor_content_weight + self.advisor_collaborative_weight
        if abs(total_weight - 1.0) > 1e-6:
            raise ValueError(
                "advisor_content_weight + advisor_collaborative_weight must equal 1.0."
            )
        return self

    @classmethod
    def from_env(cls) -> "AISettings":
        """Build settings from environment variables after loading `.env` if present."""
        load_dotenv(override=False)
        api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
        return cls(
            google_api_key=api_key,
            llm_model=os.getenv("SECURESHIELD_LLM_MODEL", "gemini-3.5-flash-lite"),
            llm_temperature=float(os.getenv("SECURESHIELD_LLM_TEMPERATURE", "0.0")),
            llm_timeout_seconds=float(os.getenv("SECURESHIELD_LLM_TIMEOUT", "15.0")),
            llm_max_retries=int(os.getenv("SECURESHIELD_LLM_MAX_RETRIES", "1")),
            advisor_content_weight=float(
                os.getenv("SECURESHIELD_ADVISOR_CONTENT_WEIGHT", "0.80")
            ),
            advisor_collaborative_weight=float(
                os.getenv("SECURESHIELD_ADVISOR_COLLAB_WEIGHT", "0.20")
            ),
            advisor_min_interactions_for_cf=int(
                os.getenv("SECURESHIELD_ADVISOR_MIN_CF_INTERACTIONS", "3")
            ),
            embedding_model_name=os.getenv(
                "SECURESHIELD_EMBEDDING_MODEL",
                "sentence-transformers/all-MiniLM-L6-v2",
            ),
            embedding_dimension=int(
                os.getenv("SECURESHIELD_EMBEDDING_DIM", "384")
            ),
            rag_chunk_size_tokens=int(
                os.getenv("SECURESHIELD_RAG_CHUNK_TOKENS", "200")
            ),
            rag_chunk_overlap_tokens=int(
                os.getenv("SECURESHIELD_RAG_OVERLAP_TOKENS", "35")
            ),
            rag_top_k=int(os.getenv("SECURESHIELD_RAG_TOP_K", "5")),
            rag_high_confidence_threshold=float(
                os.getenv("SECURESHIELD_RAG_HIGH_THRESHOLD", "0.55")
            ),
            rag_medium_confidence_threshold=float(
                os.getenv("SECURESHIELD_RAG_MEDIUM_THRESHOLD", "0.48")
            ),
            database_url=os.getenv("DATABASE_URL"),
        )


@lru_cache(maxsize=1)
def get_settings() -> AISettings:
    """Return cached AISettings loaded from the environment."""
    return AISettings.from_env()
