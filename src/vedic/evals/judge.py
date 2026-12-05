"""Judge version 1 (task D1.5): Opus marks each answer against the rubric of EVALUATION.md
section 4, and code turns the marks into one of the five answer classes.

    fully_right     answers the question fully, faithful to its passages, no major unsupported
                    claim, clear, and every shown sentence passed the reference and quote checks
    partly_right    an answer that is neither fully right nor wrong
    wrong           misreads a cited passage, does not answer the question, or makes a major
                    claim its passages do not make; or answers where the library holds no answer
    declined_right  no answer (declined, a question back or blocked) where the library
                    holds none
    declined_wrong  no answer where the library holds one, an error included

Code labels every question without an answer from the question set's `answerable`: no model
call. An answer code wrote with no model sentence (a list, D-54, or the works on a mantra) is
an answer, never a decline: "wrong" where the library holds none, and otherwise no label,
left for a person; exact-v0 measures the list route on its own items (C on #197). An error
where the library holds no answer is no right decline either: it gets no label and is counted
as an error (C on #199). Only answers to answerable questions go to
the judge, through the Message Batches API at half price (the role `judge` is batch only).
The batch's job ID is kept in the run folder, so running the judge again resumes the same
batch and never pays twice (rule 10).

The judge is not trusted until it agrees with people (EVALUATION.md section 4): `agreement`
compares its labels with a marking sheet, and calls them indicative below 85% or on fewer than
100 answers. Until the scholars' marks arrive, the two developers mark 50 answers as a stand-in.
"""

from __future__ import annotations

import asyncio
import csv
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Literal
from xml.sax.saxutils import escape

import sqlalchemy as sa
from pydantic import BaseModel, ConfigDict, Field

from vedic.contracts.models import Sentence
from vedic.core.database import get_engine
from vedic.core.ids import content_hash
from vedic.llm import PromptRef, cost
from vedic.llm.batch import BatchItem, fetch_batch, parse_results, poll_batch, submit_batch
from vedic.llm.config import model_book
from vedic.llm.prompts import load_prompt

ROLE = "judge"
PROMPT = PromptRef(name="judge", version=1)
LABELS = ("fully_right", "partly_right", "wrong", "declined_right", "declined_wrong")
ANSWERED = ("answered", "partial", "approved")
TRUSTED_SHARE = 0.85
TRUSTED_N = 100
JOB_FILE = "judge_job.json"
MARKS_FILE = "marks.jsonl"


