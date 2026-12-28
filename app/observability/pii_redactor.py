"""Active PII redaction using optional Cloud DLP plus deterministic regexes."""

from __future__ import annotations

import os
import re
from typing import Any

# Deterministic regex patterns applied everywhere (logs, model input, memory).
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?1[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]\d{3}[-.\s]\d{4}(?!\w)"
)
_SSN_RE = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")
_CARD_RE = re.compile(r"(?<!\d)(?:\d{4}[-\s]?){3}\d{4}(?!\d)")
_GCP_API_KEY_RE = re.compile(r"AIza[0-9A-Za-z_-]{35}")
_BEARER_TOKEN_RE = re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{16,}\b")

_DLP_INFO_TYPES = (
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "US_SOCIAL_SECURITY_NUMBER",
    "CREDIT_CARD_NUMBER",
)


def _apply_regex_redaction(text: str) -> str:
    """Apply deterministic regex scrubbers to a string."""
    redacted = _GCP_API_KEY_RE.sub("[REDACTED_API_KEY]", text)
    redacted = _BEARER_TOKEN_RE.sub(r"\1[REDACTED_TOKEN]", redacted)
    redacted = _EMAIL_RE.sub("[REDACTED_EMAIL]", redacted)
    redacted = _SSN_RE.sub("[REDACTED_SSN]", redacted)
    redacted = _CARD_RE.sub("[REDACTED_CARD]", redacted)
    redacted = _PHONE_RE.sub("[REDACTED_PHONE]", redacted)
    return redacted


class PiiRedactor:
    """Redacts sensitive identifiers using Cloud DLP (optional) and regexes."""

    def __init__(
        self,
        enable_cloud_dlp: bool | None = None,
        project_id: str | None = None,
    ) -> None:
        env_flag = os.environ.get("ENABLE_CLOUD_DLP", "").lower() in (
            "true",
            "1",
            "yes",
        )
        self.enable_cloud_dlp = (
            env_flag if enable_cloud_dlp is None else enable_cloud_dlp
        )
        self.project_id = (
            (
                os.environ.get("FIRESTORE_PROJECT_ID")
                or os.environ.get("GCP_SECRET_PROJECT")
                or os.environ.get("GOOGLE_CLOUD_PROJECT", "")
            )
            if project_id is None
            else project_id
        )
        self._dlp_client: Any = None

    def _get_dlp_client(self) -> Any:
        if self._dlp_client is None:
            from google.cloud import dlp_v2

            self._dlp_client = dlp_v2.DlpServiceClient()
        return self._dlp_client

    def _apply_cloud_dlp(self, text: str) -> str:
        """Deidentify sensitive info types via Cloud DLP when enabled."""
        if not (self.enable_cloud_dlp and self.project_id and text):
            return text
        try:
            client = self._get_dlp_client()
            parent = f"projects/{self.project_id}"
            inspect_config: dict[str, Any] = {
                "info_types": [{"name": name} for name in _DLP_INFO_TYPES]
            }
            deidentify_config: dict[str, Any] = {
                "info_type_transformations": {
                    "transformations": [
                        {
                            "primitive_transformation": {
                                "replace_with_info_type_config": {}
                            }
                        }
                    ]
                }
            }
            response = client.deidentify_content(
                request={
                    "parent": parent,
                    "inspect_config": inspect_config,
                    "deidentify_config": deidentify_config,
                    "item": {"value": text},
                }
            )
            return str(response.item.value)
        except Exception:
            # Always keep deterministic regex scrubbing active even if DLP fails.
            return text

    def redact_text(self, text: str) -> str:
        """Redact PII from a plain string."""
        if not text:
            return text
        cleaned = self._apply_cloud_dlp(text)
        return _apply_regex_redaction(cleaned)

    def redact_structure(self, value: Any) -> Any:
        """Recursively redact PII across nested dicts, lists, and strings."""
        if isinstance(value, str):
            return self.redact_text(value)
        if isinstance(value, dict):
            return {str(k): self.redact_structure(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.redact_structure(item) for item in value]
        if isinstance(value, tuple):
            return tuple(self.redact_structure(item) for item in value)
        return value


_DEFAULT_REDACTOR = PiiRedactor()


def redact_pii(text: str) -> str:
    """Redact PII from text using the default PiiRedactor."""
    return _DEFAULT_REDACTOR.redact_text(text)


def redact_structure(value: Any) -> Any:
    """Recursively redact PII from structured data using the default PiiRedactor."""
    return _DEFAULT_REDACTOR.redact_structure(value)
