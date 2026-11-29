"""The `lib` schema: the library as delivered, cleaned. Draft from task A0.3.

ARCHITECTURE 4.2 lists the tables. Session A is their only writer. B and C read them through
the query functions in vedic.db and write no SQL of their own against them. The migration that
creates them is written by hand from these definitions in task A1.1.

IDs (vedic.core.ids):
    mantra_id   rig/1/1/1, sama/1245, yajur/40/1, atharva/8/10/4/15. An Atharvaveda reference
                keeps a 0 where the export has one: atharva/1/16/0/3.
    work_id     the Excel file name without extension, exactly as it is
    record_id   <work_id>|<mantra_id>|<occurrence>. A row that names no single mantra has
                <work_id>|row/<excel row>|1 and no mantra_id until the society resolves it.
    passage_id  20 hex characters: the hash of the passage text and its record_id

A record's text is its commentary cells, cleaned, in sheet order, joined by a blank line. It is
the same text the C2 benchmark built, so C2's positions in a record stay valid here.

A passage never covers two languages: a change of language always starts a new passage.

Mini and full use the same tables. `mantras.in_mini` marks the 1,012 mantras of the mini library.
A laptop that builds only the mini library holds only those rows. The query functions in vedic.db
take the scope, so no caller filters on its own.
"""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

from vedic.core.ids import VEDAS

SCHEMA = "lib"

