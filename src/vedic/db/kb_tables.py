"""The `kb` schema: what we build on the library (ARCHITECTURE 4.3). Session A is its only writer.

B and C read it through the query functions in vedic.db and write no SQL of their own. The
tables have their own MetaData, with the `lib` tables' naming convention, so the test that
compares `lib` with its migration sees only `lib`. A foreign key into `lib` is named as a
string. Each migration that creates a table is written by hand from the definition here.

    pada_words   every word of every mantra, from the pada text (task A2.1, migration 0005)
"""

from __future__ import annotations

from sqlalchemy import Column, ForeignKey, Index, Integer, MetaData, Table, Text

from vedic.db import lib_tables

SCHEMA = "kb"

metadata = MetaData(schema=SCHEMA, naming_convention=lib_tables.metadata.naming_convention)

pada_words = Table(
    "pada_words",
    metadata,
    Column(
        "mantra_id",
        Text,
        ForeignKey("lib.mantras.mantra_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("position", Integer, primary_key=True),  # 1, 2 ... in the order of the pada text
    Column("form", Text, nullable=False),  # the pada form as stored, NFC, the avagraha kept
    Column("search_key", Text, nullable=False),  # matching only: no accents, no avagraha
    Index("ix_pada_words_search_key", "search_key"),
    comment="Every word of every mantra, from the pada text. Shown to users",
)
