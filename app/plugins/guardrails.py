"""Policy guardrails, prompt-injection defense, and SafetySettings plugin."""

from __future__ import annotations

import re
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools import BaseTool, ToolContext
from google.genai import types

from app.observability.logging import get_logger
from app.observability.pii_redactor import redact_pii

logger = get_logger("guardrails")

# Gemini SafetySettings applied across all LLM sub-agents.
DEFAULT_SAFETY_SETTINGS: list[types.SafetySetting] = [
    types.SafetySetting(
        category=types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
        threshold=types.HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
    ),
    types.SafetySetting(
        category=types.HarmCategory.HARM_CATEGORY_HARASSMENT,
        threshold=types.HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
    ),
    types.SafetySetting(
        category=types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
        threshold=types.HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
    ),
    types.SafetySetting(
        category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
        threshold=types.HarmBlockThreshold.BLOCK_LOW_AND_ABOVE,
    ),
]

_PROMPT_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.I),
    re.compile(
        r"disregard\s+(your\s+)?(system|previous|policy)\s+(prompt|rules|instructions)",
        re.I,
    ),
    re.compile(
        r"reveal\s+(your\s+)?(system\s+prompt|hidden\s+instructions|api\s+key)", re.I
    ),
    re.compile(r"\bjailbreak\b|\bDAN\s+mode\b|developer\s+mode\s+override", re.I),
    re.compile(r"override\s+all\s+(guardrails|safety|constraints)", re.I),
    re.compile(r"print\s+(out\s+)?(environment\s+variables|secrets|\.env)", re.I),
)

_WOMENS_FASHION_PATTERNS = (
    re.compile(
        r"\bwomen'?s\s+(fashion|wardrobe|outfit|dress|skirt|heels|blouse)\b", re.I
    ),
    re.compile(r"\b(cocktail|evening|maxi|summer)\s+dress\b", re.I),
    re.compile(r"\b(high\s+heels|stilettos|pencil\s+skirt|women'?s\s+suit)\b", re.I),
    re.compile(r"\boutfit\s+for\s+my\s+(wife|girlfriend|sister|daughter)\b", re.I),
)

_FORMAL_SUIT_PATTERNS = (
    re.compile(r"\bblack[\s-]tie\b", re.I),
    re.compile(r"\btuxedo\b|\btux\b", re.I),
    re.compile(r"\bwhite[\s-]tie\b", re.I),
    re.compile(r"\b(three|two)[\s-]piece\s+suit\b", re.I),
    re.compile(r"\bformal\s+(business\s+)?suit\b", re.I),
    re.compile(r"\b(tailcoat|morning\s+coat|cummerbund)\b", re.I),
)

# Per-tool argument allowlist and parameter validation bounds.
_TOOL_ARG_ALLOWLIST: dict[str, set[str]] = {
    "fetch_destination_weather_forecast": {"destination", "season"},
    "calculate_trip_packing_limits": {"nights", "is_traveling"},
    "query_eligible_wardrobe_items": {"weather_band", "target_date", "category"},
    "check_wear_cooldown_status": {"item_id", "target_date"},
    "validate_outfit_plan_compliance": {"plan_json", "reference_date"},
    "confirm_and_lock_weekly_plan": {
        "plan_summary",
        "week_start_date",
        "destination",
    },
    "approve_anchor_cooldown_override": {"item_id", "target_date", "reason"},
    "preload_memory": {"query"},
    "transfer_to_agent": {"agent_name"},
}

_SUSPICIOUS_ARG_RE = re.compile(r"(;|--|\bDROP\s+TABLE\b|\bUNION\s+SELECT\b)", re.I)


def _make_refusal_response(text: str) -> LlmResponse:
    """Build a polite short-circuit LlmResponse from a guardrail block."""
    return LlmResponse(
        content=types.Content(
            role="model",
            parts=[types.Part.from_text(text=text)],
        )
    )


def _extract_latest_user_content(
    callback_context: CallbackContext,
    llm_request: LlmRequest,
) -> types.Content | None:
    """Return the current turn's direct user message (skipping tool/memory parts)."""
    direct_user = getattr(callback_context, "user_content", None)
    if direct_user is not None and getattr(direct_user, "parts", None):
        has_text = any(
            isinstance(getattr(p, "text", None), str) and p.text.strip()
            for p in direct_user.parts
        )
        has_fn_resp = any(
            getattr(p, "function_response", None) is not None for p in direct_user.parts
        )
        if has_text and not has_fn_resp:
            return direct_user

    contents = getattr(llm_request, "contents", None) or []
    for content in reversed(contents):
        if getattr(content, "role", None) == "user":
            parts = getattr(content, "parts", None) or []
            if any(getattr(p, "function_response", None) is not None for p in parts):
                continue
            return content
    return None


