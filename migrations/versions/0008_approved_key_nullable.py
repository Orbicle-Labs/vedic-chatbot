"""An approved answer may have no exact key (task D2.5).

Revision: 0008
Follows: 0007

Session C's exact match (D-62) keys the question as typed and is skipped after earlier turns.
So an answer approved from a follow-up gets no exact key, only its standalone question, which
the usual match embeds. `qa.approved_answers.question_key` may then be null. The unique index
on (question_key, language) for approved answers stays: nulls do not collide.
Migration turn #159.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | None = None
depends_on: str | None = None

QA = "qa"


def upgrade() -> None:
    op.alter_column(
        "approved_answers", "question_key", existing_type=sa.Text(), nullable=True, schema=QA
    )


def downgrade() -> None:
    # Refused by the database while an approved answer has no exact key.
    op.alter_column(
        "approved_answers", "question_key", existing_type=sa.Text(), nullable=False, schema=QA
    )