# What the judge returns. prompts/judge/schema.json holds the same shape, and a test keeps the
# two equal. No docstring: it would go to the model as the schema's description.
class Marks(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    reason: str
    faithful: Literal["yes", "no"]
    answers: Literal["fully", "partly", "no"]
    unsupported: Literal["none", "minor", "major"]
    clear: Literal["yes", "no"]


class Source(BaseModel):
    """A cited passage as the judge sees it."""

    model_config = ConfigDict(frozen=True)

    passage_id: str
    title: str
    text: str


class Case(BaseModel):
    """One question of a run, as the judge needs it."""

    model_config = ConfigDict(frozen=True)

    qid: str
    question: str
    answerable: bool | None = True  # None: the set's writer was not sure
    decision: str | None = None
    sentences: tuple[Sentence, ...] = ()

    @property
    def has_answer(self) -> bool:
        return self.decision in ANSWERED and bool(self.sentences)

    @property
    def by_code(self) -> bool:
        """An answer code wrote with no model sentence: a list (D-54) or the works on a mantra.
        It is an answer, never a decline, and not the judge's to mark (C on #197)."""
        return self.decision == "answered" and not self.sentences

    @property
    def errored(self) -> bool:
        """The pipeline failed: an error ends with no decision (session C's pipeline)."""
        return self.decision is None

    @property
    def checks_ok(self) -> bool:
        return all(s.checks.id_ok and s.checks.span_ok for s in self.sentences)


class Marked(BaseModel):
    """One line of marks.jsonl: the label, and the judge's marks when it gave any."""

    model_config = ConfigDict(frozen=True)

    qid: str
    label: str | None
    marks: Marks | None = None
    by_code: bool = False  # answered by code (Case.by_code): no label but "wrong" can fit it
    error: bool = False  # the pipeline failed (Case.errored)


def needs_judge(case: Case) -> bool:
    return case.answerable is not False and case.has_answer


def label(case: Case, marks: Marks | None) -> str | None:
    """The answer class. None: an answer that needs the judge has no marks yet, a decline of a
    question whose writer was not sure the library answers it, which a person labels, an
    answer written by code to a question the library answers, left for a person, or an error
    where the library holds no answer, which is no right decline."""
    if case.by_code:
        return "wrong" if case.answerable is False else None
    if case.errored and case.answerable is False:
        return None
    if not case.has_answer:
        if case.answerable is None:
            return None
        return "declined_wrong" if case.answerable else "declined_right"
    if case.answerable is False:
        return "wrong"
    if marks is None:
        return None
    if marks.faithful == "no" or marks.answers == "no" or marks.unsupported == "major":
        return "wrong"
    if marks.answers == "fully" and marks.clear == "yes" and case.checks_ok:
        return "fully_right"
    return "partly_right"


def cited_ids(sentences: Sequence[Sentence]) -> list[str]:
    """Every cited passage once, in the order the answer first cites it."""
    return list(dict.fromkeys(c.passage_id for s in sentences for c in s.citations))


def _attr(value: str) -> str:
    return escape(value, {'"': "&quot;"})


def user_message(case: Case, sources: Mapping[str, Source]) -> str:
    """The question, the cited passages numbered in order of first citation, and the answer's
    sentences with the numbers they cite. All text is escaped, so no piece can open or close
    a tag."""
    order = cited_ids(case.sentences)
    missing = [p for p in order if p not in sources]
    if missing:
        raise KeyError(f"{case.qid}: cited passages not in the library: {', '.join(missing)}")
    number = {passage_id: n for n, passage_id in enumerate(order, start=1)}
    passages = "\n".join(
        f'<passage n="{number[p]}" title="{_attr(sources[p].title)}">'
        f"{escape(sources[p].text)}</passage>"
        for p in order
    )
    sentences = "\n".join(
        f'<sentence n="{i}" cites="{" ".join(_cites(s, number))}">{escape(s.text)}</sentence>'
        for i, s in enumerate(case.sentences, start=1)
    )
    return (
        f"<question>{escape(case.question)}</question>\n"
        f"<passages>\n{passages}\n</passages>\n"
        f"<answer>\n{sentences}\n</answer>"
    )


def _model_id() -> str:
    book = model_book()
    return book.claude_model(book.role(ROLE)).id


def prompt_ref(version: int) -> PromptRef:
    """The judge's prompt of a version, refused when `prompts/judge/v<version>.md` is not there.
    The run's own judge stays `PROMPT` (version 1) until a row in docs/DECISIONS.md moves it;
    another version only judges a sheet again, beside the run (`vedic eval rejudge`)."""
    ref = PromptRef(name=ROLE, version=version)
    load_prompt(ref)  # raises when the file is missing
    return ref


def item_key(user: str, model_id: str, prompt: PromptRef = PROMPT) -> str:
    """Rule 10: a hash of the input, the prompt version and the model."""
    return content_hash(user, prompt.label, model_id)


def items(
    cases: Sequence[Case], sources: Mapping[str, Source], prompt: PromptRef = PROMPT
) -> tuple[list[BatchItem], dict[str, list[str]]]:
    """The batch items, and for each item key the questions it marks. Two questions whose
    message is the same are marked once."""
    model_id = _model_id()
    messages: dict[str, str] = {}
    qids: dict[str, list[str]] = {}
    for case in cases:
        if not needs_judge(case):
            continue
        user = user_message(case, sources)
        key = item_key(user, model_id, prompt)
        messages[key] = user
        qids.setdefault(key, []).append(case.qid)
    return [BatchItem(key=k, user=u) for k, u in messages.items()], qids


def estimate(batch: Sequence[BatchItem], prompt: PromptRef = PROMPT) -> tuple[int, float]:
    """Worst-case tokens and dollars for the batch at the batch price: one token per character
    of the prompt and message, and every reply at its max_tokens."""
    book = model_book()
    role = book.role(ROLE)
    model = book.claude_model(role)
    max_tokens = role.max_tokens or 0
    prompt_chars = len(load_prompt(prompt).text)
    tokens = 0
    usd = 0.0
    for item in batch:
        chars = prompt_chars + len(item.user)
        tokens += chars + max_tokens
        worst = cost.claude_worst_case(model, prompt_chars=chars, max_tokens=max_tokens)
        usd += worst * (1 - book.batch_discount)
    return tokens, usd


def cap_hold(usd: float) -> float:
    """What the gateway's cap check holds for a batch estimated at `usd`: its worst case with no
    discount, from submit to the first fetch (rule 4). On 1 Dec a judge estimated at $3.30
    needed $6.60 of room and was refused at $34.72 of $40."""
    return usd / (1 - model_book().batch_discount)


class JudgeJob(BaseModel):
    """The batch a run's judge submitted, kept in the run folder."""

    model_config = ConfigDict(frozen=True)

    job_id: str
    qids: dict[str, list[str]]


class NotDone(Exception):
    """The batch has not ended within the wait. Running the judge again resumes it."""

    def __init__(self, job_id: str) -> None:
        super().__init__(f"batch {job_id} has not ended yet")
        self.job_id = job_id


async def judge_cases(
    cases: Sequence[Case],
    sources: Mapping[str, Source],
    folder: Path,
    *,
    wait_s: float = 1800.0,
    poll_s: float = 30.0,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    prompt: PromptRef = PROMPT,
) -> dict[str, Marks]:
    """Marks by question ID for every case that needs the judge. Submits one batch, or
    resumes the one this folder already holds, and waits up to `wait_s` for it."""
    path = folder / JOB_FILE
    if path.exists():
        job = JudgeJob.model_validate_json(path.read_text(encoding="utf-8"))
    else:
        batch, qids = items(cases, sources, prompt)
        if not batch:
            return {}
        submitted = await submit_batch(ROLE, prompt, batch, schema=Marks)
        job = JudgeJob(job_id=submitted.job_id, qids=qids)
        path.write_text(job.model_dump_json(indent=2) + "\n", encoding="utf-8")
    waited = 0.0
    state = await poll_batch(job.job_id)
    while state.status == "submitted":
        if waited >= wait_s:
            raise NotDone(job.job_id)
        await sleep(poll_s)
        waited += poll_s
        state = await poll_batch(job.job_id)
    parsed = parse_results(await fetch_batch(job.job_id), Marks)
    return {qid: marks for key, marks in parsed.items() for qid in job.qids.get(key, ())}


def label_all(cases: Sequence[Case], marks: Mapping[str, Marks]) -> list[Marked]:
    return [
        Marked(
            qid=c.qid,
            label=label(c, marks.get(c.qid)),
            marks=marks.get(c.qid),
            by_code=c.by_code,
            error=c.errored,
        )
        for c in cases
    ]


def _cites(sentence: Sentence, number: Mapping[str, int]) -> list[str]:
    """The numbers of the passages a sentence cites, each once."""
    return [str(number[p]) for p in dict.fromkeys(c.passage_id for c in sentence.citations)]


def write_marks(marked: Sequence[Marked], folder: Path) -> None:
    text = "".join(m.model_dump_json() + "\n" for m in marked)
    (folder / MARKS_FILE).write_text(text, encoding="utf-8")


def label_shares(marked: Sequence[Marked]) -> dict[str, float | int | None]:
    """The five answer columns of evals/history.csv, as shares of all questions, how many
    answers the judge left unmarked, how many code answered, and how many errors on a question
    the library cannot answer or whose writer was not sure, all three with no label."""
    counts = Counter(m.label for m in marked)
    n = len(marked)
    shares: dict[str, float | int | None] = {
        name: round(counts[name] / n, 4) if n else None for name in LABELS
    }
    by_code = sum(1 for m in marked if m.by_code and m.label is None)
    errors = sum(1 for m in marked if m.error and m.label is None and not m.by_code)
    shares["unmarked"] = counts[None] - by_code - errors
    shares["by_code"] = by_code
    shares["errors"] = errors
    return shares


def library_sources(ids: Sequence[str], *, engine: sa.Engine | None = None) -> dict[str, Source]:
    """Each cited passage's text and a title made from its work and mantra, from session A's
    tables. Read only."""
    from vedic.db.lib_tables import passages, works  # session A's tables

    found: dict[str, Source] = {}
    unique = sorted(set(ids))
    query = sa.select(
        passages.c.passage_id, passages.c.text, passages.c.mantra_id, works.c.display_title
    ).join(works, works.c.work_id == passages.c.work_id)
    with (engine or get_engine()).connect() as conn:
        for start in range(0, len(unique), 5000):
            chunk = unique[start : start + 5000]
            for passage_id, text, mantra, title in conn.execute(
                query.where(passages.c.passage_id.in_(chunk))
            ):
                found[passage_id] = Source(
                    passage_id=passage_id, title=f"{title}, {mantra}", text=text
                )
    return found


# ---------------------------------------------------------------- marking sheets

SHEET_COLUMNS = (
    "qid",
    "question",
    "decision",
    "answer",
    "passages",
    "faithful",
    "answers",
    "unsupported",
    "clear",
    "label",
    "marked_by",
    "note",
)
MARK_VALUES: dict[str, tuple[str, ...]] = {
    "faithful": ("yes", "no"),
    "answers": ("fully", "partly", "no"),
    "unsupported": ("none", "minor", "major"),
    "clear": ("yes", "no"),
    "label": LABELS,
}


def pick_for_sheet(cases: Sequence[Case], n: int) -> list[Case]:
    """`n` answers for people to mark, in a fixed order made from a hash of the question ID.
    Only answers the judge marks: code labels the declines."""
    marked = [c for c in cases if needs_judge(c)]
    return sorted(marked, key=lambda c: content_hash(c.qid))[:n]


def write_sheet(cases: Sequence[Case], sources: Mapping[str, Source], path: Path) -> int:
    """A CSV that Excel and Google Sheets open, UTF-8 with a byte-order mark. It holds
    library text, so it stays in ../vedic-local."""
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SHEET_COLUMNS)
        writer.writeheader()
        for case in cases:
            order = cited_ids(case.sentences)
            number = {p: i for i, p in enumerate(order, start=1)}
            answer = "\n".join(
                f"({i}) {s.text} [{', '.join(_cites(s, number))}]"
                for i, s in enumerate(case.sentences, start=1)
            )
            passages = "\n\n".join(
                f"[{number[p]}] {sources[p].title}\n{sources[p].text}" for p in order
            )
            writer.writerow(
                {
                    "qid": case.qid,
                    "question": case.question,
                    "decision": case.decision or "",
                    "answer": answer,
                    "passages": passages,
                }
            )
    return len(cases)


