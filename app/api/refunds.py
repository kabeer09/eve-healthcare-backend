"""Refund history, policy and feedback endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models.user import User
from app.refunds import policy, service
from app.schemas.refund import (
    RefundFeedbackIn,
    RefundPolicyResponse,
    RefundResponse,
)

router = APIRouter(prefix="/refunds", tags=["Refunds"])


@router.get("/policy", response_model=RefundPolicyResponse)
def refund_policy():
    return policy.policy_explanation()


@router.get("/", response_model=list[RefundResponse])
def list_refunds(
    booking_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return service.list_refunds(db, current_user, booking_id)


@router.get("/{refund_id}", response_model=RefundResponse)
def get_refund(
    refund_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    refund = service.get_refund(db, current_user, refund_id)
    if refund is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Refund not found"
        )
    return refund


@router.post("/{refund_id}/feedback", response_model=RefundResponse)
def refund_feedback(
    refund_id: int,
    data: RefundFeedbackIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        refund = service.set_feedback(
            db, current_user, refund_id, data.feedback, data.note
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    if refund is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Refund not found"
        )
    return refund
