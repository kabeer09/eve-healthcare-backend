from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models.booking import Booking
from app.models.centre_test import CentreTest
from app.models.user import User
from app.refunds import service as refund_service
from app.schemas.booking import BookingCreate, BookingResponse, CancelBookingIn


router = APIRouter(
    prefix="/bookings",
    tags=["Bookings"],
)


@router.post(
    "/",
    response_model=BookingResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_booking(
    data: BookingCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # 1. Check appointment time
    if data.appointment_at <= datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Appointment time must be in the future",
        )

    # 2. Find the centre-test combination
    centre_test = db.get(CentreTest, data.centre_test_id)

    if centre_test is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Centre test not found",
        )

    # 3. Prevent duplicate booking for the same user,
    #    centre/test and appointment time
    existing_booking = db.scalar(
        select(Booking).where(
            Booking.user_id == current_user.id,
            Booking.centre_test_id == data.centre_test_id,
            Booking.appointment_at == data.appointment_at,
            Booking.status.in_(["PENDING", "CONFIRMED"]),
        )
    )

    if existing_booking:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already have an active booking for this appointment",
        )

    # 4. Get price from database
    amount = centre_test.price

    # 5. Create booking
    booking = Booking(
        user_id=current_user.id,
        centre_test_id=data.centre_test_id,
        appointment_at=data.appointment_at,
        amount=amount,
        status="PENDING",
    )

    db.add(booking)
    db.commit()
    db.refresh(booking)

    return booking


@router.get(
    "/",
    response_model=list[BookingResponse],
)
def list_my_bookings(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    bookings = db.scalars(
        select(Booking)
        .where(Booking.user_id == current_user.id)
        .order_by(Booking.created_at.desc())
    ).all()

    return bookings


@router.get(
    "/{booking_id}",
    response_model=BookingResponse,
)
def get_booking(
    booking_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    booking = db.get(Booking, booking_id)

    if booking is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Booking not found",
        )

    if booking.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not allowed to access this booking",
        )

    return booking


@router.patch(
    "/{booking_id}/cancel",
    response_model=BookingResponse,
)
def cancel_booking(
    booking_id: int,
    data: CancelBookingIn | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    booking = db.get(Booking, booking_id)

    if booking is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Booking not found",
        )

    if booking.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not allowed to modify this booking",
        )

    if booking.status not in {"PENDING", "CONFIRMED"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only pending or confirmed bookings can be cancelled",
        )

    # A confirmed booking usually has a successful payment. Ask the local
    # refund agent to decide the payout before the booking is cancelled.
    refund = None
    if booking.status == "CONFIRMED":
        reason = data.reason if data is not None else None
        refund = refund_service.create_refund(db, current_user, booking, reason)

    booking.status = "CANCELLED"

    db.commit()
    db.refresh(booking)

    if refund is not None:
        booking.refund_id = refund.id
        booking.refund_amount = refund.amount
        booking.refund_status = refund.status

    return booking