def read_sheet(path: Path) -> dict[str, str]:
    """The labels people gave, by question ID. A row without a label is skipped; a label or
    mark that is not one of the allowed values is refused, naming its row."""
    labels: dict[str, str] = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for number, row in enumerate(csv.DictReader(handle), start=2):
            for column, allowed in MARK_VALUES.items():
                value = (row.get(column) or "").strip().lower()
                if value and value not in allowed:
                    raise ValueError(
                        f"row {number}: {column} must be one of {', '.join(allowed)}, not {value!r}"
                    )
            given = (row.get("label") or "").strip().lower()
            if given:
                labels[row["qid"]] = given
    return labels


MarkedBy = Literal["people", "second_model", "unnamed"]
SECOND_MODEL_PREFIX = "gpt"  # D-70: GPT, run by the lead's hand, marks what people would have


def marked_by(path: Path) -> MarkedBy:
    """Who marked a sheet, from its `marked_by` column: the second model when every marker's
    name begins with "gpt" (the lead's decision of 3 Dec, D-70), people when none does,
    unnamed when no row names one. A sheet that mixes them is refused: its agreement would
    count two kinds of marks as one."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        names = {(row.get("marked_by") or "").strip().lower() for row in csv.DictReader(handle)} - {
            ""
        }
    if not names:
        return "unnamed"
    gpt = {name for name in names if name.startswith(SECOND_MODEL_PREFIX)}
    if gpt and gpt != names:
        raise ValueError(
            f"a sheet is marked by one kind, the second model or people, not both: "
            f"{', '.join(sorted(names))}"
        )
    return "second_model" if gpt else "people"


def markers(path: Path) -> list[str]:
    """The names in a sheet's `marked_by` column, each once, as written."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        found = [(row.get("marked_by") or "").strip() for row in csv.DictReader(handle)]
    return sorted({name for name in found if name})


