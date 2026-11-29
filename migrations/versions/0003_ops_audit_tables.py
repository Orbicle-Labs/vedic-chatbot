"""The audit tables of the schema ops (task D1.3).

Revision: 0003
Follows: 0002

ask_log      one row per question, enough to replay it: the question, the earlier turns, the
             pipeline's record (route, forms, passages found and chosen, decision, the model
             calls) and the versions of the app and its config. It holds the user's question,
             so it is kept as config/app.yaml says (`logging.keep_question_text_days`).
llm_calls    one row per attempt at a model call, with tokens, cost and time. No text
jobs         batch jobs: their state, item counts, the worst case held and the real cost
spend_daily  model spend per day and provider
feedback     reports from the "report this answer" button

Nothing here points into lib or kb, so a rebuild of the library never waits on these tables.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | None = None
depends_on: str | None = None

S = "ops"


def _now() -> sa.TextClause:
    return sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "ask_log",
        sa.Column("request_id", sa.Text(), primary_key=True),
        sa.Column("ts", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("session_id", sa.Text(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("route", sa.Text()),
        sa.Column("language", sa.Text()),
        sa.Column("decision", sa.Text()),
        sa.Column("error", sa.Text()),
        sa.Column("cost_usd", sa.Numeric(12, 6), server_default="0", nullable=False),
        sa.Column("total_ms", sa.Integer()),
        sa.Column("earlier", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column("record", postgresql.JSONB(), nullable=False),
        sa.Column("versions", postgresql.JSONB(), server_default="{}", nullable=False),
        schema=S,
    )
    op.create_index("ix_ask_log_ts", "ask_log", ["ts"], schema=S)
    op.create_index("ix_ask_log_session_id", "ask_log", ["session_id"], schema=S)

    op.create_table(
        "llm_calls",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("call_id", sa.Text(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("role", sa.Text()),
        sa.Column("prompt", sa.Text()),
        sa.Column("prompt_sha", sa.Text()),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("stop_reason", sa.Text()),
        sa.Column("input_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("output_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("thinking_tokens", sa.Integer()),
        sa.Column("cache_read_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cache_write_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("items", sa.Integer(), server_default="1", nullable=False),
        sa.Column("cost_usd", sa.Numeric(14, 8), server_default="0", nullable=False),
        sa.Column("cost_complete", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column("request_id", sa.Text()),
        sa.Column("error", sa.Text()),
        sa.UniqueConstraint("call_id", "attempt", "status", "ts", name="uq_llm_calls_attempt"),
        schema=S,
    )
    op.create_index("ix_llm_calls_day", "llm_calls", ["day"], schema=S)
    op.create_index("ix_llm_calls_call_id", "llm_calls", ["call_id"], schema=S)

    op.create_table(
        "jobs",
        sa.Column("job_id", sa.Text(), primary_key=True),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),  # messages or embeddings
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("role", sa.Text()),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("prompt", sa.Text()),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("items", sa.Integer(), nullable=False),
        sa.Column("worst_usd", sa.Numeric(14, 6), nullable=False),
        sa.Column("cost_usd", sa.Numeric(14, 8), server_default="0", nullable=False),
        sa.Column("cost_complete", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("counts", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("created", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        schema=S,
    )

    op.create_table(
        "spend_daily",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("provider", sa.Text(), primary_key=True),
        sa.Column("cost_usd", sa.Numeric(14, 8), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("cost_complete", sa.Boolean(), nullable=False),
        sa.Column("updated", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        schema=S,
    )

    op.create_table(
        "feedback",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("ts", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("request_id", sa.Text(), nullable=False),
        sa.Column("session_id", sa.Text()),
        sa.Column("kind", sa.Text(), nullable=False),  # wrong, unclear, offensive, other
        sa.Column("note", sa.Text()),
        sa.Column("status", sa.Text(), server_default="open", nullable=False),
        schema=S,
    )
    op.create_index("ix_feedback_request_id", "feedback", ["request_id"], schema=S)


def downgrade() -> None:
    op.drop_table("feedback", schema=S)
    op.drop_table("spend_daily", schema=S)
    op.drop_table("jobs", schema=S)
    op.drop_table("llm_calls", schema=S)
    op.drop_table("ask_log", schema=S)
