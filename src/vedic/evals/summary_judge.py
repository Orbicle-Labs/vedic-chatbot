"""D-78's measure (f): Opus judges each summary on top against the statements it rests on.

A run made with `vedic eval run --summary` keeps, for each answer, its shown statements and
the summary the visitor saw. The judge reads the message session C's summary step sent
(`vedic.answer.summary.user_message`: the question, then each numbered statement with the
works it cites), and after it the summary, each sentence with its `rests_on`. Its prompt is
`prompts/judge_summary/v1.md`, session C's folder, which session D drafted.

Each summary sentence gets three marks against only the statements it rests on: faithful,
owners_kept and views_apart. The whole summary gets coverage (all, most or misses_main) and
language_right. Code labels a summary:

    right       every sentence true on all three marks, coverage not misses_main, language right
    wrong       any of these fails
    unjudged    no verdict, or one whose sentence numbers are not exactly 1 to N (C's point:
                a schema's `required` does not make the judge mark every sentence); never right

It runs on the role `judge` (Opus, batch only, half price). The batch's job ID is kept in the
run folder, so running it again resumes that batch and never pays twice (rule 10). The marks
file holds marks and short reasons, no statement and no summary text, and stays in the run
folder in ../vedic-local.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Literal
from xml.sax.saxutils import escape

import sqlalchemy as sa
from pydantic import BaseModel, ConfigDict

from vedic.answer import summary as summary_step
from vedic.answer.script import detect_script
from vedic.answer.summary import SummarySentence
from vedic.contracts.models import Sentence
from vedic.core.database import get_engine
from vedic.core.ids import content_hash
from vedic.llm import PromptRef, cost
from vedic.llm.batch import BatchItem, fetch_batch, parse_results, poll_batch, submit_batch
from vedic.llm.config import model_book
from vedic.llm.prompts import load_prompt

ROLE = "judge"
PROMPT = PromptRef(name="judge_summary", version=1)
JOB_FILE = "summary_judge_job.json"
MARKS_FILE = "summary_marks.jsonl"
# The summary step's last line, by code, telling the writer its language and letters (v5).
WRITE_IN = "<write_in "
LABELS = ("right", "wrong", "unjudged")


class SentenceMarks(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    n: int
    faithful: bool
    owners_kept: bool
    views_apart: bool


class SummaryMarks(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    sentences: list[SentenceMarks]
    coverage: Literal["all", "most", "misses_main"]
    language_right: bool
    reason: str


class SummaryCase(BaseModel):
    """One answer of a --summary run whose summary was shown, as the judge needs it."""

    model_config = ConfigDict(frozen=True)

    qid: str
    question: str
    language: str
    deep: bool
    statements: tuple[Sentence, ...]
    summary: tuple[SummarySentence, ...]


class SummaryMarked(BaseModel):
    """One line of summary_marks.jsonl: the label, and the judge's marks when it gave any."""

    model_config = ConfigDict(frozen=True)

    qid: str
    label: str
    marks: SummaryMarks | None = None


def label(marks: SummaryMarks | None, sentences: int) -> str:
    """right, wrong or unjudged, by code from the marks."""
    if marks is None or sorted(m.n for m in marks.sentences) != list(range(1, sentences + 1)):
        return "unjudged"
    each = all(m.faithful and m.owners_kept and m.views_apart for m in marks.sentences)
    whole = marks.coverage != "misses_main" and marks.language_right
    return "right" if each and whole else "wrong"


def script_of(case: SummaryCase) -> str:
    """The answer's script as the summary step was given it: that of its statements."""
    return detect_script(" ".join(s.text for s in case.statements))


def user_message(case: SummaryCase, titles: Mapping[str, str]) -> str:
    """The summary step's own message, then the summary: each sentence with its number and
    the statements it rests on. All text is escaped, so no sentence can open or close a tag.
    The step's `write_in` line (C's v5) is left out: it tells the writer its language, while the
    judge reads the language from the answer tag and gives its reason in English."""
    asked = summary_step.user_message(
        case.question,
        case.statements,
        titles,
        language=case.language,
        script=script_of(case),
        deep=case.deep,
    )
    lines = [line for line in asked.split("\n") if not line.startswith(WRITE_IN)]
    lines.append("<summary>")
    for number, sentence in enumerate(case.summary, start=1):
        rests = ",".join(str(n) for n in sentence.rests_on)
        lines.append(
            f'<sentence n="{number}" rests_on="{rests}">{escape(sentence.text)}</sentence>'
        )
    lines.append("</summary>")
    return "\n".join(lines)


def _model_id() -> str:
    book = model_book()
    return book.claude_model(book.role(ROLE)).id


def items(
    cases: Sequence[SummaryCase], titles: Mapping[str, str]
) -> tuple[list[BatchItem], dict[str, list[str]]]:
    """The batch items, keyed by a hash of the message, the prompt version and the model
    (rule 10), and for each key the questions it marks."""
    model_id = _model_id()
    messages: dict[str, str] = {}
    qids: dict[str, list[str]] = {}
    for case in cases:
        user = user_message(case, titles)
        key = content_hash(user, PROMPT.label, model_id)
        messages[key] = user
        qids.setdefault(key, []).append(case.qid)
    return [BatchItem(key=k, user=u) for k, u in messages.items()], qids


