from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models.booking import Booking
from app.models.payment import Payment
from app.models.user import User
from app.schemas.payment import (
    PaymentCreate,
    PaymentResponse,
    PaymentWebhook,
)

router = APIRouter(
    prefix="/payments",
    tags=["Payments"],
)


@router.post(
    "/",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_payment(
    data: PaymentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    booking = db.get(Booking, data.booking_id)

    if booking is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Booking not found",
        )

    # Users can only pay for their own bookings.
    if booking.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not allowed to pay for this booking",
        )

    # Only pending bookings can be paid.
    if booking.status != "PENDING":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only pending bookings can be paid",
        )

    # Prevent multiple active payments for the same booking.
    existing_payment = db.scalar(
        select(Payment).where(
            Payment.booking_id == booking.id,
            Payment.status.in_(["PENDING", "SUCCESS"]),
        )
    )

    if existing_payment:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Payment already exists for this booking",
        )

    # Amount is taken from the booking/database,
    # not from the client request.
    payment = Payment(
        booking_id=booking.id,
        provider_payment_id=f"pay_{uuid4().hex}",
        amount=booking.amount,
        status="PENDING",
    )

    db.add(payment)
    db.commit()
    db.refresh(payment)

    return payment


@router.post("/webhook/")
def payment_webhook(
    data: PaymentWebhook,
    db: Session = Depends(get_db),
):
    # ---------------------------------------------------------
    # 1. Validate payment status
    # ---------------------------------------------------------

    if data.status not in {"SUCCESS", "FAILED"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid payment status",
        )

    # ---------------------------------------------------------
    # 2. Check whether this webhook event was already processed
    # ---------------------------------------------------------

    existing_event = db.scalar(
        select(Payment).where(
            Payment.event_id == data.event_id
        )
    )

    if existing_event:
        return {
            "message": "Webhook already processed",
            "payment_id": existing_event.id,
            "status": existing_event.status,
        }

    # ---------------------------------------------------------
    # 3. Find payment by provider payment ID
    # ---------------------------------------------------------

    payment = db.scalar(
        select(Payment).where(
            Payment.provider_payment_id
            == data.provider_payment_id
        )
    )

    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found",
        )

    # ---------------------------------------------------------
    # 4. Validate booking
    # ---------------------------------------------------------

    booking = db.get(Booking, data.booking_id)

    if booking is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Booking not found",
        )

    # Make sure the webhook cannot update the wrong booking.
    if payment.booking_id != booking.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment does not belong to this booking",
        )

    # ---------------------------------------------------------
    # 5. Validate amount
    # ---------------------------------------------------------

    if payment.amount != data.amount:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment amount does not match booking amount",
        )

    # ---------------------------------------------------------
    # 6. Update payment
    # ---------------------------------------------------------

    payment.event_id = data.event_id
    payment.status = data.status

    # ---------------------------------------------------------
    # 7. Update booking
    # ---------------------------------------------------------

    if data.status == "SUCCESS":
        if booking.status != "PENDING":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Booking is not pending",
            )

        booking.status = "CONFIRMED"

    elif data.status == "FAILED":
        if booking.status != "PENDING":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Booking is not pending",
            )

        booking.status = "FAILED"

    db.commit()

    return {
        "message": "Webhook processed successfully",
        "payment_id": payment.id,
        "payment_status": payment.status,
        "booking_id": booking.id,
        "booking_status": booking.status,
    }