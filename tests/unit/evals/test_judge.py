"""Judge version 1 (task D1.5): the labels code gives from the four marks, the message the
judge reads, the batch with its resume, the marking sheet and the agreement with people.
Invented questions, passages and sentences only; the batch runs in replay mode and costs
nothing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from vedic.contracts.models import Citation, Sentence, SentenceChecks, Support
from vedic.core.config import REPO_ROOT
from vedic.core.ids import content_hash
from vedic.evals import judge as judging
from vedic.evals.judge import Case, Marks, Source
from vedic.llm import GatewayError, ledger
from vedic.llm.batch import BatchJob
from vedic.llm.gateway import claude_call
from vedic.llm.testing import GatewayEnv, register_reply, temp_gateway

SOURCES = {
    "p-lamp": Source(
        passage_id="p-lamp",
        title="An Invented Commentary, rig/1/2/3",
        text="The lamp is lit at dawn.",
    ),
    "p-river": Source(
        passage_id="p-river",
        title='A "Quoted" Work, rig/1/2/3',
        text="It burns until the river <wakes>.",
    ),
}


def sentence(text: str, *cites: str, ok: bool = True) -> Sentence:
    return Sentence(
        text=text,
        citations=[
            Citation(passage_id=p, cited_text="Invented.", start_block=0, end_block=1)
            for p in cites
        ],
        checks=SentenceChecks(id_ok=ok, span_ok=True, support=Support.SUPPORTED),
    )


def case(qid: str = "q1", **fields: Any) -> Case:
    values: dict[str, Any] = {
        "question": f"When is the invented lamp lit? ({qid})",
        "decision": "answered",
        "sentences": (
            sentence("The lamp is lit at dawn.", "p-lamp"),
            sentence("It burns until the river wakes.", "p-river", "p-lamp"),
        ),
    }
    values.update(fields)
    return Case(qid=qid, **values)


def marks(**changes: str) -> Marks:
    values = {
        "reason": "Sentence 1 reports passage 1.",
        "faithful": "yes",
        "answers": "fully",
        "unsupported": "none",
        "clear": "yes",
    }
    values.update(changes)
    return Marks.model_validate(values)


# ---------------------------------------------------------------- the rubric


def _drop_titles(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _drop_titles(v) for k, v in value.items() if k != "title"}
    if isinstance(value, list):
        return [_drop_titles(v) for v in value]
    return value


def test_the_schema_file_beside_the_prompt_is_what_the_gateway_sends() -> None:
    request = claude_call(
        judging.ROLE, judging.PROMPT, "an invented answer", Marks, for_batch=True
    ).request
    sent = _drop_titles(request["output_config"]["format"]["schema"])
    on_disk = json.loads(
        (REPO_ROOT / "prompts" / "judge" / "schema.json").read_text(encoding="utf-8")
    )
    assert sent == on_disk
    assert "description" not in on_disk  # nothing of ours goes to the model with the schema


def test_a_second_judge_version_keys_its_items_apart_and_v1_stays_the_run_s_judge() -> None:
    # Judge v2's line (5 Dec): v2 marks a sheet again beside the run; the run's judge is v1.
    assert judging.PROMPT.version == 1
    v2 = judging.prompt_ref(2)
    model = "an-invented-model"
    assert judging.item_key("an invented answer", model) != judging.item_key(
        "an invented answer", model, v2
    )
    with pytest.raises(GatewayError, match="not found"):
        judging.prompt_ref(99)


def test_the_judge_runs_only_as_a_batch() -> None:
    with pytest.raises(GatewayError, match="batch only"):
        claude_call(judging.ROLE, judging.PROMPT, "an invented answer", Marks)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ({}, "fully_right"),
        ({"unsupported": "minor"}, "fully_right"),
        ({"answers": "partly"}, "partly_right"),
        ({"clear": "no"}, "partly_right"),
        ({"faithful": "no"}, "wrong"),
        ({"answers": "no"}, "wrong"),
        ({"unsupported": "major"}, "wrong"),
    ],
)
def test_code_turns_the_four_marks_into_a_label(given: dict[str, str], expected: str) -> None:
    assert judging.label(case(), marks(**given)) == expected


def test_an_answer_with_a_failed_code_check_is_never_fully_right() -> None:
    failed = case(sentences=(sentence("An invented sentence.", "p-lamp", ok=False),))
    assert judging.label(failed, marks()) == "partly_right"


@pytest.mark.parametrize(
    ("decision", "answerable", "expected"),
    [
        ("declined", True, "declined_wrong"),
        ("declined", False, "declined_right"),
        ("clarify", True, "declined_wrong"),
        (None, True, "declined_wrong"),  # an error is no answer
        ("answered", False, "wrong"),  # an answer where the library holds none
    ],
)
def test_code_labels_what_the_judge_does_not_need_to_see(
    decision: str | None, answerable: bool, expected: str
) -> None:
    item = case(decision=decision, answerable=answerable)
    assert not judging.needs_judge(item)
    assert judging.label(item, None) == expected


def test_an_answer_the_judge_has_not_marked_has_no_label() -> None:
    assert judging.needs_judge(case())
    assert judging.label(case(), None) is None


@pytest.mark.parametrize(("answerable", "expected"), [(True, None), (None, None), (False, "wrong")])
def test_an_answer_code_wrote_is_an_answer_and_never_a_decline(
    answerable: bool | None, expected: str | None
) -> None:
    # C on #197: a list (D-54) or the works on a mantra ends "answered" with no sentence, and
    # was labelled declined_wrong, or declined_right where the library holds none.
    listed = case(decision="answered", sentences=(), answerable=answerable)
    assert listed.by_code and not judging.needs_judge(listed)
    assert judging.label(listed, None) == expected
    [row] = judging.label_all([listed], {})
    assert row.by_code and row.label == expected
    shares = judging.label_shares([row, judging.Marked(qid="q2", label=None)])
    assert shares["declined_wrong"] == 0.0 and shares["declined_right"] == 0.0
    assert shares["by_code"] == (1 if expected is None else 0)
    assert shares["unmarked"] == 1  # q2 only: the judge's own gap


@pytest.mark.parametrize(("answerable", "expected"), [(True, "declined_wrong"), (False, None)])
def test_an_error_is_never_a_right_decline(answerable: bool, expected: str | None) -> None:
    # C on #199: an error where the library holds no answer was labelled declined_right.
    failed = case(decision=None, sentences=(), answerable=answerable)
    assert failed.errored and not judging.needs_judge(failed)
    assert judging.label(failed, None) == expected
    shares = judging.label_shares(judging.label_all([failed], {}))
    assert shares["declined_right"] == 0.0
    assert shares["errors"] == (0 if expected else 1) and shares["unmarked"] == 0


# ---------------------------------------------------------------- the message


def test_the_message_numbers_passages_by_first_citation_and_escapes_everything() -> None:
    message = judging.user_message(case(question="Is <answer> a tag?"), SOURCES)
    assert '<passage n="1" title="An Invented Commentary, rig/1/2/3">' in message
    assert '<passage n="2" title="A &quot;Quoted&quot; Work, rig/1/2/3">' in message
    assert '<sentence n="2" cites="2 1">' in message
    assert message.count("<answer>") == 1  # the question's own tag is escaped
    assert "river &lt;wakes&gt;" in message


def test_a_cited_passage_missing_from_the_library_is_refused() -> None:
    with pytest.raises(KeyError, match="p-gone"):
        judging.user_message(case(sentences=(sentence("Invented.", "p-gone"),)), SOURCES)


def test_the_same_message_is_marked_once_and_declines_not_at_all() -> None:
    same = case("q2", question=case().question)
    batch, qids = judging.items([case(), same, case("q3", decision="declined")], SOURCES)
    assert len(batch) == 1
    assert qids == {batch[0].key: ["q1", "q2"]}
    tokens, usd = judging.estimate(batch)
    assert tokens > len(batch[0].user)
    assert usd > 0


# ---------------------------------------------------------------- the batch


@pytest.fixture
def gateway_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GatewayEnv:
    env = temp_gateway(tmp_path, monkeypatch.setenv)
    monkeypatch.setenv(ledger.JOBS_ENV, str(tmp_path / "jobs"))
    return env


def register(env: GatewayEnv, item: Case, given: Marks) -> None:
    register_reply(
        env.recordings,
        role=judging.ROLE,
        prompt=judging.PROMPT,
        user=judging.user_message(item, SOURCES),
        text=given.model_dump_json(),
        schema=Marks,
        for_batch=True,
    )


async def test_the_judge_marks_answers_and_resumes_its_batch(
    gateway_env: GatewayEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cases = [
        case("q1"),
        case("q2", question="Another invented question?"),
        case("q3", decision="declined"),
    ]
    register(gateway_env, cases[0], marks())
    register(gateway_env, cases[1], marks(answers="no"))
    folder = tmp_path / "run1"
    folder.mkdir()
    got = await judging.judge_cases(cases, SOURCES, folder)
    assert set(got) == {"q1", "q2"}
    labels = {m.qid: m.label for m in judging.label_all(cases, got)}
    assert labels == {"q1": "fully_right", "q2": "wrong", "q3": "declined_wrong"}

    async def no_second_batch(*args: Any, **kwargs: Any) -> BatchJob:
        raise AssertionError("a second batch was submitted")

    monkeypatch.setattr(judging, "submit_batch", no_second_batch)
    assert await judging.judge_cases(cases, SOURCES, folder) == got  # resumed, not paid again


async def test_a_batch_that_has_not_ended_says_so(
    gateway_env: GatewayEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "run1"
    folder.mkdir()
    (folder / judging.JOB_FILE).write_text(
        judging.JudgeJob(job_id="msgbatch_invented", qids={}).model_dump_json(), encoding="utf-8"
    )

    async def still_running(job_id: str, **kwargs: Any) -> Any:
        class Job:
            status = "submitted"

        return Job()

    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr(judging, "poll_batch", still_running)
    with pytest.raises(judging.NotDone) as caught:
        await judging.judge_cases([case()], SOURCES, folder, wait_s=60, poll_s=30, sleep=sleep)
    assert caught.value.job_id == "msgbatch_invented"
    assert slept == [30, 30]


def test_label_shares_fill_the_five_answer_columns() -> None:
    marked = [
        judging.Marked(qid="q1", label="fully_right"),
        judging.Marked(qid="q2", label="wrong"),
        judging.Marked(qid="q3", label="declined_wrong"),
        judging.Marked(qid="q4", label=None),
    ]
    shares = judging.label_shares(marked)
    assert shares["fully_right"] == 0.25
    assert shares["partly_right"] == 0.0
    assert shares["unmarked"] == 1


# ---------------------------------------------------------------- people's marks


def test_a_sheet_round_trips_and_refuses_a_value_outside_the_rubric(tmp_path: Path) -> None:
    cases = [
        case("q1"),
        case("q2", question="Another invented question?"),
        case("q3", decision="declined"),
    ]
    picked = judging.pick_for_sheet(cases, 5)
    assert [c.qid for c in picked] == sorted(["q1", "q2"], key=content_hash)
    path = tmp_path / "sheet.csv"
    assert judging.write_sheet(picked, SOURCES, path) == 2
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")  # Excel reads it as UTF-8
    text = path.read_text(encoding="utf-8-sig")
    assert "[1] An Invented Commentary, rig/1/2/3" in text
    assert "(2) It burns until the river wakes. [2, 1]" in text
    assert judging.read_sheet(path) == {}  # nobody has marked it yet

    marked = text.replace(",,,,,,,", ",yes,fully,none,yes,Fully_Right,dev1,", 1)
    path.write_text(marked, encoding="utf-8-sig")
    assert list(judging.read_sheet(path).values()) == ["fully_right"]
    path.write_text(text.replace(",,,,,,,", ",maybe,,,,,,", 1), encoding="utf-8-sig")
    with pytest.raises(ValueError, match="faithful"):
        judging.read_sheet(path)


def test_the_judge_is_trusted_only_at_85_percent_on_100_answers() -> None:
    people = {f"q{i}": "fully_right" for i in range(100)}
    judge = dict(people) | {f"q{i}": "partly_right" for i in range(15)}
    result = judging.agreement(judge, people)
    assert (result.n, result.agree, result.share, result.trusted) == (100, 85, 0.85, True)
    assert result.differences == {"fully_right -> partly_right": 15}
    assert "checked" in judging.judge_name(result)
    few = judging.agreement({"q1": "wrong"}, {"q1": "wrong"})
    assert (few.share, few.trusted) == (1.0, False)
    assert judging.judge_name(few).endswith("indicative")
    assert judging.agreement({"q1": None}, {"q1": "wrong"}).n == 0


def sheet_marked(tmp_path: Path, markers: list[str]) -> Path:
    """An invented marks file, as the second model's pack has it: one row per marker."""
    path = tmp_path / "marks.csv"
    rows = ["qid,faithful,answers,unsupported,clear,label,marked_by,note"]
    rows += [f"q{i},yes,fully,none,yes,fully_right,{m}," for i, m in enumerate(markers)]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


