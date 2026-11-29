"""Create the lib tables: the library as delivered, cleaned.

Revision: 0002
Follows: 0001

ingest_runs, works, mantras, records, sections, passages, data_issues. Agreed with session B
and sent to sessions C and D in issue #9. Written by hand from src/vedic/db/lib_tables.py, and
a test compares the database it builds with those definitions. Constraint names follow the
naming convention of that module.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | None = None
depends_on: str | None = None

S = "lib"
VEDAS = "'rig', 'sama', 'yajur', 'atharva'"


def _run() -> sa.Column[int]:
    return sa.Column("ingest_run_id", sa.BigInteger(), nullable=False)


def _run_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["ingest_run_id"], [f"{S}.ingest_runs.run_id"], name=f"fk_{table}_ingest_run_id"
    )


def upgrade() -> None:
    op.create_table(
        "ingest_runs",
        sa.Column("run_id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.Text(), server_default="running", nullable=False),
        sa.Column("code_commit", sa.Text()),
        sa.Column("file_hashes", pg.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("counts", pg.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.PrimaryKeyConstraint("run_id", name="pk_ingest_runs"),
        sa.CheckConstraint("status IN ('running', 'done', 'failed')", name="ck_ingest_runs_status"),
        schema=S,
        comment="One load of an export",
    )

    op.create_table(
        "works",
        sa.Column("work_id", sa.Text(), nullable=False),
        sa.Column("veda", sa.Text(), nullable=False),
        sa.Column("lang", sa.Text(), nullable=False),
        sa.Column("files", pg.ARRAY(sa.Text()), nullable=False),
        sa.Column("file_sha256", sa.Text(), nullable=False),
        sa.Column("data_rows", sa.Integer(), nullable=False),
        sa.Column("display_title", sa.Text(), nullable=False),
        sa.Column("display_author", sa.Text()),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("exclude_reason", sa.Text()),
        sa.Column("searched", sa.Boolean(), nullable=False),
        sa.Column("twin_work_id", sa.Text()),
        sa.Column("series_id", sa.Text()),
        sa.Column("series_order", sa.Integer()),
        _run(),
        sa.PrimaryKeyConstraint("work_id", name="pk_works"),
        sa.ForeignKeyConstraint(
            ["twin_work_id"], [f"{S}.works.work_id"], name="fk_works_twin_work_id"
        ),
        _run_fk("works"),
        sa.CheckConstraint(f"veda IN ({VEDAS}, 'multi')", name="ck_works_veda"),
        sa.CheckConstraint("status IN ('pending', 'approved', 'excluded')", name="ck_works_status"),
        sa.CheckConstraint("twin_work_id <> work_id", name="ck_works_twin_is_another_work"),
        schema=S,
        comment="One Excel file: one work by one author in one language",
    )

    op.create_table(
        "mantras",
        sa.Column("mantra_id", sa.Text(), nullable=False),
        sa.Column("veda", sa.Text(), nullable=False),
        sa.Column("ref_parts", pg.ARRAY(sa.Integer()), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("excel_row", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("text_accented", sa.Text(), nullable=False),
        sa.Column("pada", sa.Text(), nullable=False),
        sa.Column("pada_accented", sa.Text(), nullable=False),
        sa.Column("deity", sa.Text()),
        sa.Column("seer", sa.Text()),
        sa.Column("metre", sa.Text()),
        sa.Column("swara", sa.Text()),
        sa.Column("text_key", sa.Text(), nullable=False),
        sa.Column("group_id", sa.Text(), nullable=False),
        sa.Column("in_mini", sa.Boolean(), server_default=sa.false(), nullable=False),
        _run(),
        sa.PrimaryKeyConstraint("mantra_id", name="pk_mantras"),
        sa.ForeignKeyConstraint(
            ["group_id"],
            [f"{S}.mantras.mantra_id"],
            name="fk_mantras_group_id",
            deferrable=True,
            initially="DEFERRED",
        ),
        _run_fk("mantras"),
        sa.CheckConstraint(f"veda IN ({VEDAS})", name="ck_mantras_veda"),
        sa.UniqueConstraint("veda", "seq", name="uq_mantras_veda_seq"),
        schema=S,
        comment="One mantra, from the four mantra tables",
    )
    op.create_index("ix_mantras_text_key", "mantras", ["text_key"], schema=S)
    op.create_index("ix_mantras_group_id", "mantras", ["group_id"], schema=S)

    op.create_table(
        "records",
        sa.Column("record_id", sa.Text(), nullable=False),
        sa.Column("work_id", sa.Text(), nullable=False),
        sa.Column("mantra_id", sa.Text()),
        sa.Column("occurrence", sa.Integer(), server_default="1", nullable=False),
        sa.Column("excel_row", sa.Integer(), nullable=False),
        sa.Column("ref_cell", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("text_hash", sa.Text(), nullable=False),
        sa.Column("details", pg.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column(
            "flags", pg.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False
        ),
        _run(),
        sa.PrimaryKeyConstraint("record_id", name="pk_records"),
        sa.ForeignKeyConstraint(["work_id"], [f"{S}.works.work_id"], name="fk_records_work_id"),
        sa.ForeignKeyConstraint(
            ["mantra_id"], [f"{S}.mantras.mantra_id"], name="fk_records_mantra_id"
        ),
        _run_fk("records"),
        sa.CheckConstraint("occurrence >= 1", name="ck_records_occurrence"),
        sa.CheckConstraint(
            "flags <@ ARRAY['no_single_mantra', 'repeated_reference', 'filler_only']::text[]",
            name="ck_records_flags",
        ),
        sa.CheckConstraint(
            "(mantra_id IS NULL) = ('no_single_mantra' = ANY(flags))",
            name="ck_records_mantra_or_flag",
        ),
        sa.UniqueConstraint("work_id", "excel_row", name="uq_records_work_id_excel_row"),
        sa.UniqueConstraint(
            "work_id", "mantra_id", "occurrence", name="uq_records_work_id_mantra_id_occurrence"
        ),
        schema=S,
        comment="One mantra in one work: what we cite",
    )
    op.create_index("ix_records_mantra_id", "records", ["mantra_id"], schema=S)

    op.create_table(
        "sections",
        sa.Column("record_id", sa.Text(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("column_name", sa.Text(), nullable=False),
        sa.Column("lang", sa.Text(), nullable=False),
        sa.Column("start_pos", sa.Integer(), nullable=False),
        sa.Column("end_pos", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text()),
        sa.PrimaryKeyConstraint("record_id", "ordinal", name="pk_sections"),
        sa.ForeignKeyConstraint(
            ["record_id"],
            [f"{S}.records.record_id"],
            name="fk_sections_record_id",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("0 <= start_pos AND start_pos < end_pos", name="ck_sections_span"),
        schema=S,
        comment="One commentary column of a record, and where it sits in the record text",
    )

    op.create_table(
        "passages",
        sa.Column("passage_id", sa.Text(), nullable=False),
        sa.Column("record_id", sa.Text(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("work_id", sa.Text(), nullable=False),
        sa.Column("mantra_id", sa.Text(), nullable=False),
        sa.Column("veda", sa.Text(), nullable=False),
        sa.Column("lang", sa.Text(), nullable=False),
        sa.Column("start_pos", sa.Integer(), nullable=False),
        sa.Column("end_pos", sa.Integer(), nullable=False),
        sa.Column("sections", pg.ARRAY(sa.Text()), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("searched", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("passage_id", name="pk_passages"),
        sa.ForeignKeyConstraint(
            ["record_id"],
            [f"{S}.records.record_id"],
            name="fk_passages_record_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["work_id"], [f"{S}.works.work_id"], name="fk_passages_work_id"),
        sa.ForeignKeyConstraint(
            ["mantra_id"], [f"{S}.mantras.mantra_id"], name="fk_passages_mantra_id"
        ),
        sa.CheckConstraint("passage_id ~ '^[0-9a-f]{20}$'", name="ck_passages_passage_id"),
        sa.CheckConstraint(f"veda IN ({VEDAS})", name="ck_passages_veda"),
        sa.CheckConstraint("0 <= start_pos AND start_pos < end_pos", name="ck_passages_span"),
        sa.CheckConstraint("char_length(text) = end_pos - start_pos", name="ck_passages_length"),
        sa.UniqueConstraint("record_id", "ordinal", name="uq_passages_record_id_ordinal"),
        schema=S,
        comment="One search-sized piece of a record: what we search",
    )
    op.create_index("ix_passages_mantra_id", "passages", ["mantra_id"], schema=S)
    op.create_index("ix_passages_work_id", "passages", ["work_id"], schema=S)
    op.create_index("ix_passages_searched_lang", "passages", ["searched", "lang"], schema=S)

    op.create_table(
        "data_issues",
        sa.Column("issue_id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("work_id", sa.Text()),
        sa.Column("mantra_table", sa.Text()),
        sa.Column("excel_row", sa.Integer(), nullable=False),
        sa.Column("ref_cell", sa.Text(), server_default="", nullable=False),
        sa.Column("column_name", sa.Text()),
        sa.Column("record_id", sa.Text()),
        sa.Column("detail", sa.Text(), server_default="", nullable=False),
        sa.Column("status", sa.Text(), server_default="open", nullable=False),
        sa.Column("found_in_run", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("issue_id", name="pk_data_issues"),
        sa.ForeignKeyConstraint(["work_id"], [f"{S}.works.work_id"], name="fk_data_issues_work_id"),
        sa.ForeignKeyConstraint(
            ["record_id"],
            [f"{S}.records.record_id"],
            name="fk_data_issues_record_id",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["found_in_run"], [f"{S}.ingest_runs.run_id"], name="fk_data_issues_found_in_run"
        ),
        sa.CheckConstraint(
            "kind IN ('unreadable_reference', 'unclear_veda', 'verse_missing', "
            "'duplicate_reference_in_work', 'cell_cut_at_32767', 'yajurveda_extra_row', "
            "'filler_only')",
            name="ck_data_issues_kind",
        ),
        sa.CheckConstraint("status IN ('open', 'fixed', 'wont_fix')", name="ck_data_issues_status"),
        sa.CheckConstraint(
            "(work_id IS NULL) <> (mantra_table IS NULL)", name="ck_data_issues_one_source"
        ),
        sa.CheckConstraint(
            f"mantra_table IS NULL OR mantra_table IN ({VEDAS})",
            name="ck_data_issues_mantra_table",
        ),
        sa.UniqueConstraint(
            "kind",
            "work_id",
            "mantra_table",
            "excel_row",
            "column_name",
            name="uq_data_issues_kind_work_id_mantra_table_excel_row_column_name",
            postgresql_nulls_not_distinct=True,
        ),
        schema=S,
        comment="One problem found in the export, so a fix can be applied row by row",
    )


def downgrade() -> None:
    for table in ("data_issues", "passages", "sections", "records", "mantras", "works"):
        op.drop_table(table, schema=S)
    op.drop_table("ingest_runs", schema=S)
