"""Create the four schemas and the flags table.

Revision: 0001
Follows: nothing

lib   the library as delivered: mantras, works, records, sections, passages
kb    what we build on it: word index, dictionary, topics, cards, sets
qa    approved answers
ops   audit rows, model calls, jobs, flags, spend
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None

SCHEMAS = ("lib", "kb", "qa", "ops")


def upgrade() -> None:
    for schema in SCHEMAS:
        op.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")

    op.create_table(
        "flags",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        schema="ops",
    )
    # mode: normal | approved_only | passages_only | off   (the kill switch, see ARCHITECTURE 12)
    op.execute("INSERT INTO ops.flags (key, value) VALUES ('mode', 'normal')")


def downgrade() -> None:
    op.drop_table("flags", schema="ops")
    # Schemas are left in place on purpose. Dropping them would take other sessions' tables along.
