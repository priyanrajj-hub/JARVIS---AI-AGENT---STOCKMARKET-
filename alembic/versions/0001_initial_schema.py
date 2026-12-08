"""Initial SQLAlchemy schema for paper trading, sessions, predictions, and RAG memory.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-07
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing = set(insp.get_table_names())

    if "paper_accounts" not in existing:
        op.create_table(
            "paper_accounts",
            sa.Column("session_id", sa.String(length=64), primary_key=True),
            sa.Column("starting_capital", sa.Float(), nullable=False),
            sa.Column("cash_balance", sa.Float(), nullable=False),
            sa.Column("updated_at", sa.String(length=64), nullable=False),
        )

    if "positions" not in existing:
        op.create_table(
            "positions",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("session_id", sa.String(length=64), nullable=False, server_default="default"),
            sa.Column("symbol", sa.String(length=32), nullable=False),
            sa.Column("side", sa.String(length=16), nullable=False),
            sa.Column("product", sa.String(length=16), nullable=False),
            sa.Column("qty", sa.Integer(), nullable=False),
            sa.Column("entry_price", sa.Float(), nullable=False),
            sa.Column("stop_loss", sa.Float(), nullable=True),
            sa.Column("target_price", sa.Float(), nullable=True),
            sa.Column("margin_used", sa.Float(), nullable=False),
            sa.Column("status", sa.String(length=24), nullable=False),
            sa.Column("exit_price", sa.Float(), nullable=True),
            sa.Column("realized_pnl", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("opened_at", sa.String(length=64), nullable=False),
            sa.Column("closed_at", sa.String(length=64), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
        )
        op.create_index("ix_positions_session_id", "positions", ["session_id"])

    if "autobot_state" not in existing:
        op.create_table(
            "autobot_state",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("min_conviction", sa.Float(), nullable=False, server_default="75.0"),
            sa.Column("max_positions", sa.Integer(), nullable=False, server_default="6"),
            sa.Column("last_run_ist", sa.String(length=64), nullable=True),
        )

    if "autobot_logs" not in existing:
        op.create_table(
            "autobot_logs",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("symbol", sa.String(length=32), nullable=False),
            sa.Column("market", sa.String(length=24), nullable=False),
            sa.Column("action", sa.String(length=16), nullable=False),
            sa.Column("conviction", sa.Float(), nullable=False),
            sa.Column("price", sa.Float(), nullable=False),
            sa.Column("qty", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(length=24), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("created_at", sa.String(length=64), nullable=False),
        )

    if "connector_settings" not in existing:
        op.create_table(
            "connector_settings",
            sa.Column("key", sa.String(length=64), primary_key=True),
            sa.Column("value", sa.Text(), nullable=False),
            sa.Column("updated_at", sa.String(length=64), nullable=False),
        )

    if "webhook_events" not in existing:
        op.create_table(
            "webhook_events",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("source", sa.String(length=32), nullable=False),
            sa.Column("symbol", sa.String(length=32), nullable=False),
            sa.Column("action", sa.String(length=16), nullable=False),
            sa.Column("price", sa.Float(), nullable=True),
            sa.Column("payload", sa.Text(), nullable=False),
            sa.Column("executed", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("received_at", sa.String(length=64), nullable=False),
        )

    if "session_predictions" not in existing:
        op.create_table(
            "session_predictions",
            sa.Column("symbol", sa.String(length=32), nullable=False),
            sa.Column("session_date", sa.String(length=24), nullable=False),
            sa.Column("anchor_time_ist", sa.String(length=64), nullable=False),
            sa.Column("anchor_price", sa.Float(), nullable=False),
            sa.Column("anchor_pred_close", sa.Float(), nullable=False),
            sa.Column("anchor_pred_high", sa.Float(), nullable=False),
            sa.Column("anchor_pred_low", sa.Float(), nullable=False),
            sa.Column("anchor_bias", sa.String(length=16), nullable=False),
            sa.Column("anchor_confidence", sa.Float(), nullable=False),
            sa.Column("model_version", sa.String(length=64), nullable=False),
            sa.Column("actual_close", sa.Float(), nullable=True),
            sa.Column("actual_high", sa.Float(), nullable=True),
            sa.Column("actual_low", sa.Float(), nullable=True),
            sa.Column("close_error_pct", sa.Float(), nullable=True),
            sa.Column("high_error_pct", sa.Float(), nullable=True),
            sa.Column("low_error_pct", sa.Float(), nullable=True),
            sa.Column("direction_correct", sa.Integer(), nullable=True),
            sa.Column("metadata_json", sa.Text(), nullable=True),
            sa.Column("updated_at", sa.String(length=64), nullable=False),
            sa.PrimaryKeyConstraint("symbol", "session_date"),
        )

    if "rag_documents" not in existing:
        op.create_table(
            "rag_documents",
            sa.Column("doc_id", sa.String(length=128), primary_key=True),
            sa.Column("symbol", sa.String(length=32), nullable=True),
            sa.Column("category", sa.String(length=64), nullable=False),
            sa.Column("title", sa.String(length=256), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("metadata_json", sa.Text(), nullable=True),
            sa.Column("updated_at", sa.String(length=64), nullable=False),
        )


def downgrade() -> None:
    for tbl in (
        "rag_documents",
        "session_predictions",
        "webhook_events",
        "connector_settings",
        "autobot_logs",
        "autobot_state",
        "positions",
        "paper_accounts",
    ):
        op.drop_table(tbl)
