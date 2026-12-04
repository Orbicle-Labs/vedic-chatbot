"""The Message Batches path: submit, poll and fetch. Replay mode and a fake API. Invented text."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2
import pytest
from anthropic.types import Message
from anthropic.types.messages import MessageBatchRequestCounts
from pydantic import BaseModel

from vedic.llm import SpendCapReached, ledger
from vedic.llm import claude as claude_module
from vedic.llm.batch import (
    BatchItem,
    batch_hold_usd,
    fetch_batch,
    load_job,
    parse_results,
    poll_batch,
    submit_batch,
)
from vedic.llm.config import model_book
from vedic.llm.errors import GatewayError, ProviderError
from vedic.llm.testing import GatewayEnv, register_reply

PROMPT = ("test", 1)
ITEMS = [
    BatchItem(key="k1", user="An invented passage about a lamp."),
    BatchItem(key="k2", user="An invented passage about stones."),
]


@pytest.fixture
def jobs(gateway_env: GatewayEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "jobs"
    monkeypatch.setenv("VEDIC_LLM_JOBS", str(folder))
    return folder


SIZED_FOR_USD = 40.0  # the cap the batches below are sized for


@pytest.fixture
def cap_40(monkeypatch: pytest.MonkeyPatch) -> Iterator[float]:
    """The daily cap at 40 dollars for one test, whatever config/app.yaml says: only the file's
    number is replaced, and every caller still reads it through `model_book()` (the lead raised
    the file's cap to 100 on 1 Dec, which these batches were not sized for)."""
    from vedic.llm import config

    real = config.load_config

    def load(name: str) -> dict[str, Any]:
        loaded = real(name)
        if name == "app":
            loaded = {**loaded, "spend": {**loaded["spend"], "daily_cap_usd": SIZED_FOR_USD}}
        return loaded

    monkeypatch.setattr(config, "load_config", load)
    config.model_book.cache_clear()
    yield SIZED_FOR_USD
    config.model_book.cache_clear()  # the next test reads the file's own cap again


def test_the_cap_fixture_changes_only_the_cap(cap_40: float) -> None:
    from vedic.core.config import load_config as from_file
    from vedic.llm import config

    capped = model_book()
    assert capped.daily_cap_usd == cap_40
    real = config.parse_book(from_file("models"), from_file("app"))
    assert capped.model_copy(update={"daily_cap_usd": real.daily_cap_usd}) == real


def test_a_batch_key_must_fit_the_api() -> None:
    with pytest.raises(ValueError):
        BatchItem(key="has a space", user="x")
    with pytest.raises(ValueError):
        BatchItem(key="k" * 65, user="x")


async def test_repeated_keys_are_refused(jobs: Path) -> None:
    with pytest.raises(GatewayError, match="repeat"):
        await submit_batch("sets", PROMPT, [ITEMS[0], ITEMS[0]])


async def test_a_replayed_batch_returns_one_result_per_key(
    jobs: Path, gateway_env: GatewayEnv
) -> None:
    for item, text in zip(ITEMS, ('{"n": 1}', '{"n": 2}'), strict=True):
        register_reply(
            gateway_env.recordings,
            role="sets",
            prompt=PROMPT,
            user=item.user,
            text=text,
            for_batch=True,
        )
    job = await submit_batch("sets", PROMPT, ITEMS)
    assert (job.status, job.mode) == ("ended", "replay")
    results = await fetch_batch(job.job_id)
    assert [(r.key, r.status, r.text) for r in results] == [
        ("k1", "succeeded", '{"n": 1}'),
        ("k2", "succeeded", '{"n": 2}'),
    ]
    assert load_job(job.job_id).status == "fetched"
    assert await fetch_batch(job.job_id) == results  # from the saved file
    assert not gateway_env.ledger.exists()

    class Count(BaseModel):
        n: int

    assert parse_results(results, Count) == {"k1": Count(n=1), "k2": Count(n=2)}


# ---------------------------------------------------------------- a fake API


def _message(text: str) -> Message:
    return Message.model_validate(
        {
            "id": "msg_invented",
            "type": "message",
            "role": "assistant",
            "model": "model-h",
            "content": [{"type": "text", "text": text}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {
                "input_tokens": 1000,
                "output_tokens": 200,
                "cache_read_input_tokens": 3000,
                "cache_creation_input_tokens": 0,
            },
        }
    )


class _Batches:
    def __init__(self) -> None:
        self.created: list[Any] = []
        self.status = "in_progress"

    async def create(self, requests: Any) -> Any:
        self.created.append(requests)
        return SimpleNamespace(id=f"msgbatch_invented{len(self.created)}")

    async def retrieve(self, job_id: str) -> Any:
        counts = MessageBatchRequestCounts(
            canceled=0, errored=1, expired=0, processing=0, succeeded=1
        )
        return SimpleNamespace(processing_status=self.status, request_counts=counts)

    async def results(self, job_id: str) -> Any:
        async def entries() -> Any:
            yield SimpleNamespace(
                custom_id="k1", result=SimpleNamespace(type="succeeded", message=_message("ok"))
            )
            error = SimpleNamespace(error=SimpleNamespace(type="invalid_request_error"))
            yield SimpleNamespace(
                custom_id="k2", result=SimpleNamespace(type="errored", error=error)
            )

        return entries()


class _Client:
    def __init__(self, batches: _Batches) -> None:
        self.messages = SimpleNamespace(batches=batches)

    async def close(self) -> None:
        return None


def _go_live(monkeypatch: pytest.MonkeyPatch) -> _Batches:
    batches = _Batches()
    monkeypatch.setenv("VEDIC_LLM_MODE", "live")
    monkeypatch.setattr(claude_module, "make_client", lambda settings, timeout_s: _Client(batches))
    return batches


async def test_a_batch_whose_submission_lost_its_connection_is_not_sent_again(
    jobs: Path, gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    # It may have been made before the line dropped: a second would be paid unseen.
    batches = _go_live(monkeypatch)

    async def drops(requests: Any) -> Any:
        batches.created.append(requests)
        raise anthropic.APIConnectionError(request=httpx2.Request("POST", "https://x.invalid"))

    monkeypatch.setattr(batches, "create", drops)
    with pytest.raises(ProviderError):
        await submit_batch("sets", PROMPT, ITEMS)
    assert len(batches.created) == 1


async def test_a_live_batch_is_submitted_polled_and_fetched_once(
    jobs: Path, gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    batches = _go_live(monkeypatch)
    job = await submit_batch("sets", PROMPT, ITEMS)
    assert job.job_id == "msgbatch_invented1"
    [requests] = batches.created
    assert [r["custom_id"] for r in requests] == ["k1", "k2"]
    assert requests[0]["params"]["max_tokens"] == model_book().role("sets").max_tokens

    assert (await poll_batch(job.job_id)).status == "submitted"
    with pytest.raises(GatewayError, match="not ended"):
        await fetch_batch(job.job_id)
    batches.status = "ended"
    assert (await poll_batch(job.job_id)).status == "ended"

    results = await fetch_batch(job.job_id)
    assert [(r.key, r.status) for r in results] == [("k1", "succeeded"), ("k2", "errored")]
    assert results[1].error == "invalid_request_error"
    haiku = model_book().claude["haiku"]
    half = (1000 * haiku.usd_in + 200 * haiku.usd_out) * 0.5 / 1_000_000
    half += 3000 * (haiku.usd_cache_read or 0.0) * 0.5 / 1_000_000  # the discount stacks
    lines = ledger.read(gateway_env.ledger)[0]
    assert [line.stop_reason for line in lines] == ["batch_submitted", "batch_fetched"]
    assert lines[1].cost_usd == pytest.approx(half)
    assert lines[1].items == 2

    await fetch_batch(job.job_id)  # a second fetch reads the file and logs nothing
    assert len(ledger.read(gateway_env.ledger)[0]) == 2
    assert load_job(job.job_id).cost_usd == pytest.approx(half)


async def test_a_shared_text_goes_into_every_request_and_into_the_worst_case(
    jobs: Path, gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    batches = _go_live(monkeypatch)
    shared = "An invented topic list. " * 400
    plain = await submit_batch("sets", PROMPT, ITEMS)
    with_list = await submit_batch("sets", PROMPT, ITEMS, shared=shared)
    _, requests = batches.created
    for request in requests:
        first, rest = request["params"]["messages"][0]["content"]
        assert first == {"type": "text", "text": shared, "cache_control": {"type": "ephemeral"}}
        assert rest["type"] == "text"
    assert with_list.worst_usd > plain.worst_usd
    assert with_list.request_keys != plain.request_keys  # a different request, another key
    assert plain.shared_sha == "" and len(with_list.shared_sha) == 12  # a hash, never the text


async def test_the_hold_a_command_prints_is_the_hold_the_gateway_takes(
    jobs: Path, gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 4 Dec: the cards and sets commands printed their own worst case ($46.84, $17.03) while the
    # gateway held $56.79 and $17.29. `batch_hold_usd` is the gateway's own figure.
    _go_live(monkeypatch)
    shared = "An invented topic list. " * 40
    users = [item.user for item in ITEMS]
    for extra in ("", shared):
        job = await submit_batch("sets", PROMPT, ITEMS, shared=extra)
        assert batch_hold_usd("sets", PROMPT, users, shared=extra) == pytest.approx(job.worst_usd)
    assert batch_hold_usd("sets", PROMPT, []) == 0.0


async def test_a_batch_not_yet_fetched_holds_its_worst_case_against_the_cap(
    jobs: Path, gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch, cap_40: float
) -> None:
    """Two batches submitted before either is fetched cannot pass the cap together."""
    batches = _go_live(monkeypatch)

    def big(prefix: str) -> list[BatchItem]:  # each one's worst case is about 28 of the 40
        return [BatchItem(key=f"{prefix}{n}", user="An invented passage.") for n in range(7_000)]

    first = await submit_batch("sets", PROMPT, big("a"))
    assert cap_40 / 2 < first.worst_usd < cap_40  # one fits; two together do not
    assert ledger.reserved_usd(jobs) == pytest.approx(first.worst_usd)
    with pytest.raises(SpendCapReached, match="held for batches"):
        await submit_batch("sets", PROMPT, big("b"))
    assert len(batches.created) == 1

    batches.status = "ended"
    await poll_batch(first.job_id)
    assert ledger.reserved_usd(jobs) == pytest.approx(first.worst_usd)  # ended, not fetched
    await fetch_batch(first.job_id)  # the real cost replaces the hold
    assert ledger.reserved_usd(jobs) == 0
    await submit_batch("sets", PROMPT, big("c"))
    assert len(batches.created) == 2


async def test_a_replayed_batch_holds_nothing(jobs: Path, gateway_env: GatewayEnv) -> None:
    register_reply(
        gateway_env.recordings,
        role="sets",
        prompt=PROMPT,
        user=ITEMS[0].user,
        text="x",
        for_batch=True,
    )
    await submit_batch("sets", PROMPT, ITEMS[:1])
    assert ledger.reserved_usd(jobs) == 0


async def test_the_cap_is_checked_against_the_whole_batch_before_it_is_sent(
    jobs: Path, gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch, cap_40: float
) -> None:
    batches = _go_live(monkeypatch)
    many = [BatchItem(key=f"k{n}", user="An invented passage.") for n in range(20_000)]
    # Each item alone is a fraction of a cent; the whole batch's worst case is about 80.
    with pytest.raises(SpendCapReached, match=f"daily cap of \\${cap_40:.2f}"):
        await submit_batch("sets", PROMPT, many)
    assert batches.created == []
    assert ledger.read(gateway_env.ledger)[0][-1].status == "cap_refused"


async def test_a_batch_s_usage_is_read_again_with_no_job_file_and_no_cost_logged(
    jobs: Path, gateway_env: GatewayEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vedic.llm.batch import batch_usage

    _go_live(monkeypatch)
    usage = await batch_usage("msgbatch_from_the_other_laptop")
    assert [(u.key, u.status, u.output_tokens) for u in usage] == [
        ("k1", "succeeded", 200),
        ("k2", "errored", 0),
    ]
    assert usage[0].stop_reason == "end_turn" and usage[0].input_tokens == 1000
    assert (usage[0].cache_read_tokens, usage[0].cache_write_tokens) == (3000, 0)
    assert not gateway_env.ledger.exists()  # reading again is free: nothing is logged
    with pytest.raises(GatewayError, match="not a batch ID"):
        await batch_usage("../not a batch")
