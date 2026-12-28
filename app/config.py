"""Environment-driven configuration, model routing, and Secret Manager loader."""

from __future__ import annotations

import os
from pathlib import Path

from google.adk.models import Gemini
from google.genai import types
from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

# Env-driven model routing constants:
# Flash for routing, intake, filtering, summarization, critique, and presentation.
# Pro for weekly 6-part outfit synthesis.
STYLIST_FAST_MODEL = os.environ.get("STYLIST_FAST_MODEL", "gemini-3.8-flash")
STYLIST_PRO_MODEL = os.environ.get("STYLIST_PRO_MODEL", "gemini-3.1-pro-preview")
STYLIST_MODEL_LOCATION = os.environ.get("STYLIST_MODEL_LOCATION", "global")

DEFAULT_REFERENCE_DATE = "2026-12-28"


class StylistSettings(BaseModel):
    """Runtime settings for the Personal Stylist Concierge Agent."""

    fast_model: str = Field(
        default_factory=lambda: os.environ.get("STYLIST_FAST_MODEL", STYLIST_FAST_MODEL)
    )
    pro_model: str = Field(
        default_factory=lambda: os.environ.get("STYLIST_PRO_MODEL", STYLIST_PRO_MODEL)
    )
    wardrobe_backend: str = Field(
        default_factory=lambda: os.environ.get("WARDROBE_BACKEND", "sqlite")
    )
    sqlite_db_path: str = Field(
        default_factory=lambda: os.environ.get(
            "WARDROBE_SQLITE_PATH",
            str(PROJECT_ROOT / ".adk" / "wardrobe.sqlite3"),
        )
    )
    local_session_db_url: str = Field(
        default_factory=lambda: os.environ.get(
            "LOCAL_SESSION_DB_URL",
            f"sqlite+aiosqlite:///{PROJECT_ROOT / '.adk' / 'sessions.sqlite3'}",
        )
    )
    enable_cloud_dlp: bool = Field(
        default_factory=lambda: (
            os.environ.get("ENABLE_CLOUD_DLP", "").lower() in ("true", "1", "yes")
        )
    )
    enable_cloud_trace: bool = Field(
        default_factory=lambda: (
            os.environ.get("GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY", "").lower()
            in ("true", "1", "yes")
            or os.environ.get("ENABLE_CLOUD_TRACE", "").lower() in ("true", "1", "yes")
        )
    )
    enable_cloud_logging: bool = Field(
        default_factory=lambda: (
            os.environ.get("ENABLE_CLOUD_LOGGING", "").lower() in ("true", "1", "yes")
            or bool(os.environ.get("GOOGLE_CLOUD_AGENT_ENGINE_ID"))
        )
    )
    gcp_project: str = Field(
        default_factory=lambda: os.environ.get("GOOGLE_CLOUD_PROJECT", "")
    )
    firestore_project: str = Field(
        default_factory=lambda: (
            os.environ.get("FIRESTORE_PROJECT_ID")
            or os.environ.get("GCP_SECRET_PROJECT")
            or os.environ.get("GOOGLE_CLOUD_PROJECT", "")
        )
    )
    gcp_secret_project: str = Field(
        default_factory=lambda: os.environ.get("GCP_SECRET_PROJECT", "")
    )
    stylist_secret_id: str = Field(
        default_factory=lambda: os.environ.get(
            "STYLIST_SECRET_ID", "personal-stylist-config"
        )
    )
    default_reference_date: str = Field(
        default_factory=lambda: os.environ.get(
            "STYLIST_REFERENCE_DATE", DEFAULT_REFERENCE_DATE
        )
    )


def get_settings() -> StylistSettings:
    """Return a freshly read StylistSettings snapshot from the environment."""
    return StylistSettings()


def build_gemini_model(model_name: str) -> Gemini:
    """Construct an ADK Gemini model wrapper with bounded HTTP retry options."""
    use_vertex = os.environ.get("GOOGLE_GENAI_USE_ENTERPRISE", "").lower() in (
        "true",
        "1",
        "yes",
    ) or os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "").lower() in ("true", "1", "yes")
    client_kwargs = {"location": STYLIST_MODEL_LOCATION} if use_vertex else {}
    return Gemini(
        model=model_name,
        client_kwargs=client_kwargs,
        retry_options=types.HttpRetryOptions(attempts=3),
    )


def load_secret_value(
    secret_id: str,
    env_var: str,
    default: str = "",
    version: str = "latest",
) -> str:
    """Load a secret from Secret Manager via ADC, falling back to env locally.

    When ``GCP_SECRET_PROJECT`` is configured, attempts to read the secret
    version from Google Cloud Secret Manager using Application Default
    Credentials. On local development environments without Secret Manager access,
    falls back cleanly to ``os.environ.get(env_var, default)``.
    """
    secret_project = os.environ.get("GCP_SECRET_PROJECT", "").strip()
    if secret_project:
        try:
            from google.cloud import secretmanager

            client = secretmanager.SecretManagerServiceClient()
            name = f"projects/{secret_project}/secrets/{secret_id}/versions/{version}"
            response = client.access_secret_version(request={"name": name})
            return response.payload.data.decode("utf-8")
        except Exception:
            # Fall back to environment variable when running offline or locally.
            pass
    return os.environ.get(env_var, default)
