from __future__ import annotations

import importlib
import sys
from pathlib import Path

import streamlit as st

REPO_ROOT = Path(__file__).resolve().parents[2]


def ensure_repo_packages() -> None:
    """Ensure REPO_ROOT precedes `frontend/` on sys.path so `frontend/app.py` never shadows `app/`."""
    repo_str = str(REPO_ROOT)
    if repo_str in sys.path:
        sys.path.remove(repo_str)
    sys.path.insert(0, repo_str)

    cached_app = sys.modules.get("app")
    if cached_app is not None and not hasattr(cached_app, "__path__"):
        del sys.modules["app"]
        importlib.import_module("app")


ensure_repo_packages()

from backend.config.settings import Settings, load_settings  # noqa: E402
from backend.repositories.memory_customer_repo import InMemoryCustomerRepository  # noqa: E402
from backend.schemas.auth import CustomerProfile  # noqa: E402
from backend.services.auth_service import AuthService  # noqa: E402
from backend.services.firebase_auth_client import AuthProviderUnavailableError  # noqa: E402
from utils.session import is_authenticated, logout  # noqa: E402


@st.cache_resource
def get_customer_repository() -> InMemoryCustomerRepository:
    """Return the shared customer repository backed by PostgreSQL."""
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


def require_verified_customer() -> CustomerProfile:
    """Enforce backend authentication on protected Streamlit pages."""
    if not is_authenticated():
        st.warning("Please log in to continue.")
        st.page_link("pages/Login.py", label="Go to Login", icon="🔐")
        st.stop()

    auth_service = get_auth_service()
    try:
        profile, new_id_token, new_refresh_token = auth_service.verify_or_refresh_session(
            id_token=st.session_state.get("id_token"),
            refresh_token=st.session_state.get("refresh_token"),
        )
    except AuthProviderUnavailableError as exc:
        st.error(str(exc))
        st.stop()

    if not profile:
        logout()
        st.warning("Your session has expired or could not be verified. Please log in again.")
        st.page_link("pages/Login.py", label="Go to Login", icon="🔐")
        st.stop()

    st.session_state["id_token"] = new_id_token
    st.session_state["refresh_token"] = new_refresh_token
    st.session_state["customer_id"] = profile.customer_id
    st.session_state["customer_name"] = profile.full_name
    st.session_state["customer_role"] = profile.role
    st.session_state["customer_profile"] = profile.model_dump(mode="json")
    return profile
