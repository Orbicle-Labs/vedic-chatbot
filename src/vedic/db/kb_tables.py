"""The `kb` schema: what we build on the library (ARCHITECTURE 4.3). Session A is its only writer.

B and C read it through the query functions in vedic.db and write no SQL of their own. The
tables have their own MetaData, with the `lib` tables' naming convention, so the test that
compares `lib` with its migration sees only `lib`. A foreign key into `lib` is named as a
string. Migration 0005 is written by hand from the definitions here.

    pada_words      every word of every mantra, from the pada text (task A2.1)
    word_meanings   word and meaning pairs parsed from the word-meaning columns (task A2.2)
    qa_sets         question-and-answer sets, search-only, never shown (task A1.7, rule 7)
"""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY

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

word_meanings = Table(
    "word_meanings",
    metadata,
    Column(
        "record_id",
        Text,
        ForeignKey("lib.records.record_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("position", Integer, primary_key=True),  # 1, 2 ... within the record
    Column("mantra_id", Text, ForeignKey("lib.mantras.mantra_id"), nullable=False),
    Column("work_id", Text, ForeignKey("lib.works.work_id"), nullable=False),
    # The parser profile that read it. In the key since 0006: a work may have two word-meaning
    # columns, each with its own profile, over the same records (X on #103).
    Column("profile", Text, primary_key=True),
    Column("word", Text, nullable=False),  # as written in the cell, NFC
    Column("search_key", Text, nullable=False),  # matching only
    # Places in the record text, so the meaning shown is always the record's own text (rule 6)
    Column("word_start", Integer, nullable=False),
    Column("word_end", Integer, nullable=False),
    Column("meaning_start", Integer, nullable=False),
    Column("meaning_end", Integer, nullable=False),
    Column("is_pada_word", Boolean, nullable=False),  # every word of it is a pada form
    CheckConstraint("word_start < word_end AND meaning_start < meaning_end", name="places"),
    Index("ix_word_meanings_search_key", "search_key"),
    Index("ix_word_meanings_mantra_id", "mantra_id"),
    comment="Word and meaning pairs from the word-meaning columns. Shown to users",
)

qa_sets = Table(
    "qa_sets",
    metadata,
    Column("set_id", Text, primary_key=True),  # a hash of the item key and the point
    Column("item_key", Text, nullable=False),  # passage, prompt and model (rule 10)
    Column(
        "passage_id",
        Text,
        ForeignKey("lib.passages.passage_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("mantra_id", Text, ForeignKey("lib.mantras.mantra_id"), nullable=False),
    Column("point", Integer, nullable=False),  # 1, 2 ... the point of the passage it asks about
    Column("answer", Text, nullable=False),  # the point as the model quoted it
    Column("question_hi", Text, nullable=False),
    Column("question_en", Text, nullable=False),
    Column("quote_ok", Boolean, nullable=False),  # the answer is in the passage word for word
    Column("quote_start", Integer),  # its place in the passage when it is
    Column("quote_end", Integer),
    Column("terms_ok", Boolean, nullable=False),  # every name and term is in the passage
    Column("terms_missing", ARRAY(Text), nullable=False, server_default=text("'{}'::text[]")),
    Column("search_ok", Boolean),  # each question finds its passage; empty until vectors exist
    Column("prompt", Text, nullable=False),  # sets/v1
    Column("model", Text, nullable=False),
    Column("job_id", Text, nullable=False),
    Column("loaded_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "(quote_start IS NULL) = (quote_end IS NULL) AND (NOT quote_ok OR quote_start IS NOT NULL)",
        name="quote",
    ),
    Index("ix_qa_sets_passage_id", "passage_id"),
    Index("ix_qa_sets_mantra_id", "mantra_id"),
    comment="Question-and-answer sets. Search-only: never shown, never cited (rule 7)",
)

# The kb tables in creation order. Use this, not `metadata.sorted_tables`: sorting resolves
# the foreign keys into lib, and those tables are in lib's MetaData.
TABLES = (pada_words, word_meanings, qa_sets)
