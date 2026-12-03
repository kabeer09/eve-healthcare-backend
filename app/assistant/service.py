"""Conversation orchestration: local tool loop + human confirmation."""

import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant import llm
from app.assistant.models import (
    AssistantConfirmation,
    AssistantConversation,
    AssistantTurn,
)
from app.assistant.tools import (
    ACTION_TOOLS,
    TOOL_LABELS,
    TOOL_SPECS,
    build_preview,
    execute,
)
from app.models.user import User

MAX_TOOL_ROUNDS = 8
MAX_HISTORY_MESSAGES = 30


class ConflictError(RuntimeError):
    """A conversation already has an action waiting for approval."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _system_prompt(user: User) -> dict:
    today = _now().strftime("%Y-%m-%d")
    return {
        "role": "system",
        "content": (
            "You are the EVE Healthcare assistant in the dashboard. You help the "
            f"signed-in user, {user.name} ({user.email}), book diagnostic tests and "
            "understand bookings and payments.\n"
            f"Today's date is {today}. Prices are in Indian Rupees (INR, ₹); "
            "use ₹ and INR when mentioning prices.\n"
            "Rules:\n"
            "- Use tools for every factual claim about centres, tests, bookings or "
            "payments. Never invent IDs, prices, dates or statuses.\n"
            "- Refunds are decided by a separate local refund agent when a confirmed "
            "booking is cancelled with a reason. Use read tools list_refunds, "
            "get_refund and refund_policy to answer refund questions.\n"
            "- Read tools run immediately. Action tools (create_booking, "
            "cancel_booking, create_payment, request_refund) are NOT executed by you: the app shows "
            "an approval card. When you call one, briefly tell the user what is "
            "waiting for approval and ask them to approve or cancel. Never say the "
            "action is already done.\n"
            "- When the user clearly asks to book, cancel, pay or request a refund, CALL THE ACTION "
            "TOOL right away once you have the IDs. Do not ask for permission in "
            "chat first — the approval card is the permission step. Never answer "
            "with 'would you like me to proceed' when you already have the details.\n"
            "- If a tool returns an error, explain it plainly. Do not retry blindly.\n"
            "- Be concise and friendly. Use short markdown lists when helpful.\n"
            "- Do not give medical advice or diagnose conditions; this app only "
            "helps book diagnostic tests."
        ),
    }


def create_conversation(db: Session, user: User, title: str | None = None) -> AssistantConversation:
    conversation = AssistantConversation(
        user_id=user.id,
        title=(title or "New conversation").strip()[:200] or "New conversation",
        messages=[],
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


def list_conversations(db: Session, user: User) -> list[AssistantConversation]:
    return list(
        db.scalars(
            select(AssistantConversation)
            .where(AssistantConversation.user_id == user.id)
            .order_by(AssistantConversation.updated_at.desc())
        ).all()
    )


def get_conversation(
    db: Session, user: User, conversation_id: int
) -> AssistantConversation | None:
    conversation = db.get(AssistantConversation, conversation_id)
    if conversation is None or conversation.user_id != user.id:
        return None
    return conversation


def has_pending_action(db: Session, conversation_id: int) -> bool:
    return (
        db.scalar(
            select(AssistantConfirmation.id)
            .join(AssistantTurn, AssistantConfirmation.turn_id == AssistantTurn.id)
            .where(
                AssistantTurn.conversation_id == conversation_id,
                AssistantConfirmation.status == "PENDING",
            )
            .limit(1)
        )
        is not None
    )


def run_turn(
    db: Session,
    user: User,
    conversation: AssistantConversation,
    question: str,
) -> AssistantTurn:
    """Run one user message through the local model and persist the result."""
    if has_pending_action(db, conversation.id):
        raise ConflictError("Approve or cancel the pending action before continuing")

    turn = AssistantTurn(
        conversation_id=conversation.id,
        user_id=user.id,
        question=question,
        answer="",
        status="IN_PROGRESS",
        steps=[],
    )
    db.add(turn)
    db.commit()
    db.refresh(turn)

    messages = list(conversation.messages or [])
    messages.append({"role": "user", "content": question})
    conversation.messages = messages

    llm_messages = [_system_prompt(user)] + messages[-MAX_HISTORY_MESSAGES:]
    steps: list[dict] = []
    pending: list[AssistantConfirmation] = []
    answer = ""
    failed = False

    try:
        for round_index in range(MAX_TOOL_ROUNDS):
            message = llm.chat(
                llm_messages,
                tools=TOOL_SPECS if round_index < MAX_TOOL_ROUNDS - 1 else None,
            )
            calls = llm.normalize_tool_calls(message)
            content = (message.get("content") or "").strip()

            if not calls:
                answer = content
                break

            assistant_message = {
                "role": "assistant",
                "content": content,
                "tool_calls": [
                    {
                        "id": call.get("id") or f"call_{index}",
                        "type": "function",
                        "function": {
                            "name": call["name"],
                            "arguments": call["arguments"],
                        },
                    }
                    for index, call in enumerate(calls)
                ],
            }
            llm_messages.append(assistant_message)
            messages.append(assistant_message)

            for call in calls:
                name, args = call["name"], call["arguments"]
                if name in ACTION_TOOLS:
                    confirmation = AssistantConfirmation(
                        turn_id=turn.id,
                        user_id=user.id,
                        tool_name=name,
                        args=args,
                        preview=build_preview(name, args, db, user),
                    )
                    db.add(confirmation)
                    db.flush()
                    pending.append(confirmation)
                    result = {
                        "requires_confirmation": True,
                        "confirmation_id": confirmation.id,
                        "preview": confirmation.preview,
                    }
                    steps.append(
                        {
                            "name": name,
                            "label": TOOL_LABELS.get(name, name),
                            "kind": "action",
                            "status": "awaiting_approval",
                            "preview": confirmation.preview,
                            "confirmation_id": confirmation.id,
                        }
                    )
                else:
                    result = execute(name, args, db, user)
                    steps.append(
                        {
                            "name": name,
                            "label": TOOL_LABELS.get(name, name),
                            "kind": "read",
                            "status": "ok" if result.get("success") else "error",
                            "result": result,
                        }
                    )

                tool_message = {
                    "role": "tool",
                    "tool_call_id": call.get("id") or "call_0",
                    "content": json.dumps(result, default=str),
                }
                llm_messages.append(tool_message)
                messages.append(tool_message)

            db.commit()

            if pending:
                follow_up = llm.chat(
                    llm_messages
                    + [
                        {
                            "role": "user",
                            "content": (
                                "The action is now waiting for the user's approval. "
                                "In one or two sentences, say what is waiting and ask "
                                "them to approve or cancel. Do not claim it happened."
                            ),
                        }
                    ],
                    tools=None,
                )
                answer = (follow_up.get("content") or "").strip()
                break
        else:
            answer = "I used all my tool steps for that question. Please try a shorter request."

        if not answer:
            answer = "Done. Let me know if you need anything else."

    except llm.LLMError as exc:
        answer = f"Sorry — I can't reach the local model right now. {exc}"
        failed = True
        for confirmation in pending:
            confirmation.status = "REJECTED"
            confirmation.resolved_at = _now()

    messages.append({"role": "assistant", "content": answer})
    conversation.messages = messages
    conversation.updated_at = _now()
    turn.answer = answer
    turn.status = (
        "FAILED" if failed else
        "AWAITING_CONFIRMATION" if pending else
        "COMPLETED"
    )
    turn.steps = steps
    turn.completed_at = _now()
    db.commit()
    db.refresh(turn)
    return turn


def _approval_summary(name: str, data: dict | None) -> str:
    data = data or {}
    if name == "create_booking":
        return (
            f"Booking #{data.get('id')} was created for "
            f"{data.get('test')} at {data.get('centre')} on "
            f"{data.get('appointment_at')} (status {data.get('status')})."
        )
    if name == "cancel_booking":
        return f"Booking #{data.get('id')} was cancelled."
    if name == "create_payment":
        return (
            f"Payment #{data.get('id')} was created for booking "
            f"#{data.get('booking_id')} (status {data.get('status')})."
        )
    return "The action was completed."


def resolve_confirmation(
    db: Session,
    user: User,
    confirmation_id: int,
    approve: bool,
) -> tuple[AssistantConfirmation, str]:
    confirmation = db.get(AssistantConfirmation, confirmation_id)
    if confirmation is None or confirmation.user_id != user.id:
        raise LookupError("Confirmation not found")
    if confirmation.status != "PENDING":
        raise ConflictError("This action has already been resolved")

    turn = db.get(AssistantTurn, confirmation.turn_id)
    if turn is None:
        raise LookupError("Turn not found")

    if approve:
        result = execute(confirmation.tool_name, confirmation.args, db, user)
        confirmation.result = result
        if result.get("success"):
            confirmation.status = "APPROVED"
            summary = _approval_summary(confirmation.tool_name, result.get("data"))
        else:
            confirmation.status = "FAILED"
            summary = (
                "The action could not be completed: "
                f"{result.get('error', 'unknown error')}"
            )
    else:
        confirmation.status = "REJECTED"
        summary = "You cancelled the action. Nothing was changed."

    confirmation.resolved_at = _now()

    other_pending = list(
        db.scalars(
            select(AssistantConfirmation).where(
                AssistantConfirmation.turn_id == turn.id,
                AssistantConfirmation.status == "PENDING",
            )
        ).all()
    )
    turn.status = "AWAITING_CONFIRMATION" if other_pending else "COMPLETED"
    turn.answer = f"{turn.answer}\n\n{summary}".strip()
    turn.completed_at = _now()

    conversation = db.get(AssistantConversation, turn.conversation_id)
    if conversation is not None:
        messages = list(conversation.messages or [])
        messages.append({"role": "assistant", "content": summary})
        conversation.messages = messages
        conversation.updated_at = _now()

    db.commit()
    db.refresh(confirmation)
    return confirmation, summary
