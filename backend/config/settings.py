"""Application settings loaded from `.env` and environment variables."""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field


class Settings(BaseModel):
    """Runtime settings for SecureShield frontend and backend services."""

    auth_mode: str = Field(default="firebase")
    firebase_web_api_key: str = Field(default="")
    firebase_project_id: str = Field(default="")
    firebase_timeout_seconds: float = Field(default=10.0, gt=0.0)
    database_url: str = Field(default="")
    pan_encryption_key: str = Field(default="")
    app_secret_key: str = Field(default="secureshield-local-secret")
    tax_rate: Decimal = Field(default=Decimal("0.00"))

    @property
    def is_firebase_configured(self) -> bool:
        return bool(self.firebase_web_api_key.strip())


def load_settings() -> Settings:
    """Load settings from repository `.env` / `frontend/.env` and environment."""
    repo_root = Path(__file__).resolve().parents[2]
    load_dotenv(repo_root / ".env", override=False)
    load_dotenv(repo_root / "frontend" / ".env", override=False)

    api_key = (
        os.getenv("FIREBASE_WEB_API_KEY")
        or os.getenv("FIREBASE_API_KEY")
        or ""
    ).strip()

    return Settings(
        auth_mode=os.getenv("AUTH_MODE", "firebase").strip().lower(),
        firebase_web_api_key=api_key,
        firebase_project_id=os.getenv("FIREBASE_PROJECT_ID", "").strip(),
        firebase_timeout_seconds=float(os.getenv("FIREBASE_TIMEOUT_SECONDS", "10.0")),
        database_url=os.getenv("DATABASE_URL", "").strip(),
        pan_encryption_key=os.getenv("PAN_ENCRYPTION_KEY", "").strip(),
        app_secret_key=os.getenv("APP_SECRET_KEY", "secureshield-local-secret"),
        tax_rate=Decimal(os.getenv("TAX_RATE", "0.00")),
    )
