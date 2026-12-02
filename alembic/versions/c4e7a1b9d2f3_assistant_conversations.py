"""assistant conversations, turns and confirmations

Revision ID: c4e7a1b9d2f3
Revises: 2c57b9833f6b
Create Date: 2026-12-02 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c4e7a1b9d2f3"
down_revision: Union[str, Sequence[str], None] = "2c57b9833f6b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "assistant_conversations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("messages", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_assistant_conversations_id"),
        "assistant_conversations",
        ["id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_assistant_conversations_user_id"),
        "assistant_conversations",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "assistant_turns",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("conversation_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("steps", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["assistant_conversations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_assistant_turns_id"), "assistant_turns", ["id"], unique=False
    )
    op.create_index(
        op.f("ix_assistant_turns_conversation_id"),
        "assistant_turns",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_assistant_turns_user_id"),
        "assistant_turns",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "assistant_confirmations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("turn_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("tool_name", sa.String(length=80), nullable=False),
        sa.Column("args", sa.JSON(), nullable=False),
        sa.Column("preview", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["turn_id"], ["assistant_turns.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_assistant_confirmations_id"),
        "assistant_confirmations",
        ["id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_assistant_confirmations_turn_id"),
        "assistant_confirmations",
        ["turn_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_assistant_confirmations_user_id"),
        "assistant_confirmations",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_assistant_confirmations_user_id"),
        table_name="assistant_confirmations",
    )
    op.drop_index(
        op.f("ix_assistant_confirmations_turn_id"),
        table_name="assistant_confirmations",
    )
    op.drop_index(
        op.f("ix_assistant_confirmations_id"), table_name="assistant_confirmations"
    )
    op.drop_table("assistant_confirmations")
    op.drop_index(
        op.f("ix_assistant_turns_user_id"), table_name="assistant_turns"
    )
    op.drop_index(
        op.f("ix_assistant_turns_conversation_id"), table_name="assistant_turns"
    )
    op.drop_index(op.f("ix_assistant_turns_id"), table_name="assistant_turns")
    op.drop_table("assistant_turns")
    op.drop_index(
        op.f("ix_assistant_conversations_user_id"),
        table_name="assistant_conversations",
    )
    op.drop_index(
        op.f("ix_assistant_conversations_id"), table_name="assistant_conversations"
    )
    op.drop_table("assistant_conversations")
