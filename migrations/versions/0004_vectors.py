"""Vectors for search, in pgvector.

Revision: 0004
Follows: 0003

One row per embedded item and model. ``kind`` is ``record`` for commentary records,
``approved_question`` for approved answers, and later ``bank_question`` for the society's
question bank. Rows are keyed by item and model and carry the hash of the text they were
made from, so a library rebuild keeps every vector whose text did not change, and vectors
of two models can sit side by side while one is evaluated against the other.

The dimension is fixed by the column type. A model with another dimension needs a new
migration with its own column or table.
"""

from __future__ import annotations

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(
        """
        CREATE TABLE kb.vectors (
            kind        text NOT NULL,
            item_id     text NOT NULL,
            mantra_id   text,
            model       text NOT NULL,
            text_hash   text NOT NULL,
            vec         halfvec(1536) NOT NULL,
            created_at  timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (kind, item_id, model)
        )
        """
    )
    op.execute(
        "CREATE INDEX vectors_hnsw ON kb.vectors USING hnsw (vec halfvec_cosine_ops)"
        " WITH (m = 16, ef_construction = 64)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS kb.vectors")
