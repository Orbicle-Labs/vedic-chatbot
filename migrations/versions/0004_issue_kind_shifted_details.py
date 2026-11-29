"""Allow the issue kind shifted_details in lib.data_issues (D-59).

Revision: 0004
Follows: 0003

The ingest records each Atharvaveda mantra whose seer, deity and metre cells hold another
column's kind of name as an issue of the kind `shifted_details` (#62, #63). The check on
`kind` listed the seven kinds of A1.3 only. This replaces it with the same list plus the new
kind. No table and no row changes. Migration turn #82.
"""

from __future__ import annotations

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | None = None
depends_on: str | None = None

TABLE = "data_issues"
SCHEMA = "lib"
CHECK = "ck_data_issues_kind"
KINDS_0002 = (
    "unreadable_reference",
    "unclear_veda",
    "verse_missing",
    "duplicate_reference_in_work",
    "cell_cut_at_32767",
    "yajurveda_extra_row",
    "filler_only",
)
KINDS_0004 = (*KINDS_0002, "shifted_details")


def _check(kinds: tuple[str, ...]) -> str:
    return "kind IN (" + ", ".join(f"'{kind}'" for kind in kinds) + ")"


def upgrade() -> None:
    op.drop_constraint(CHECK, TABLE, schema=SCHEMA, type_="check")
    op.create_check_constraint(CHECK, TABLE, _check(KINDS_0004), schema=SCHEMA)


def downgrade() -> None:
    # Refused by the database while any shifted_details row is stored: delete those first.
    op.drop_constraint(CHECK, TABLE, schema=SCHEMA, type_="check")
    op.create_check_constraint(CHECK, TABLE, _check(KINDS_0002), schema=SCHEMA)
