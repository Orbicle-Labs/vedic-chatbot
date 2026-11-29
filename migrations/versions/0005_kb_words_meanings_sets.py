"""Create the kb tables pada_words, word_meanings and qa_sets.

Revision: 0005
Follows: 0004

pada_words      every word of every mantra, from the pada text (task A2.1)
word_meanings   word and meaning pairs parsed from the word-meaning columns (task A2.2)
qa_sets         question-and-answer sets, search-only, never shown (task A1.7, rule 7)

Written by hand from src/vedic/db/kb_tables.py. Constraint names follow the naming convention
of the lib tables. Each table points into lib and is emptied with it: a mantra, record or
passage that goes takes its rows here along (ON DELETE CASCADE). Migration turn #98.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | None = None
depends_on: str | None = None

S = "kb"


def upgrade() -> None:
    op.create_table(
        "pada_words",
        sa.Column("mantra_id", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("form", sa.Text(), nullable=False),
        sa.Column("search_key", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("mantra_id", "position", name="pk_pada_words"),
        sa.ForeignKeyConstraint(
            ["mantra_id"],
            ["lib.mantras.mantra_id"],
            name="fk_pada_words_mantra_id",
            ondelete="CASCADE",
        ),
        schema=S,
        comment="Every word of every mantra, from the pada text. Shown to users",
    )
    op.create_index("ix_pada_words_search_key", "pada_words", ["search_key"], schema=S)

    op.create_table(
        "word_meanings",
        sa.Column("record_id", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("mantra_id", sa.Text(), nullable=False),
        sa.Column("work_id", sa.Text(), nullable=False),
        sa.Column("profile", sa.Text(), nullable=False),
        sa.Column("word", sa.Text(), nullable=False),
        sa.Column("search_key", sa.Text(), nullable=False),
        sa.Column("word_start", sa.Integer(), nullable=False),
        sa.Column("word_end", sa.Integer(), nullable=False),
        sa.Column("meaning_start", sa.Integer(), nullable=False),
        sa.Column("meaning_end", sa.Integer(), nullable=False),
        sa.Column("is_pada_word", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("record_id", "position", name="pk_word_meanings"),
        sa.ForeignKeyConstraint(
            ["record_id"],
            ["lib.records.record_id"],
            name="fk_word_meanings_record_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["mantra_id"], ["lib.mantras.mantra_id"], name="fk_word_meanings_mantra_id"
        ),
        sa.ForeignKeyConstraint(
            ["work_id"], ["lib.works.work_id"], name="fk_word_meanings_work_id"
        ),
        sa.CheckConstraint(
            "word_start < word_end AND meaning_start < meaning_end",
            name="ck_word_meanings_places",
        ),
        schema=S,
        comment="Word and meaning pairs from the word-meaning columns. Shown to users",
    )
    op.create_index("ix_word_meanings_search_key", "word_meanings", ["search_key"], schema=S)
    op.create_index("ix_word_meanings_mantra_id", "word_meanings", ["mantra_id"], schema=S)

    op.create_table(
        "qa_sets",
        sa.Column("set_id", sa.Text(), nullable=False),
        sa.Column("item_key", sa.Text(), nullable=False),
        sa.Column("passage_id", sa.Text(), nullable=False),
        sa.Column("mantra_id", sa.Text(), nullable=False),
        sa.Column("point", sa.Integer(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("question_hi", sa.Text(), nullable=False),
        sa.Column("question_en", sa.Text(), nullable=False),
        sa.Column("quote_ok", sa.Boolean(), nullable=False),
        sa.Column("quote_start", sa.Integer(), nullable=True),
        sa.Column("quote_end", sa.Integer(), nullable=True),
        sa.Column("terms_ok", sa.Boolean(), nullable=False),
        sa.Column(
            "terms_missing",
            pg.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("search_ok", sa.Boolean(), nullable=True),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("job_id", sa.Text(), nullable=False),
        sa.Column(
            "loaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("set_id", name="pk_qa_sets"),
        sa.ForeignKeyConstraint(
            ["passage_id"],
            ["lib.passages.passage_id"],
            name="fk_qa_sets_passage_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["mantra_id"], ["lib.mantras.mantra_id"], name="fk_qa_sets_mantra_id"
        ),
        sa.CheckConstraint(
            "(quote_start IS NULL) = (quote_end IS NULL)"
            " AND (NOT quote_ok OR quote_start IS NOT NULL)",
            name="ck_qa_sets_quote",
        ),
        schema=S,
        comment="Question-and-answer sets. Search-only: never shown, never cited (rule 7)",
    )
    op.create_index("ix_qa_sets_passage_id", "qa_sets", ["passage_id"], schema=S)
    op.create_index("ix_qa_sets_mantra_id", "qa_sets", ["mantra_id"], schema=S)


def downgrade() -> None:
    op.drop_table("qa_sets", schema=S)
    op.drop_table("word_meanings", schema=S)
    op.drop_table("pada_words", schema=S)
