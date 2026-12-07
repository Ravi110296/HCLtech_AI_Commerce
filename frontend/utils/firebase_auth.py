from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.config.settings import load_settings  # noqa: E402
from backend.services.firebase_auth_client import (  # noqa: E402
    AuthServiceError,
    FirebaseAuthClient,
)


def _get_client() -> FirebaseAuthClient:
    settings = load_settings()
    return FirebaseAuthClient(
        api_key=settings.firebase_web_api_key,
        timeout_seconds=settings.firebase_timeout_seconds,
    )


def register_user(email: str, password: str) -> dict[str, Any]:
    """Compatibility wrapper around `FirebaseAuthClient.sign_up`."""
    try:
        token = _get_client().sign_up(email=email, password=password)
    except AuthServiceError as exc:
        raise ValueError(str(exc)) from exc

    return {
        "localId": token.local_id,
        "email": token.email,
        "idToken": token.id_token,
        "refreshToken": token.refresh_token,
        "expiresIn": str(token.expires_in),
    }


def login_user(email: str, password: str) -> dict[str, Any]:
    """Compatibility wrapper around `FirebaseAuthClient.sign_in_with_password`."""
    try:
        token = _get_client().sign_in_with_password(email=email, password=password)
    except AuthServiceError as exc:
        raise ValueError(str(exc)) from exc

    return {
        "localId": token.local_id,
        "email": token.email,
        "idToken": token.id_token,
        "refreshToken": token.refresh_token,
        "expiresIn": str(token.expires_in),
        "displayName": token.display_name,
    }


def send_password_reset(email: str) -> dict[str, Any]:
    """Compatibility wrapper around `FirebaseAuthClient.send_password_reset_email`."""
    try:
        _get_client().send_password_reset_email(email=email)
    except AuthServiceError as exc:
        raise ValueError(str(exc)) from exc

    return {"email": email}
