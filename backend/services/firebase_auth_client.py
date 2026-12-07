"""Firebase Identity Toolkit REST client used by frontend and AuthService."""

from __future__ import annotations

from dataclasses import dataclass

import requests


class AuthServiceError(Exception):
    """Base authentication service error."""


class AuthConfigurationError(AuthServiceError):
    """Raised when Firebase API key or auth configuration is missing."""


class AuthenticationError(AuthServiceError):
    """Raised when login credentials or tokens are invalid."""


class DuplicateAccountError(AuthServiceError):
    """Raised when an email or mobile account already exists."""


class AuthProviderUnavailableError(AuthServiceError):
    """Raised when Firebase REST endpoints cannot be reached."""


@dataclass(frozen=True)
class FirebaseToken:
    """Verified Firebase Auth REST token response."""

    local_id: str
    email: str
    id_token: str
    refresh_token: str
    expires_in: int = 3600
    display_name: str = ""


class FirebaseAuthClient:
    """Thin client for Firebase Auth REST API (`identitytoolkit.googleapis.com`)."""

    _BASE = "https://identitytoolkit.googleapis.com/v1"
    _TOKEN_BASE = "https://securetoken.googleapis.com/v1"

    def __init__(self, api_key: str, timeout_seconds: float = 10.0) -> None:
        self.api_key = api_key.strip()
        self.timeout_seconds = timeout_seconds

    def _require_key(self) -> str:
        if not self.api_key:
            raise AuthConfigurationError(
                "FIREBASE_API_KEY is not configured in .env."
            )
        return self.api_key

    def _post(self, url: str, payload: dict) -> dict:
        try:
            resp = requests.post(url, json=payload, timeout=self.timeout_seconds)
        except requests.RequestException as exc:
            raise AuthProviderUnavailableError(
                f"Authentication service unavailable: {exc}"
            ) from exc

        data = resp.json() if resp.content else {}
        if resp.status_code >= 400:
            err_msg = str(data.get("error", {}).get("message", "AUTH_ERROR"))
            if "EMAIL_EXISTS" in err_msg:
                raise DuplicateAccountError(
                    "An account with this email address already exists."
                )
            if any(
                code in err_msg
                for code in (
                    "INVALID_LOGIN_CREDENTIALS",
                    "EMAIL_NOT_FOUND",
                    "INVALID_PASSWORD",
                    "INVALID_ID_TOKEN",
                    "TOKEN_EXPIRED",
                    "USER_DISABLED",
                )
            ):
                # SS-A3: never reveal whether email or password was wrong
                raise AuthenticationError("Invalid email/mobile or password.")
            if "API_KEY_INVALID" in err_msg:
                raise AuthConfigurationError("Configured Firebase API key is invalid.")
            raise AuthServiceError(f"Authentication error: {err_msg}")
        return data

    def sign_up(self, *, email: str, password: str) -> FirebaseToken:
        key = self._require_key()
        data = self._post(
            f"{self._BASE}/accounts:signUp?key={key}",
            {"email": email, "password": password, "returnSecureToken": True},
        )
        return FirebaseToken(
            local_id=data["localId"],
            email=data.get("email", email),
            id_token=data["idToken"],
            refresh_token=data.get("refreshToken", ""),
            expires_in=int(data.get("expiresIn", 3600)),
        )

    def sign_in_with_password(self, *, email: str, password: str) -> FirebaseToken:
        key = self._require_key()
        data = self._post(
            f"{self._BASE}/accounts:signInWithPassword?key={key}",
            {"email": email, "password": password, "returnSecureToken": True},
        )
        return FirebaseToken(
            local_id=data["localId"],
            email=data.get("email", email),
            id_token=data["idToken"],
            refresh_token=data.get("refreshToken", ""),
            expires_in=int(data.get("expiresIn", 3600)),
            display_name=data.get("displayName", ""),
        )

    def send_password_reset_email(self, *, email: str) -> None:
        key = self._require_key()
        self._post(
            f"{self._BASE}/accounts:sendOobCode?key={key}",
            {"requestType": "PASSWORD_RESET", "email": email},
        )

    def lookup_user(self, id_token: str) -> dict:
        key = self._require_key()
        data = self._post(
            f"{self._BASE}/accounts:lookup?key={key}",
            {"idToken": id_token},
        )
        users = data.get("users") or []
        if not users:
            raise AuthenticationError("Session expired or invalid.")
        return users[0]

    def refresh_token(self, refresh_token: str) -> FirebaseToken:
        key = self._require_key()
        try:
            resp = requests.post(
                f"{self._TOKEN_BASE}/token?key={key}",
                data={"grant_type": "refresh_token", "refresh_token": refresh_token},
                timeout=self.timeout_seconds,
            )
        except requests.RequestException as exc:
            raise AuthProviderUnavailableError(
                f"Authentication refresh failed: {exc}"
            ) from exc
        data = resp.json() if resp.content else {}
        if resp.status_code >= 400:
            raise AuthenticationError("Session expired. Please log in again.")
        return FirebaseToken(
            local_id=data["user_id"],
            email="",
            id_token=data["id_token"],
            refresh_token=data.get("refresh_token", refresh_token),
            expires_in=int(data.get("expires_in", 3600)),
        )
