"""Add price_alerts and automl_runs tables to Alembic migrations.

Revision ID: 0002_alerts_and_automl
Revises: 0001_initial
Create Date: 2027-01-02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_alerts_and_automl"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing = set(insp.get_table_names())

    if "price_alerts" not in existing:
        op.create_table(
            "price_alerts",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("symbol", sa.String(length=32), nullable=False),
            sa.Column("name", sa.String(length=128), nullable=False),
            sa.Column("currency", sa.String(length=16), nullable=False),
            sa.Column("condition", sa.String(length=16), nullable=False),
            sa.Column("target_price", sa.Float(), nullable=True),
            sa.Column("baseline_price", sa.Float(), nullable=True),
            sa.Column("pct_threshold", sa.Float(), nullable=True),
            sa.Column("note", sa.Text(), nullable=False, server_default=""),
            sa.Column("notify_webhook", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("notify_browser", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("repeat_mode", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="ACTIVE"),
            sa.Column("created_at", sa.String(length=64), nullable=False),
            sa.Column("triggered_at", sa.String(length=64), nullable=True),
            sa.Column("triggered_price", sa.Float(), nullable=True),
        )
        op.create_index("ix_price_alerts_symbol", "price_alerts", ["symbol"])
        op.create_index("ix_price_alerts_status", "price_alerts", ["status"])

    if "automl_runs" not in existing:
        op.create_table(
            "automl_runs",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("run_date", sa.String(length=16), nullable=False),
            sa.Column("timestamp_ist", sa.String(length=64), nullable=False),
            sa.Column("trigger", sa.String(length=32), nullable=False, server_default="manual"),
            sa.Column("winner_id", sa.String(length=64), nullable=False),
            sa.Column("winner_label", sa.String(length=160), nullable=False),
            sa.Column("roc_auc", sa.Float(), nullable=True),
            sa.Column("pr_auc", sa.Float(), nullable=True),
            sa.Column("precision_top10_pct", sa.Float(), nullable=True),
            sa.Column("lift_x", sa.Float(), nullable=True),
            sa.Column("brier", sa.Float(), nullable=True),
            sa.Column("selection_score", sa.Float(), nullable=True),
            sa.Column("promoted", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("promotion_reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("symbols_trained", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("train_samples", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("test_samples", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("elapsed_ms", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("champion_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("dataset_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("leaderboard_json", sa.Text(), nullable=False, server_default="[]"),
        )
        op.create_index("ix_automl_runs_run_date", "automl_runs", ["run_date"])


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing = set(insp.get_table_names())
    if "automl_runs" in existing:
        op.drop_table("automl_runs")
    if "price_alerts" in existing:
        op.drop_table("price_alerts")
