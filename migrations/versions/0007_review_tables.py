"""The review tables (task D2.5): the committee's approved answers and its log.

Revision: 0007
Follows: 0006

ops.ask_log.shown       the answer as the visitor saw it: its sentences with their citations,
                        the references and their numbers, the related mantras and the parts. A
                        reported answer can then be approved as it was shown. Library text, kept
                        in the database only, never in Git.
ops.feedback.handled_at when a reviewer approved or retired the answer a report is about, and
ops.feedback.handled_by the reviewer's label (the admin token's label, never an address)
qa.approved_answers     one row per answer the committee looks at: a draft, approved or
                        retired. The question in its standalone form, its exact key (session
                        C's `exact_key`, D-62), its language, the answer, and the question's
                        vector for the nearest match. At most one approved answer per key and
                        language.
qa.review_log           one row per decision: approved, retired, turned down, handled.

Migration turn #159. Nothing here points into lib or kb.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | None = None
depends_on: str | None = None

OPS = "ops"
QA = "qa"


def _now() -> sa.TextClause:
    return sa.text("now()")


def upgrade() -> None:
    op.add_column("ask_log", sa.Column("shown", postgresql.JSONB()), schema=OPS)
    op.add_column("feedback", sa.Column("handled_at", sa.DateTime(timezone=True)), schema=OPS)
    op.add_column("feedback", sa.Column("handled_by", sa.Text()), schema=OPS)

    op.create_table(
        "approved_answers",
        sa.Column("approved_answer_id", sa.Text(), primary_key=True),
        sa.Column("status", sa.Text(), nullable=False),  # draft, approved or retired
        sa.Column("source", sa.Text(), nullable=False),  # draft or reported
        sa.Column("source_request_id", sa.Text()),  # the ask_log row a reported answer came from
        sa.Column("question", sa.Text(), nullable=False),  # standalone form
        sa.Column("question_key", sa.Text(), nullable=False),  # session C's exact_key
        sa.Column("language", sa.Text(), nullable=False),  # the reply language: en, hi
        sa.Column("decision", sa.Text()),
        sa.Column("answer", postgresql.JSONB(), nullable=False),
        sa.Column("vector", postgresql.ARRAY(sa.REAL())),
        sa.Column("created", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("decided", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "status in ('draft', 'approved', 'retired')", name="ck_approved_answers_status"
        ),
        sa.CheckConstraint("source in ('draft', 'reported')", name="ck_approved_answers_source"),
        schema=QA,
    )
    op.create_index(
        "ux_approved_answers_key",
        "approved_answers",
        ["question_key", "language"],
        unique=True,
        schema=QA,
        postgresql_where=sa.text("status = 'approved'"),
    )
    op.create_index("ix_approved_answers_status", "approved_answers", ["status"], schema=QA)

    op.create_table(
        "review_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("ts", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("item_id", sa.Text(), nullable=False),  # an answer ID or a request ID
        sa.Column("approved_answer_id", sa.Text()),
        sa.Column("action", sa.Text(), nullable=False),  # approved, retired, handled
        sa.Column("reviewer", sa.Text(), nullable=False),  # the admin token's label
        sa.Column("note", sa.Text()),
        schema=QA,
    )
    op.create_index("ix_review_log_item_id", "review_log", ["item_id"], schema=QA)


def downgrade() -> None:
    op.drop_index("ix_review_log_item_id", "review_log", schema=QA)
    op.drop_table("review_log", schema=QA)
    op.drop_index("ix_approved_answers_status", "approved_answers", schema=QA)
    op.drop_index("ux_approved_answers_key", "approved_answers", schema=QA)
    op.drop_table("approved_answers", schema=QA)
    op.drop_column("feedback", "handled_by", schema=OPS)
    op.drop_column("feedback", "handled_at", schema=OPS)
    op.drop_column("ask_log", "shown", schema=OPS)
