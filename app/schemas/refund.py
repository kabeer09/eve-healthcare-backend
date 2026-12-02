from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class RefundResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    booking_id: int
    payment_id: int
    amount: Decimal
    percentage: Decimal
    suggested_percentage: Decimal | None = None
    status: str
    reason_category: str
    reason: str
    agent_rationale: str
    hours_before_appointment: Decimal
    feedback: str | None = None
    feedback_note: str | None = None
    created_at: datetime
    updated_at: datetime


class RefundFeedbackIn(BaseModel):
    feedback: str = Field(pattern="^(helpful|unhelpful)$")
    note: str | None = Field(default=None, max_length=1000)


class RefundPolicyResponse(BaseModel):
    policy: str
    time_tiers: list[dict]
    full_refund_categories: list[str]
    all_categories: list[str]
