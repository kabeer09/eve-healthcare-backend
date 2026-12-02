"""Refund creation and history, using past decisions to improve future ones."""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.booking import Booking
from app.models.user import User
from app.refunds import agent, policy
from app.refunds.models import Refund


def _now() -> datetime:
    return datetime.now(timezone.utc)


def examples_for(db: Session, user: User) -> list[dict]:
    """Recent decisions, with helpful feedback first, as few-shot examples."""
    rows = list(
        db.scalars(
            select(Refund)
            .where(Refund.user_id == user.id)
            .order_by(Refund.created_at.desc())
            .limit(8)
        ).all()
    )
    rows.sort(key=lambda item: item.feedback == "helpful", reverse=True)
    return [
        {
            "reason": item.reason[:300],
            "category": item.reason_category,
            "hours_before_appointment": str(item.hours_before_appointment),
            "percentage": str(item.percentage),
            "feedback": item.feedback or "none",
        }
        for item in rows[:5]
    ]


def create_refund(
    db: Session, user: User, booking: Booking, reason: str | None
) -> Refund | None:
    """Create a refund for a paid booking. Returns None when ineligible."""
    payment = policy.successful_payment(db, booking)
    if payment is None:
        return None

    now = _now()
    hours = policy.hours_before_appointment(booking, now)
    base_max = policy.maximum_percentage(hours, "CHANGE_OF_PLANS")
    context = {
        "booking_id": booking.id,
        "appointment_at": booking.appointment_at.isoformat(),
        "hours_before_appointment": str(hours),
        "booking_amount": str(booking.amount),
        "payment_amount": str(payment.amount),
        "payment_status": payment.status,
        "base_max_percentage": str(base_max),
    }

    decision = agent.decide(reason, context, examples_for(db, user), base_max)
    amount = policy.refund_amount(
        Decimal(str(payment.amount)), Decimal(str(decision["percentage"]))
    )

    refund = Refund(
        booking_id=booking.id,
        payment_id=payment.id,
        user_id=user.id,
        amount=amount,
        percentage=Decimal(str(decision["percentage"])),
        suggested_percentage=Decimal(str(decision["suggested_percentage"])),
        status="COMPLETED" if amount > 0 else "REJECTED",
        reason_category=decision["category"],
        reason=(reason or "No reason supplied").strip()[:1000],
        agent_rationale=decision["rationale"],
        hours_before_appointment=hours,
    )
    db.add(refund)
    db.commit()
    db.refresh(refund)
    return refund


def list_refunds(
    db: Session, user: User, booking_id: int | None = None
) -> list[Refund]:
    query = select(Refund).where(Refund.user_id == user.id)
    if booking_id is not None:
        query = query.where(Refund.booking_id == booking_id)
    return list(
        db.scalars(query.order_by(Refund.created_at.desc())).all()
    )


def get_refund(db: Session, user: User, refund_id: int) -> Refund | None:
    refund = db.get(Refund, refund_id)
    if refund is None or refund.user_id != user.id:
        return None
    return refund


def set_feedback(
    db: Session, user: User, refund_id: int, feedback: str, note: str | None
) -> Refund | None:
    refund = get_refund(db, user, refund_id)
    if refund is None:
        return None
    if feedback not in {"helpful", "unhelpful"}:
        raise ValueError("feedback must be 'helpful' or 'unhelpful'")
    refund.feedback = feedback
    refund.feedback_note = (note or None)[:1000] if note else None
    db.commit()
    db.refresh(refund)
    return refund
