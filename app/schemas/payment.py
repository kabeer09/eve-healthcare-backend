from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class PaymentCreate(BaseModel):
    booking_id: int = Field(gt=0)


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    booking_id: int
    provider_payment_id: str | None
    event_id: str | None
    amount: Decimal
    status: str


class PaymentWebhook(BaseModel):
    event_id: str = Field(min_length=1, max_length=100)
    provider_payment_id: str = Field(min_length=1, max_length=100)
    booking_id: int = Field(gt=0)
    amount: Decimal = Field(gt=0)
    status: str


    