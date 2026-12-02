"""Tools the local-model assistant can call against the EVE application.

Read tools query the database directly. Action tools delegate to the existing
API route functions so the exact same validation and ownership rules apply.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.bookings import cancel_booking as api_cancel_booking
from app.api.bookings import create_booking as api_create_booking
from app.api.payments import create_payment as api_create_payment
from app.models.booking import Booking
from app.models.centre_test import CentreTest
from app.models.diagnostic_centre import DiagnosticCentre
from app.models.diagnostic_test import DiagnosticTest
from app.models.payment import Payment
from app.models.user import User
from app.refunds import policy as refund_policy_module
from app.refunds import service as refund_service
from app.refunds.models import Refund
from app.schemas.booking import BookingCreate, CancelBookingIn
from app.schemas.payment import PaymentCreate


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _num(value):
    if isinstance(value, Decimal):
        return float(value)
    return value


def _dt(value):
    return value.isoformat() if value is not None else None


def _parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _booking_dict(db: Session, booking: Booking) -> dict:
    centre_test = db.get(CentreTest, booking.centre_test_id)
    centre = db.get(DiagnosticCentre, centre_test.centre_id) if centre_test else None
    test = db.get(DiagnosticTest, centre_test.test_id) if centre_test else None
    return {
        "id": booking.id,
        "centre_test_id": booking.centre_test_id,
        "centre": centre.name if centre else None,
        "test": test.name if test else None,
        "appointment_at": _dt(booking.appointment_at),
        "amount": _num(booking.amount),
        "status": booking.status,
        "created_at": _dt(booking.created_at),
    }


def _payment_dict(payment: Payment) -> dict:
    return {
        "id": payment.id,
        "booking_id": payment.booking_id,
        "provider_payment_id": payment.provider_payment_id,
        "event_id": payment.event_id,
        "amount": _num(payment.amount),
        "status": payment.status,
        "created_at": _dt(payment.created_at),
    }


def _refund_dict(refund: Refund) -> dict:
    return {
        "id": refund.id,
        "booking_id": refund.booking_id,
        "amount": _num(refund.amount),
        "percentage": _num(refund.percentage),
        "suggested_percentage": _num(refund.suggested_percentage),
        "status": refund.status,
        "reason_category": refund.reason_category,
        "reason": refund.reason,
        "agent_rationale": refund.agent_rationale,
        "hours_before_appointment": _num(refund.hours_before_appointment),
        "feedback": refund.feedback,
        "created_at": _dt(refund.created_at),
    }


# ---------------------------------------------------------------------------
# read tools
# ---------------------------------------------------------------------------

def dashboard_summary(db: Session, user: User, args: dict) -> dict:
    counts = dict(
        db.execute(select(Booking.status, func.count()).group_by(Booking.status)).all()
    )
    payment_counts = dict(
        db.execute(select(Payment.status, func.count()).group_by(Payment.status)).all()
    )
    return {
        "centres": db.scalar(select(func.count()).select_from(DiagnosticCentre)) or 0,
        "tests": db.scalar(select(func.count()).select_from(DiagnosticTest)) or 0,
        "centre_tests": db.scalar(select(func.count()).select_from(CentreTest)) or 0,
        "bookings": db.scalar(select(func.count()).select_from(Booking)) or 0,
        "my_bookings": db.scalar(
            select(func.count()).select_from(Booking).where(Booking.user_id == user.id)
        ) or 0,
        "booking_status": counts,
        "payments": db.scalar(select(func.count()).select_from(Payment)) or 0,
        "payment_status": payment_counts,
        "total_booked_value": _num(
            db.scalar(select(func.coalesce(func.sum(Booking.amount), 0)))
        ),
        "successful_payment_value": _num(
            db.scalar(
                select(func.coalesce(func.sum(Payment.amount), 0)).where(
                    Payment.status == "SUCCESS"
                )
            )
        ),
    }


def list_centres(db: Session, user: User, args: dict) -> dict:
    centres = db.scalars(
        select(DiagnosticCentre).order_by(DiagnosticCentre.id)
    ).all()
    result = []
    for centre in centres:
        rows = db.execute(
            select(CentreTest, DiagnosticTest)
            .join(DiagnosticTest, CentreTest.test_id == DiagnosticTest.id)
            .where(CentreTest.centre_id == centre.id)
            .order_by(DiagnosticTest.id)
        ).all()
        result.append(
            {
                "id": centre.id,
                "name": centre.name,
                "location": centre.location,
                "tests": [
                    {"id": test.id, "name": test.name, "price": _num(ct.price)}
                    for ct, test in rows
                ],
            }
        )
    return {"centres": result, "count": len(result)}


def list_tests(db: Session, user: User, args: dict) -> dict:
    tests = db.scalars(select(DiagnosticTest).order_by(DiagnosticTest.id)).all()
    result = []
    for test in tests:
        count = db.scalar(
            select(func.count()).select_from(CentreTest).where(
                CentreTest.test_id == test.id
            )
        )
        result.append(
            {
                "id": test.id,
                "name": test.name,
                "description": test.description,
                "centres_offering": count or 0,
            }
        )
    return {"tests": result, "count": len(result)}


def find_centres_for_test(db: Session, user: User, args: dict) -> dict:
    term = str(args.get("test_name", "")).strip()
    if not term:
        return {"error": "Please provide a test name"}
    rows = db.execute(
        select(CentreTest, DiagnosticCentre, DiagnosticTest)
        .join(DiagnosticCentre, CentreTest.centre_id == DiagnosticCentre.id)
        .join(DiagnosticTest, CentreTest.test_id == DiagnosticTest.id)
        .where(func.lower(DiagnosticTest.name).contains(term.lower()))
        .order_by(CentreTest.price)
        .limit(20)
    ).all()
    return {
        "matches": [
            {
                "centre_test_id": ct.id,
                "centre_id": centre.id,
                "centre": centre.name,
                "location": centre.location,
                "test": test.name,
                "price": _num(ct.price),
            }
            for ct, centre, test in rows
        ],
        "count": len(rows),
    }


def list_bookings(db: Session, user: User, args: dict) -> dict:
    status = args.get("status")
    query = select(Booking).where(Booking.user_id == user.id)
    if status:
        query = query.where(Booking.status == str(status).upper())
    bookings = db.scalars(query.order_by(Booking.created_at.desc())).all()
    return {
        "bookings": [_booking_dict(db, booking) for booking in bookings],
        "count": len(bookings),
    }


def get_booking(db: Session, user: User, args: dict) -> dict:
    try:
        booking_id = int(args["booking_id"])
    except (KeyError, TypeError, ValueError):
        return {"error": "A valid booking_id is required"}
    booking = db.get(Booking, booking_id)
    if booking is None:
        return {"error": "Booking not found"}
    if booking.user_id != user.id:
        return {"error": "You are not allowed to access this booking"}
    data = _booking_dict(db, booking)
    data["payments"] = [
        _payment_dict(payment) for payment in booking.payments
    ]
    return data


def list_payments(db: Session, user: User, args: dict) -> dict:
    status = args.get("status")
    query = (
        select(Payment)
        .join(Booking, Payment.booking_id == Booking.id)
        .where(Booking.user_id == user.id)
    )
    if status:
        query = query.where(Payment.status == str(status).upper())
    payments = db.scalars(query.order_by(Payment.created_at.desc())).all()
    return {
        "payments": [_payment_dict(payment) for payment in payments],
        "count": len(payments),
    }


def list_refunds(db: Session, user: User, args: dict) -> dict:
    booking_id = args.get("booking_id")
    try:
        booking_id = int(booking_id) if booking_id else None
    except (TypeError, ValueError):
        return {"error": "booking_id must be an integer"}
    refunds = refund_service.list_refunds(db, user, booking_id)
    return {
        "refunds": [_refund_dict(refund) for refund in refunds],
        "count": len(refunds),
    }


def get_refund(db: Session, user: User, args: dict) -> dict:
    try:
        refund_id = int(args["refund_id"])
    except (KeyError, TypeError, ValueError):
        return {"error": "A valid refund_id is required"}
    refund = refund_service.get_refund(db, user, refund_id)
    if refund is None:
        return {"error": "Refund not found"}
    return _refund_dict(refund)


def refund_policy(db: Session, user: User, args: dict) -> dict:
    return refund_policy_module.policy_explanation()


# ---------------------------------------------------------------------------
# action tools (always require a confirmed card in the UI)
# ---------------------------------------------------------------------------

def create_booking_action(db: Session, user: User, args: dict) -> dict:
    data = BookingCreate(
        centre_test_id=int(args["centre_test_id"]),
        appointment_at=_parse_datetime(args["appointment_at"]),
    )
    booking = api_create_booking(data=data, db=db, current_user=user)
    return _booking_dict(db, booking)


def cancel_booking_action(db: Session, user: User, args: dict) -> dict:
    booking = api_cancel_booking(
        booking_id=int(args["booking_id"]), db=db, current_user=user
    )
    return _booking_dict(db, booking)


def create_payment_action(db: Session, user: User, args: dict) -> dict:
    data = PaymentCreate(booking_id=int(args["booking_id"]))
    payment = api_create_payment(data=data, db=db, current_user=user)
    return _payment_dict(payment)


def request_refund_action(db: Session, user: User, args: dict) -> dict:
    reason = str(args.get("reason") or "").strip()
    if len(reason) < 5:
        return {"error": "Please provide a reason of at least 5 characters"}
    booking = api_cancel_booking(
        booking_id=int(args["booking_id"]),
        data=CancelBookingIn(reason=reason),
        db=db,
        current_user=user,
    )
    result = _booking_dict(db, booking)
    refund = db.scalar(
        select(Refund)
        .where(Refund.booking_id == booking.id)
        .order_by(Refund.id.desc())
    )
    result["refund"] = _refund_dict(refund) if refund else None
    return result


# ---------------------------------------------------------------------------
# registry and schemas sent to the model
# ---------------------------------------------------------------------------

READ_TOOLS: dict[str, Callable] = {
    "dashboard_summary": dashboard_summary,
    "list_centres": list_centres,
    "list_tests": list_tests,
    "find_centres_for_test": find_centres_for_test,
    "list_bookings": list_bookings,
    "get_booking": get_booking,
    "list_payments": list_payments,
    "list_refunds": list_refunds,
    "get_refund": get_refund,
    "refund_policy": refund_policy,
}

ACTION_TOOLS: dict[str, Callable] = {
    "create_booking": create_booking_action,
    "cancel_booking": cancel_booking_action,
    "create_payment": create_payment_action,
    "request_refund": request_refund_action,
}

ALL_TOOLS = {**READ_TOOLS, **ACTION_TOOLS}

TOOL_LABELS = {
    "dashboard_summary": "Dashboard summary",
    "list_centres": "Diagnostic centres",
    "list_tests": "Diagnostic tests",
    "find_centres_for_test": "Centre prices",
    "list_bookings": "My bookings",
    "get_booking": "Booking details",
    "list_payments": "My payments",
    "list_refunds": "My refunds",
    "get_refund": "Refund details",
    "refund_policy": "Refund policy",
    "create_booking": "Create booking",
    "cancel_booking": "Cancel booking",
    "create_payment": "Create payment",
    "request_refund": "Request refund",
}

TOOL_SPECS = [
    {
        "type": "function",
        "function": {
            "name": "dashboard_summary",
            "description": "Get counts of centres, tests, bookings and payments, plus booked value and successful payment value.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_centres",
            "description": "List all diagnostic centres with their location and the tests each offers with prices. Use this when asked which centres or tests exist.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_tests",
            "description": "List all available diagnostic tests, their descriptions and how many centres offer each test.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_centres_for_test",
            "description": "Find centres offering a test by (part of) its name, sorted by cheapest price. Returns centre_test_id needed for booking.",
            "parameters": {
                "type": "object",
                "properties": {
                    "test_name": {
                        "type": "string",
                        "description": "Name or part of the name of the test, e.g. 'blood'",
                    }
                },
                "required": ["test_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_bookings",
            "description": "List the signed-in user's bookings, optionally filtered by status (PENDING, CONFIRMED, FAILED, CANCELLED).",
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {"type": "string", "description": "Optional status filter"}
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_booking",
            "description": "Get details of one of the signed-in user's bookings, including its payments.",
            "parameters": {
                "type": "object",
                "properties": {
                    "booking_id": {"type": "integer", "description": "Booking ID"}
                },
                "required": ["booking_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_payments",
            "description": "List the signed-in user's payments, optionally filtered by status (PENDING, SUCCESS, FAILED).",
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {"type": "string", "description": "Optional status filter"}
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_booking",
            "description": "Create a booking for the signed-in user. Call this IMMEDIATELY when the user asks to book an appointment, after finding centre_test_id with find_centres_for_test or list_centres. The dashboard shows an approval card, so do not ask first.",
            "parameters": {
                "type": "object",
                "properties": {
                    "centre_test_id": {
                        "type": "integer",
                        "description": "ID of the centre/test pricing row",
                    },
                    "appointment_at": {
                        "type": "string",
                        "description": "Future appointment date/time in ISO 8601 with timezone, e.g. 2027-01-10T10:30:00+05:30",
                    },
                },
                "required": ["centre_test_id", "appointment_at"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_booking",
            "description": "Cancel one of the signed-in user's PENDING bookings. Call it as soon as the user asks to cancel, using list_bookings to find the ID. The dashboard shows an approval card.",
            "parameters": {
                "type": "object",
                "properties": {
                    "booking_id": {"type": "integer", "description": "Booking ID"}
                },
                "required": ["booking_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_payment",
            "description": "Start a simulated payment for one of the signed-in user's PENDING bookings. Call it as soon as the user asks to pay, using list_bookings to find the ID. The dashboard shows an approval card.",
            "parameters": {
                "type": "object",
                "properties": {
                    "booking_id": {"type": "integer", "description": "Booking ID"}
                },
                "required": ["booking_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_refunds",
            "description": "List the signed-in user's refunds, optionally filtered by booking_id. Shows amounts, percentages, reasons and the refund agent's rationale.",
            "parameters": {
                "type": "object",
                "properties": {
                    "booking_id": {
                        "type": "integer",
                        "description": "Optional booking ID filter",
                    }
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_refund",
            "description": "Get details of one refund, including the agent's decision rationale and feedback.",
            "parameters": {
                "type": "object",
                "properties": {
                    "refund_id": {"type": "integer", "description": "Refund ID"}
                },
                "required": ["refund_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "refund_policy",
            "description": "Explain the refund policy: time tiers, reason overrides and eligibility. Use when the user asks about refund rules.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "request_refund",
            "description": "Cancel a confirmed booking and ask the local refund agent to decide a refund based on the user's reason and timing. Requires user confirmation in the dashboard.",
            "parameters": {
                "type": "object",
                "properties": {
                    "booking_id": {"type": "integer", "description": "Booking ID"},
                    "reason": {
                        "type": "string",
                        "description": "The user's reason for cancelling, e.g. 'medical emergency'",
                    },
                },
                "required": ["booking_id", "reason"],
            },
        },
    },
]


def execute(name: str, args: dict, db: Session, user: User) -> dict:
    """Run a tool and always return a JSON-serialisable result."""
    tool = ALL_TOOLS.get(name)
    if tool is None:
        return {"success": False, "error": f"Unknown tool: {name}"}
    try:
        result = tool(db, user, args or {})
        return {"success": True, "data": result}
    except HTTPException as exc:
        return {"success": False, "error": str(exc.detail)}
    except (KeyError, TypeError, ValueError) as exc:
        return {"success": False, "error": f"Invalid arguments: {exc}"}
    except Exception as exc:  # keep the model alive if a tool fails
        return {"success": False, "error": str(exc)}


def build_preview(name: str, args: dict, db: Session, user: User) -> str:
    """Human-readable text for the confirmation card."""
    try:
        if name == "create_booking":
            centre_test = db.get(CentreTest, int(args["centre_test_id"]))
            if centre_test is None:
                return f"Create a booking (centre/test #{args.get('centre_test_id')})"
            centre = db.get(DiagnosticCentre, centre_test.centre_id)
            test = db.get(DiagnosticTest, centre_test.test_id)
            return (
                f"Book {test.name if test else 'test'} at "
                f"{centre.name if centre else 'centre'} "
                f"({centre.location if centre else ''}) for "
                f"{args.get('appointment_at')} — {_num(centre_test.price)}"
            )
        if name in {"cancel_booking", "create_payment"}:
            booking = db.get(Booking, int(args["booking_id"]))
            verb = "Cancel booking" if name == "cancel_booking" else "Start payment for booking"
            if booking is None:
                return f"{verb} #{args.get('booking_id')}"
            return (
                f"{verb} #{booking.id} — amount {_num(booking.amount)}, "
                f"status {booking.status}"
            )
        if name == "request_refund":
            booking = db.get(Booking, int(args["booking_id"]))
            reason = str(args.get("reason") or "")[:160]
            return (
                f"Cancel booking #{args.get('booking_id')} and request a refund "
                f"({booking.status if booking else 'unknown status'}) — reason: {reason}"
            )
    except (KeyError, TypeError, ValueError):
        pass
    return f"Run {TOOL_LABELS.get(name, name)} with {args}"