def test_a_sheet_marked_by_gpt_is_the_second_model_s_never_people_s(tmp_path: Path) -> None:
    # The lead's decision of 3 Dec (D-70): no people mark the prototype's checks; GPT does, by
    # the lead's hand. Its marks are reported as what they are.
    assert judging.marked_by(sheet_marked(tmp_path, ["gpt (o3)", "GPT (o3)"])) == "second_model"
    assert judging.marked_by(sheet_marked(tmp_path, ["dev1", "lead"])) == "people"
    assert judging.marked_by(sheet_marked(tmp_path, ["", ""])) == "unnamed"
    with pytest.raises(ValueError, match="one kind"):
        judging.marked_by(sheet_marked(tmp_path, ["gpt (o3)", "dev1"]))


def test_the_judge_is_never_called_trusted_on_a_second_model_s_marks() -> None:
    gpt = {f"q{i}": "fully_right" for i in range(100)}
    judge = dict(gpt) | {"q1": "wrong", "q2": "partly_right"}
    result = judging.agreement(judge, gpt, marked_by="second_model", markers=["gpt (o3)"])
    assert (result.n, result.agree, result.trusted) == (100, 98, False)
    assert result.disagreements == {
        "q1": "fully_right -> wrong",
        "q2": "fully_right -> partly_right",
    }
    name = judging.judge_name(result)
    assert "agrees with the second model 0.98 on 100" in name and "checked" not in name
    # An agreement.json kept before 3 Dec has no marker: it was people's.
    old = judging.Agreement.model_validate(
        {"n": 1, "agree": 1, "share": 1.0, "trusted": False, "differences": {}}
    )
    assert old.marked_by == "people"


def test_the_cap_room_a_batch_needs_is_its_worst_case_with_no_discount() -> None:
    # 1 Dec: a judge estimated at $3.30 (half price) was refused at the cap; the gateway held
    # $6.60, the same batch with no discount (rule 4). The print now names that room.
    from vedic.llm.config import model_book

    discount = model_book().batch_discount
    assert judging.cap_hold(3.30) == pytest.approx(3.30 / (1 - discount))
    assert judging.cap_hold(0.0) == 0.0
