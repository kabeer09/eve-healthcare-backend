"""Local-model refund decision agent, constrained by the policy guardrails."""

import json
from decimal import Decimal, InvalidOperation

from app.assistant import llm
from app.refunds import policy


def _to_decimal(value) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")


def _effective_max(hours: Decimal, category: str, base_max: Decimal) -> Decimal:
    """Override categories may reach 100%; everything else is time-capped."""
    if category in policy.FULL_REFUND_CATEGORIES:
        return Decimal("100")
    return base_max


def _fallback(reason: str | None, hours: Decimal, base_max: Decimal) -> dict:
    category = policy.infer_category(reason)
    percentage = _effective_max(hours, category, base_max)
    return {
        "category": category,
        "suggested_percentage": percentage,
        "percentage": percentage,
        "rationale": (
            "Local model unavailable or returned an unusable decision; applied the "
            "deterministic policy using the stated reason and time before appointment."
        ),
        "model_used": False,
    }


def decide(
    reason: str | None,
    context: dict,
    examples: list[dict],
    base_max: Decimal,
) -> dict:
    """Ask the local model for a decision and clamp it to the policy ceiling."""
    user_reason = (reason or "").strip()
    hours = _to_decimal(context.get("hours_before_appointment", 0))
    system = {
        "role": "system",
        "content": (
            "You are the EVE Healthcare refund decision agent. Read the user's "
            "reason and booking context, then decide a fair refund.\n"
            + policy.POLICY_TEXT
            + "\nChoose one category from: "
            + ", ".join(policy.REASON_CATEGORIES)
            + f"\nThe time-based maximum for this case is {base_max}%. A medical "
            "emergency, centre error or duplicate booking may reach 100%.\n"
            "Previous decisions below are examples that help you improve over time, "
            "but the policy above always wins.\n"
            "Reply with JSON only: {\"category\": \"...\", \"percentage\": 0-100, "
            "\"rationale\": \"one short sentence\"}."
        ),
    }
    payload = {
        "user_reason": user_reason or "No reason supplied",
        "context": context,
        "previous_decisions": examples or [],
    }
    try:
        message = llm.chat(
            [system, {"role": "user", "content": json.dumps(payload)}],
            format="json",
            timeout=90.0,
        )
        parsed = json.loads((message.get("content") or "").strip())
        if not isinstance(parsed, dict):
            raise ValueError("Decision is not an object")

        category = str(parsed.get("category", "OTHER")).upper()
        if category not in policy.REASON_CATEGORIES:
            category = "OTHER"

        suggested = min(max(_to_decimal(parsed.get("percentage")), Decimal("0")),
                        Decimal("100"))
        effective_max = _effective_max(hours, category, base_max)
        percentage = min(suggested, effective_max)
        rationale = str(parsed.get("rationale") or "").strip()
        if not rationale:
            raise ValueError("Missing rationale")

        return {
            "category": category,
            "suggested_percentage": suggested,
            "percentage": percentage,
            "rationale": rationale[:600],
            "model_used": True,
        }
    except (llm.LLMError, ValueError, json.JSONDecodeError, TypeError):
        return _fallback(reason, hours, base_max)
