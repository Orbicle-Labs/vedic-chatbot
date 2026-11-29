"""Operations tables: model calls, the question log, feedback and approved answers.

Revision: 0003
Follows: 0002

ops.llm_calls  one row per model call: tokens, cost, time. Never text. The daily cap sums it.
ops.ask_log    one row per question (DB5): the answer as shown, the models used, timings.
ops.feedback   a visitor's rating of an answer.
qa.approved_answers  answers approved by the committee (DB6), served as they are.
"""

from __future__ import annotations

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE ops.llm_calls (
            call_id             bigserial PRIMARY KEY,
            created_at          timestamptz NOT NULL DEFAULT now(),
            request_id          text,
            role                text NOT NULL,
            provider            text NOT NULL,
            model               text NOT NULL,
            model_id            text NOT NULL,
            prompt              text,
            status              text NOT NULL,
            error               text,
            items               integer NOT NULL DEFAULT 1,
            input_tokens        integer NOT NULL DEFAULT 0,
            output_tokens       integer NOT NULL DEFAULT 0,
            cache_read_tokens   integer NOT NULL DEFAULT 0,
            cache_write_tokens  integer NOT NULL DEFAULT 0,
            tokens_estimated    boolean NOT NULL DEFAULT false,
            cost_usd            numeric(12, 6) NOT NULL DEFAULT 0,
            latency_ms          integer NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX llm_calls_created ON ops.llm_calls (created_at)")
    op.execute("CREATE INDEX llm_calls_request ON ops.llm_calls (request_id)")
    op.execute(
        """
        CREATE TABLE ops.ask_log (
            request_id        text PRIMARY KEY,
            created_at        timestamptz NOT NULL DEFAULT now(),
            session_id        text,
            ip_hash           text,
            question          text,
            language          text,
            decision          text,
            pipeline_version  integer,
            sentence_rule     integer,
            models            jsonb,
            mantra_ids        text[],
            answer            jsonb,
            timings           jsonb,
            cost_usd          numeric(12, 6),
            error             text
        )
        """
    )
    op.execute("CREATE INDEX ask_log_created ON ops.ask_log (created_at)")
    op.execute("CREATE INDEX ask_log_ip ON ops.ask_log (ip_hash, created_at)")
    op.execute(
        """
        CREATE TABLE ops.feedback (
            feedback_id  bigserial PRIMARY KEY,
            request_id   text NOT NULL REFERENCES ops.ask_log,
            created_at   timestamptz NOT NULL DEFAULT now(),
            rating       smallint,
            reason       text,
            comment      text
        )
        """
    )
    op.execute(
        """
        CREATE TABLE qa.approved_answers (
            answer_id          bigserial PRIMARY KEY,
            question           text NOT NULL,
            language           text NOT NULL,
            answer             jsonb NOT NULL,
            mantra_ids         text[] NOT NULL DEFAULT '{}',
            source_request_id  text,
            approved_by        text NOT NULL,
            approved_at        timestamptz NOT NULL DEFAULT now(),
            active             boolean NOT NULL DEFAULT true
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS qa.approved_answers")
    op.execute("DROP TABLE IF EXISTS ops.feedback")
    op.execute("DROP TABLE IF EXISTS ops.ask_log")
    op.execute("DROP TABLE IF EXISTS ops.llm_calls")