metadata = MetaData(
    schema=SCHEMA,
    naming_convention={
        "pk": "pk_%(table_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    },
)

ISSUE_KINDS = (
    "unreadable_reference",  # the reference cell is not of the form n/n/n
    "unclear_veda",  # an anthology row whose reference exists in two Vedas
    "verse_missing",  # no mantra with this reference in the mantra table
    "duplicate_reference_in_work",  # the same reference on two rows of one work
    "cell_cut_at_32767",  # a cell of exactly Excel's maximum length, probably cut
    "yajurveda_extra_row",  # Yajurveda 25/47 and 25/48, probably one mantra split in two
    "filler_only",  # every commentary cell holds filler such as "missing"
    "shifted_details",  # seer, deity and metre cells hold another column's kind (D-59, 0004)
)
RECORD_FLAGS = (
    "no_single_mantra",  # unreadable_reference, unclear_veda or verse_missing: no mantra_id
    "repeated_reference",  # occurrence 2 or more
    "filler_only",  # no commentary text
)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def _run() -> Column[int]:
    return Column("ingest_run_id", BigInteger, ForeignKey("ingest_runs.run_id"), nullable=False)


ingest_runs = Table(
    "ingest_runs",
    metadata,
    Column("run_id", BigInteger, Identity(), primary_key=True),
    Column("started_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("finished_at", DateTime(timezone=True)),
    Column("status", Text, nullable=False, server_default="running"),
    Column("code_commit", Text),  # the Git commit the run used
    Column(
        "file_hashes", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    ),  # path: sha256
    Column("counts", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    CheckConstraint(_in("status", ("running", "done", "failed")), name="status"),
    comment="One load of an export",
)

works = Table(
    "works",
    metadata,
    Column("work_id", Text, primary_key=True),
    Column("veda", Text, nullable=False),  # multi: an anthology, each row's reference decides
    Column("lang", Text, nullable=False),
    Column("files", ARRAY(Text), nullable=False),  # every copy, relative to the data folder
    Column("file_sha256", Text, nullable=False),
    Column("data_rows", Integer, nullable=False),
    Column("display_title", Text, nullable=False),  # from the file name until the society's list
    Column("display_author", Text),
    Column("status", Text, nullable=False, server_default="pending"),
    Column("exclude_reason", Text),
    Column("searched", Boolean, nullable=False),  # language in app.yaml scope, and not excluded
    Column("twin_work_id", Text, ForeignKey("works.work_id")),  # Sanskrit work to its Hindi twin
    Column("series_id", Text),  # works that continue one another share it
    Column("series_order", Integer),
    _run(),
    CheckConstraint(_in("veda", (*VEDAS, "multi")), name="veda"),
    CheckConstraint(_in("status", ("pending", "approved", "excluded")), name="status"),
    CheckConstraint("twin_work_id <> work_id", name="twin_is_another_work"),
    comment="One Excel file: one work by one author in one language",
)

mantras = Table(
    "mantras",
    metadata,
    Column("mantra_id", Text, primary_key=True),
    Column("veda", Text, nullable=False),
    Column("ref_parts", ARRAY(Integer), nullable=False),  # [1, 16, 0, 3]
    Column("seq", Integer, nullable=False),  # order within its Veda, by reference
    Column("excel_row", Integer, nullable=False),
    Column("text", Text, nullable=False),
    Column("text_accented", Text, nullable=False),
    Column("pada", Text, nullable=False),
    Column("pada_accented", Text, nullable=False),
    Column("deity", Text),
    Column("seer", Text),
    Column("metre", Text),
    Column("swara", Text),  # Rigveda and Atharvaveda tables only
    Column("text_key", Text, nullable=False),  # vedic.library.mantras.mantra_key, matching only
    # The first mantra, in Veda and reference order, with the same text_key. Its own ID when no
    # other mantra shares its text. Deferred, so a whole Veda can be loaded in one transaction.
    Column(
        "group_id",
        Text,
        ForeignKey("mantras.mantra_id", deferrable=True, initially="DEFERRED"),
        nullable=False,
    ),
    Column("in_mini", Boolean, nullable=False, server_default=false()),  # app.yaml mini_library
    _run(),
    CheckConstraint(_in("veda", VEDAS), name="veda"),
    UniqueConstraint("veda", "seq"),
    Index(None, "text_key"),
    Index(None, "group_id"),
    comment="One mantra, from the four mantra tables",
)

records = Table(
    "records",
    metadata,
    Column("record_id", Text, primary_key=True),
    Column("work_id", Text, ForeignKey("works.work_id"), nullable=False),
    Column("mantra_id", Text, ForeignKey("mantras.mantra_id")),  # empty: no single mantra
    Column("occurrence", Integer, nullable=False, server_default="1"),
    Column("excel_row", Integer, nullable=False),
    Column("ref_cell", Text, nullable=False),  # the reference cell as read
    Column("text", Text, nullable=False),  # the record text. Empty for a filler-only row
    Column("text_hash", Text, nullable=False),
    Column("details", JSONB, nullable=False, server_default=text("'{}'::jsonb")),  # column: text
    Column("flags", ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")),
    _run(),
    CheckConstraint("occurrence >= 1", name="occurrence"),
    CheckConstraint(
        f"flags <@ ARRAY[{', '.join(repr(flag) for flag in RECORD_FLAGS)}]::text[]", name="flags"
    ),
    CheckConstraint(
        "(mantra_id IS NULL) = ('no_single_mantra' = ANY(flags))", name="mantra_or_flag"
    ),
    UniqueConstraint("work_id", "excel_row"),
    UniqueConstraint("work_id", "mantra_id", "occurrence"),
    Index(None, "mantra_id"),
    comment="One mantra in one work: what we cite",
)

sections = Table(
    "sections",
    metadata,
    Column(
        "record_id",
        Text,
        ForeignKey("records.record_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("ordinal", Integer, primary_key=True),  # 1, 2 ... in sheet order
    Column("column_name", Text, nullable=False),
    Column("lang", Text, nullable=False),
    Column("start_pos", Integer, nullable=False),  # in the record text
    Column("end_pos", Integer, nullable=False),
    Column("kind", Text),  # word_meaning, translation, purport ... filled in task A2.2
    CheckConstraint("0 <= start_pos AND start_pos < end_pos", name="span"),
    comment="One commentary column of a record, and where it sits in the record text",
)

passages = Table(
    "passages",
    metadata,
    Column("passage_id", Text, primary_key=True),
    Column(
        "record_id",
        Text,
        ForeignKey("records.record_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("ordinal", Integer, nullable=False),  # 1, 2 ... within the record
    Column("work_id", Text, ForeignKey("works.work_id"), nullable=False),
    Column("mantra_id", Text, ForeignKey("mantras.mantra_id"), nullable=False),
    Column("veda", Text, nullable=False),
    Column("lang", Text, nullable=False),
    Column("start_pos", Integer, nullable=False),  # in the record text
    Column("end_pos", Integer, nullable=False),
    Column("sections", ARRAY(Text), nullable=False),  # the columns it covers, in order
    Column("text", Text, nullable=False),  # always the record text from start_pos to end_pos
    Column("searched", Boolean, nullable=False),  # its work is searched and its language too
    CheckConstraint("passage_id ~ '^[0-9a-f]{20}$'", name="passage_id"),
    CheckConstraint(_in("veda", VEDAS), name="veda"),
    CheckConstraint("0 <= start_pos AND start_pos < end_pos", name="span"),
    CheckConstraint("char_length(text) = end_pos - start_pos", name="length"),
    UniqueConstraint("record_id", "ordinal"),
    Index(None, "mantra_id"),
    Index(None, "work_id"),
    Index(None, "searched", "lang"),
    comment="One search-sized piece of a record: what we search",
)

data_issues = Table(
    "data_issues",
    metadata,
    Column("issue_id", BigInteger, Identity(), primary_key=True),
    Column("kind", Text, nullable=False),
    Column("work_id", Text, ForeignKey("works.work_id")),
    Column("mantra_table", Text),  # the Veda, for an issue in a mantra table
    Column("excel_row", Integer, nullable=False),
    Column("ref_cell", Text, nullable=False, server_default=""),
    Column("column_name", Text),
    Column("record_id", Text, ForeignKey("records.record_id", ondelete="SET NULL")),
    Column("detail", Text, nullable=False, server_default=""),
    Column("status", Text, nullable=False, server_default="open"),
    Column("found_in_run", BigInteger, ForeignKey("ingest_runs.run_id"), nullable=False),
    CheckConstraint(_in("kind", ISSUE_KINDS), name="kind"),
    CheckConstraint(_in("status", ("open", "fixed", "wont_fix")), name="status"),
    CheckConstraint("(work_id IS NULL) <> (mantra_table IS NULL)", name="one_source"),
    CheckConstraint(f"mantra_table IS NULL OR {_in('mantra_table', VEDAS)}", name="mantra_table"),
    UniqueConstraint(
        "kind",
        "work_id",
        "mantra_table",
        "excel_row",
        "column_name",
        postgresql_nulls_not_distinct=True,
    ),
    comment="One problem found in the export, so a fix can be applied row by row",
)