def estimate(batch: Sequence[BatchItem]) -> tuple[int, float]:
    """Worst-case tokens and dollars at the batch price, as the answer judge counts them: one
    token per character of the prompt and message, and every reply at its max_tokens."""
    book = model_book()
    role = book.role(ROLE)
    model = book.claude_model(role)
    max_tokens = role.max_tokens or 0
    prompt_chars = len(load_prompt(PROMPT).text)
    tokens = 0
    usd = 0.0
    for item in batch:
        chars = prompt_chars + len(item.user)
        tokens += chars + max_tokens
        worst = cost.claude_worst_case(model, prompt_chars=chars, max_tokens=max_tokens)
        usd += worst * (1 - book.batch_discount)
    return tokens, usd


class SummaryJob(BaseModel):
    model_config = ConfigDict(frozen=True)

    job_id: str
    qids: dict[str, list[str]]


class NotDone(Exception):
    """The batch has not ended within the wait. Running the judge again resumes it."""

    def __init__(self, job_id: str) -> None:
        super().__init__(f"batch {job_id} has not ended yet")
        self.job_id = job_id


async def judge_summaries(
    cases: Sequence[SummaryCase],
    titles: Mapping[str, str],
    folder: Path,
    *,
    wait_s: float = 1800.0,
    poll_s: float = 30.0,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> dict[str, SummaryMarks]:
    """Marks by question ID. Submits one batch, or resumes the one this folder already holds,
    and waits up to `wait_s` for it."""
    path = folder / JOB_FILE
    if path.exists():
        job = SummaryJob.model_validate_json(path.read_text(encoding="utf-8"))
    else:
        batch, qids = items(cases, titles)
        if not batch:
            return {}
        submitted = await submit_batch(ROLE, PROMPT, batch, schema=SummaryMarks)
        job = SummaryJob(job_id=submitted.job_id, qids=qids)
        path.write_text(job.model_dump_json(indent=2) + "\n", encoding="utf-8")
    waited = 0.0
    state = await poll_batch(job.job_id)
    while state.status == "submitted":
        if waited >= wait_s:
            raise NotDone(job.job_id)
        await sleep(poll_s)
        waited += poll_s
        state = await poll_batch(job.job_id)
    parsed = parse_results(await fetch_batch(job.job_id), SummaryMarks)
    return {qid: marks for key, marks in parsed.items() for qid in job.qids.get(key, ())}


def label_all(
    cases: Sequence[SummaryCase], marks: Mapping[str, SummaryMarks]
) -> list[SummaryMarked]:
    return [
        SummaryMarked(
            qid=case.qid,
            label=label(marks.get(case.qid), len(case.summary)),
            marks=marks.get(case.qid),
        )
        for case in cases
    ]


def write_marks(marked: Sequence[SummaryMarked], folder: Path) -> None:
    lines = [m.model_dump_json() for m in marked]
    (folder / MARKS_FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")


def shares(marked: Sequence[SummaryMarked]) -> dict[str, object]:
    """The labels, the share right of those judged, and how often each mark failed."""
    labels = Counter(m.label for m in marked)
    judged = labels["right"] + labels["wrong"]
    failed: Counter[str] = Counter()
    coverage: Counter[str] = Counter()
    for m in marked:
        if m.marks is None or m.label == "unjudged":
            continue
        coverage[m.marks.coverage] += 1
        failed["language"] += not m.marks.language_right
        for s in m.marks.sentences:
            failed["faithful"] += not s.faithful
            failed["owners_kept"] += not s.owners_kept
            failed["views_apart"] += not s.views_apart
    return {
        **{name: labels[name] for name in LABELS},
        "right_share": round(labels["right"] / judged, 3) if judged else None,
        "coverage": dict(sorted(coverage.items())),
        "sentences_failed": {k: v for k, v in sorted(failed.items()) if v},
    }


def library_titles(ids: Sequence[str], *, engine: sa.Engine | None = None) -> dict[str, str]:
    """Each cited passage's work title, as session C's summary step gives it
    (`references.document_titles`): the work, never the mantra number. Read only."""
    from vedic.answer.references import work_label
    from vedic.answer.services import db_works  # session C's reader of session A's works
    from vedic.db.lib_tables import passages  # session A's table

    unique = sorted(set(ids))
    work_of: dict[str, str] = {}
    chosen = engine or get_engine()
    with chosen.connect() as conn:
        for start in range(0, len(unique), 5000):
            chunk = unique[start : start + 5000]
            query = sa.select(passages.c.passage_id, passages.c.work_id).where(
                passages.c.passage_id.in_(chunk)
            )
            for passage_id, work_id in conn.execute(query):
                work_of[passage_id] = work_id
    works = db_works(sorted(set(work_of.values())), chosen)
    return {pid: work_label(work_id, works) for pid, work_id in work_of.items()}
