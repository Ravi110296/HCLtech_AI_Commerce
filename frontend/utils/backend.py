from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.config.settings import Settings, load_settings  # noqa: E402
from backend.repositories.memory_customer_repo import InMemoryCustomerRepository  # noqa: E402
from backend.services.auth_service import AuthService  # noqa: E402


@st.cache_resource
def get_customer_repository() -> InMemoryCustomerRepository:
    """
    Return the shared customer repository instance.

    TODO (Person 2 integration): Swap InMemoryCustomerRepository for the
    PostgreSQL-backed SQLAlchemy repository once Person 2's module is merged.
    """
    return InMemoryCustomerRepository()


@st.cache_resource
def _get_cached_auth_service(auth_mode: str, api_key: str) -> AuthService:
    settings = load_settings()
    return AuthService(
        settings=settings,
        customer_repo=get_customer_repository(),
    )


def get_settings() -> Settings:
    """Load current runtime settings from `.env` and environment variables."""
    return load_settings()


def get_auth_service() -> AuthService:
    """Return the AuthService configured for the current `.env` settings."""
    settings = load_settings()
    return _get_cached_auth_service(settings.auth_mode, settings.firebase_web_api_key)
