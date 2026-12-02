"""Deterministic guardrails for refund decisions.

The local model may propose a percentage and category, but it can never exceed
the ceiling computed here. This keeps refunds auditable and consistent.
"""

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.booking import Booking
from app.models.payment import Payment

REASON_CATEGORIES = (
    "MEDICAL_EMERGENCY",
    "CENTRE_ERROR",
    "DUPLICATE_BOOKING",
    "CHANGE_OF_PLANS",
    "OTHER",
    "NOT_SPECIFIED",
)

# Categories where the reason itself justifies a full refund, regardless of timing.
FULL_REFUND_CATEGORIES = {"MEDICAL_EMERGENCY", "CENTRE_ERROR", "DUPLICATE_BOOKING"}

# (minimum hours before appointment, refund percentage)
TIME_TIERS = ((Decimal("24"), Decimal("100")), (Decimal("12"), Decimal("50")))

POLICY_TEXT = (
    "Refund policy: only bookings with a SUCCESS payment are eligible. "
    "24 or more hours before the appointment: up to 100%. "
    "12 to 24 hours: up to 50%. Less than 12 hours or after the appointment: 0%. "
    "Medical emergency, centre error and duplicate booking reasons override the "
    "time tier and allow up to 100%. The model's percentage is always capped by "
    "the allowed maximum; it cannot be increased."
)


def hours_before_appointment(booking: Booking, now: datetime) -> Decimal:
    appointment = booking.appointment_at
    # SQLite drops timezone info; the API stores UTC, so treat naive as UTC.
    if appointment.tzinfo is None:
        appointment = appointment.replace(tzinfo=now.tzinfo)
    difference = appointment - now
    return Decimal(str(round(difference.total_seconds() / 3600, 2)))


def maximum_percentage(hours: Decimal, category: str) -> Decimal:
    if category in FULL_REFUND_CATEGORIES:
        return Decimal("100")
    for threshold, percentage in TIME_TIERS:
        if hours >= threshold:
            return percentage
    return Decimal("0")


def successful_payment(db: Session, booking: Booking) -> Payment | None:
    return db.scalar(
        select(Payment).where(
            Payment.booking_id == booking.id,
            Payment.status == "SUCCESS",
        ).order_by(Payment.id.desc())
    )


def refund_amount(amount: Decimal, percentage: Decimal) -> Decimal:
    value = amount * percentage / Decimal("100")
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def infer_category(reason: str | None) -> str:
    """Keyword fallback when the local model is unavailable."""
    text = (reason or "").lower()
    if not text.strip():
        return "NOT_SPECIFIED"
    if any(word in text for word in ("medical", "emergency", "hospital", "doctor", "ill", "sick")):
        return "MEDICAL_EMERGENCY"
    if any(word in text for word in ("wrong", "error", "mistake", "centre", "lab", "staff")):
        return "CENTRE_ERROR"
    if any(word in text for word in ("duplicate", "twice", "accidentally", "two bookings")):
        return "DUPLICATE_BOOKING"
    return "CHANGE_OF_PLANS"


def policy_explanation() -> dict:
    return {
        "policy": POLICY_TEXT,
        "time_tiers": [
            {"minimum_hours": str(hours), "maximum_percent": str(percent)}
            for hours, percent in TIME_TIERS
        ],
        "full_refund_categories": sorted(FULL_REFUND_CATEGORIES),
        "all_categories": list(REASON_CATEGORIES),
    }
