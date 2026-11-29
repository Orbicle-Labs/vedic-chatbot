"""Create the four schemas and the flags table.

Revision: 0001
Follows: nothing

lib   the library as delivered: works, mantras, records and their fields
kb    what we build on it: lookups, word index, vectors
qa    approved answers
ops   question log, model calls, feedback, flags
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
    # mode: normal | approved_only | off   (the operating mode, see config/app.yaml)
    op.execute("INSERT INTO ops.flags (key, value) VALUES ('mode', 'normal')")


def downgrade() -> None:
    op.drop_table("flags", schema="ops")
    # Schemas are left in place on purpose: later migrations own the tables inside them.