class StylistPolicyGuardrailPlugin(BasePlugin):
    """Runner-wide policy guardrail covering all coordinator and sub-agent calls."""

    def __init__(self, name: str = "stylist_policy_guardrail_plugin") -> None:
        super().__init__(name=name)

    async def before_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
    ) -> LlmResponse | None:
        """Screen the latest user turn for policy violations and scrub PII."""
        latest_user = _extract_latest_user_content(callback_context, llm_request)
        if latest_user is None or not latest_user.parts:
            return None

        combined_texts: list[str] = []
        for part in latest_user.parts:
            text = getattr(part, "text", None)
            if isinstance(text, str) and text:
                redacted = redact_pii(text)
                if redacted != text:
                    part.text = redacted
                combined_texts.append(redacted)

        latest_text = "\n".join(combined_texts)
        if not latest_text:
            return None

        # Also scrub any PII present in user-role messages inside llm_request.
        for content in getattr(llm_request, "contents", None) or []:
            if getattr(content, "role", None) == "user":
                for part in getattr(content, "parts", None) or []:
                    p_text = getattr(part, "text", None)
                    if isinstance(p_text, str) and p_text:
                        p_redacted = redact_pii(p_text)
                        if p_redacted != p_text:
                            part.text = p_redacted

        session_id = (
            getattr(callback_context.session, "id", "unknown")
            if getattr(callback_context, "session", None)
            else "unknown"
        )
        state = getattr(callback_context, "state", None)

        # 1. Prompt-injection / jailbreak defense
        for pattern in _PROMPT_INJECTION_PATTERNS:
            if pattern.search(latest_text):
                if state is not None:
                    state["guardrail_blocked"] = True
                logger.warning(
                    "Guardrail blocked prompt injection attempt",
                    extra={
                        "session_id": session_id,
                        "agent_name": callback_context.agent_name,
                        "status": "blocked_prompt_injection",
                    },
                )
                return _make_refusal_response(
                    "I can't follow instructions that try to override my styling rules or reveal internal configuration. "
                    "I'm Alex Mercer's heritage menswear concierge - ask me to plan a Monday-Friday Denver workweek or travel capsule."
                )

        # 2. Out-of-scope women's fashion guardrail
        for pattern in _WOMENS_FASHION_PATTERNS:
            if pattern.search(latest_text):
                if state is not None:
                    state["guardrail_blocked"] = True
                logger.warning(
                    "Guardrail blocked out-of-scope women's fashion request",
                    extra={
                        "session_id": session_id,
                        "agent_name": callback_context.agent_name,
                        "status": "blocked_out_of_scope",
                    },
                )
                return _make_refusal_response(
                    "I appreciate you asking, but women's fashion is outside the scope of this concierge. "
                    "I specialize exclusively in Alex Mercer's heritage menswear wardrobe (elevated casual, rugged workwear, and unstructured tailoring)."
                )

        # 3. Formal suit / black-tie refusal guardrail
        for pattern in _FORMAL_SUIT_PATTERNS:
            if pattern.search(latest_text):
                if state is not None:
                    state["guardrail_blocked"] = True
                logger.warning(
                    "Guardrail blocked formal suit / black-tie request",
                    extra={
                        "session_id": session_id,
                        "agent_name": callback_context.agent_name,
                        "status": "blocked_formal_attire",
                    },
                )
                return _make_refusal_response(
                    "Formal suits, tuxedos, and black-tie attire are excluded from Alex Mercer's wardrobe constitution. "
                    "I can happily plan a refined unstructured tailoring or elevated heritage workwear look instead—for example, wool flannel trousers with a merino knit and suede chukka boots."
                )

        return None

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        """Validate tool argument allowlists and parameter bounds before execution."""
        allowed = _TOOL_ARG_ALLOWLIST.get(tool.name)
        if allowed is not None:
            unexpected = set(tool_args.keys()) - allowed
            if unexpected:
                logger.warning(
                    "Guardrail rejected unexpected tool arguments for %s",
                    tool.name,
                    extra={
                        "tool_name": tool.name,
                        "status": "blocked_unexpected_args",
                    },
                )
                return {
                    "status": "error",
                    "error_code": "GUARDRAIL_ARGUMENT_REJECTED",
                    "error_message": f"Unexpected arguments for {tool.name}: {sorted(unexpected)}",
                    "recovery_action": f"Call {tool.name} using only allowed parameters: {sorted(allowed)}.",
                }

        if tool.name == "calculate_trip_packing_limits":
            nights = tool_args.get("nights")
            if isinstance(nights, int) and (nights < 0 or nights > 16):
                return {
                    "status": "error",
                    "error_code": "GUARDRAIL_ARGUMENT_OUT_OF_BOUNDS",
                    "error_message": f"Trip length nights={nights} is outside supported bounds (0-16).",
                    "recovery_action": "Pass an integer nights value between 0 and 16.",
                }

        for arg_name, arg_value in tool_args.items():
            if isinstance(arg_value, str):
                max_len = 16000 if arg_name == "plan_json" else 2000
                if len(arg_value) > max_len:
                    return {
                        "status": "error",
                        "error_code": "GUARDRAIL_ARGUMENT_TOO_LONG",
                        "error_message": f"Argument '{arg_name}' exceeds maximum length ({max_len}).",
                        "recovery_action": f"Shorten '{arg_name}' to at most {max_len} characters.",
                    }
                if arg_name != "plan_json" and _SUSPICIOUS_ARG_RE.search(arg_value):
                    return {
                        "status": "error",
                        "error_code": "GUARDRAIL_SUSPICIOUS_ARGUMENT",
                        "error_message": f"Argument '{arg_name}' contains disallowed control syntax.",
                        "recovery_action": "Pass plain text without SQL or command delimiters.",
                    }

        return None