class Agreement(BaseModel):
    """The judge's labels against a second set of marks, on the answers both marked. The
    marks are people's, or the second model's (D-70); the judge is trusted (D-55) only on
    people's."""

    model_config = ConfigDict(frozen=True)

    n: int
    agree: int
    share: float | None
    trusted: bool
    differences: dict[str, int]  # "marks -> judge": how often
    marked_by: MarkedBy = "people"  # an agreement kept before 3 Dec was always people's
    markers: list[str] = Field(default_factory=list)
    disagreements: dict[str, str] = Field(default_factory=dict)  # qid -> "marks -> judge"


def agreement(
    judge: Mapping[str, str | None],
    marks: Mapping[str, str],
    *,
    marked_by: MarkedBy = "people",
    markers: Sequence[str] = (),
) -> Agreement:
    """The judge's labels against `marks`. Every answer they disagree on is named by its ID.
    Trusted (D-55: 85 % on 100) only against people's marks, never a second model's."""
    shared = sorted(q for q in set(judge) & set(marks) if judge[q] is not None)
    agree = sum(judge[q] == marks[q] for q in shared)
    share = round(agree / len(shared), 4) if shared else None
    apart = {q: f"{marks[q]} -> {judge[q]}" for q in shared if judge[q] != marks[q]}
    differences = Counter(apart.values())
    enough = share is not None and share >= TRUSTED_SHARE and len(shared) >= TRUSTED_N
    return Agreement(
        n=len(shared),
        agree=agree,
        share=share,
        trusted=enough and marked_by == "people",
        differences=dict(sorted(differences.items())),
        marked_by=marked_by,
        markers=list(markers),
        disagreements=apart,
    )


def judge_name(agreed: Agreement | None = None) -> str:
    """The `judge` column of evals/history.csv."""
    if agreed is not None and agreed.marked_by == "second_model" and agreed.share is not None:
        return f"{PROMPT.label} agrees with the second model {agreed.share:.2f} on {agreed.n}"
    if agreed is not None and agreed.trusted:
        return f"{PROMPT.label} checked {agreed.share:.2f} on {agreed.n}"
    return f"{PROMPT.label} indicative"
