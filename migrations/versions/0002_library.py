"""Library tables: works, mantras, records, their fields, data issues and builds.

Revision: 0002
Follows: 0001

A record is one work's commentary on one mantra. Its fields are the columns of that row,
each with a role (subject, purport ...) and a language. Sentences are not stored: they are
split at read time by ``vedic.core.text.sentence_spans``, whose rule version is logged.
"""

from __future__ import annotations

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE lib.works (
            work_id       text PRIMARY KEY,
            title         text NOT NULL,
            lang          text NOT NULL,
            vedas         text[] NOT NULL,
            source_files  text[] NOT NULL,
            content_hash  text NOT NULL,
            searched      boolean NOT NULL,
            records       integer NOT NULL
        )
        """
    )
    op.execute(
        """
        CREATE TABLE lib.mantras (
            mantra_id        text PRIMARY KEY,
            veda             text NOT NULL CHECK (veda IN ('rig', 'sama', 'yajur', 'atharva')),
            ref              text NOT NULL,
            sort_key         integer[] NOT NULL,
            text             text NOT NULL,
            text_accented    text,
            pada             text,
            pada_accented    text,
            devata           text,
            rishi            text,
            chhanda          text,
            swara            text,
            same_text_key    text NOT NULL,
            same_text_group  text NOT NULL,
            source_row       integer NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX mantras_order ON lib.mantras (sort_key)")
    op.execute("CREATE INDEX mantras_same_text ON lib.mantras (same_text_group)")
    op.execute(
        """
        CREATE TABLE lib.records (
            record_id    text PRIMARY KEY,
            work_id      text NOT NULL REFERENCES lib.works,
            mantra_id    text NOT NULL REFERENCES lib.mantras,
            occurrence   smallint NOT NULL,
            lang         text NOT NULL,
            searched     boolean NOT NULL,
            char_count   integer NOT NULL,
            text_hash    text NOT NULL,
            source_file  text NOT NULL,
            source_row   integer NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX records_mantra ON lib.records (mantra_id)")
    op.execute("CREATE INDEX records_work ON lib.records (work_id)")
    op.execute(
        """
        CREATE TABLE lib.fields (
            record_id    text NOT NULL REFERENCES lib.records ON DELETE CASCADE,
            field_no     smallint NOT NULL,
            role         text NOT NULL,
            lang         text NOT NULL,
            column_name  text NOT NULL,
            text         text NOT NULL,
            PRIMARY KEY (record_id, field_no)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE lib.data_issues (
            issue_id     bigserial PRIMARY KEY,
            kind         text NOT NULL,
            work_id      text,
            source_file  text NOT NULL,
            source_row   integer,
            ref          text,
            detail       text
        )
        """
    )
    op.execute("CREATE INDEX data_issues_kind ON lib.data_issues (kind)")
    op.execute(
        """
        CREATE TABLE lib.builds (
            build_id     bigserial PRIMARY KEY,
            fingerprint  text NOT NULL,
            started_at   timestamptz NOT NULL DEFAULT now(),
            finished_at  timestamptz,
            counts       jsonb NOT NULL DEFAULT '{}'::jsonb
        )
        """
    )


def downgrade() -> None:
    for table in ("builds", "data_issues", "fields", "records", "mantras", "works"):
        op.execute(f"DROP TABLE IF EXISTS lib.{table}")
