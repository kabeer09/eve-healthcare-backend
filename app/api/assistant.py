"""Dashboard + local-model assistant API."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.assistant import llm, service
from app.assistant.tools import execute
from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models.user import User

router = APIRouter(prefix="/assistant", tags=["Assistant"])


# ---------------------------------------------------------------------------
# schemas
# ---------------------------------------------------------------------------

class ConversationIn(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ConfirmationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    turn_id: int
    tool_name: str
    preview: str
    status: str
    args: dict
    result: dict | None = None
    created_at: datetime
    resolved_at: datetime | None = None


class TurnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    conversation_id: int
    question: str
    answer: str
    status: str
    steps: list[dict]
    created_at: datetime
    completed_at: datetime | None = None
    confirmations: list[ConfirmationOut] = []


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationDetail(ConversationOut):
    turns: list[TurnOut]


class MessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class ConfirmationIn(BaseModel):
    approve: bool


# ---------------------------------------------------------------------------
# routes
# ---------------------------------------------------------------------------

@router.get("/config")
def assistant_config():
    return {
        "provider": llm.provider(),
        "model": llm.active_model(),
        "base_url": llm.active_base_url(),
        "available": llm.is_available(),
    }


@router.get("/dashboard")
def dashboard_data(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Everything the dashboard needs in one request."""
    return {
        "summary": execute("dashboard_summary", {}, db, current_user),
        "centres": execute("list_centres", {}, db, current_user),
        "tests": execute("list_tests", {}, db, current_user),
        "bookings": execute("list_bookings", {}, db, current_user),
        "payments": execute("list_payments", {}, db, current_user),
        "refunds": execute("list_refunds", {}, db, current_user),
    }


@router.post(
    "/conversations",
    response_model=ConversationOut,
    status_code=status.HTTP_201_CREATED,
)
def create_conversation(
    data: ConversationIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return service.create_conversation(db, current_user, data.title)


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return service.list_conversations(db, current_user)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(
    conversation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    conversation = service.get_conversation(db, current_user, conversation_id)
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )
    return conversation


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=TurnOut,
    status_code=status.HTTP_201_CREATED,
)
def post_message(
    conversation_id: int,
    data: MessageIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    conversation = service.get_conversation(db, current_user, conversation_id)
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )
    try:
        return service.run_turn(db, current_user, conversation, data.content.strip())
    except service.ConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.post("/confirmations/{confirmation_id}/answer", response_model=ConfirmationOut)
def answer_confirmation(
    confirmation_id: int,
    data: ConfirmationIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        confirmation, _ = service.resolve_confirmation(
            db, current_user, confirmation_id, data.approve
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except service.ConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    return confirmation
