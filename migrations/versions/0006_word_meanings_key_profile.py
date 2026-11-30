"""The key of kb.word_meanings takes the profile.

Revision: 0006
Follows: 0005

A work may have two word-meaning columns over the same records, each read by its own parser
profile (session X on #103: Subodh's पदार्थ and पदार्थान्वयः). Each profile numbers its entries
from 1 within a record, so the key becomes (record_id, position, profile). No row changes.
Migration turn #123.
"""

from __future__ import annotations

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | None = None
depends_on: str | None = None

S = "kb"
TABLE = "word_meanings"
KEY = "pk_word_meanings"


def upgrade() -> None:
    op.drop_constraint(KEY, TABLE, schema=S, type_="primary")
    op.create_primary_key(KEY, TABLE, ["record_id", "position", "profile"], schema=S)


def downgrade() -> None:
    # Refused by the database while two profiles hold the same record and position.
    op.drop_constraint(KEY, TABLE, schema=S, type_="primary")
    op.create_primary_key(KEY, TABLE, ["record_id", "position"], schema=S)
