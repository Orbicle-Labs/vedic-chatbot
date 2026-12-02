"""Shared test setup. The scripts folder is importable, so tests can load the Git hook code.
No test pays: the model gateway replays recordings unless a test is marked paid.

A test marked paid spends money with no `--max-usd`, no estimate and no budget gate (rule 4
holds only for `vedic gen`, `embed` and `eval`). So it runs only when the mark expression asks
for it, such as `-m "data and paid"` or `-m paid`. Every other way of selecting it skips it with
a reason that says how to ask: `-m data`, no `-m`, the project's addopts dropped
(`-o addopts=`), or the file named alone. On 2 Dec `pytest -m data` ran a paid search test three
times. A paid test's calls carry the tag `pytest-<test>` in the call log, so a call with no tag
is of unknown origin."""

from __future__ import annotations

import itertools
import re
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from vedic.llm import ledger
from vedic.llm.recording import MODE_ENV

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

PAID = "paid"
PAID_SKIP = (
    'a paid test runs only when the mark expression asks for paid, such as -m "data and paid" '
    "or -m paid: it spends with no --max-usd and no budget gate, so check its cost first"
)
_WORDS = frozenset({"and", "or", "not"})


def asks_for_paid(markexpr: str) -> bool:
    """Whether a `-m` expression asks for paid tests: whether, for some set of the other marks
    it names, the paid mark turns a test from left out into selected. So "paid", "data and
    paid" and "data or paid" ask; "", "data", "not paid" and "data and not paid" do not. It is
    pytest's own reading of the expression, so brackets and "not" count as pytest counts them.
    An expression pytest cannot read asks for nothing."""
    if PAID not in markexpr:
        return False
    try:
        from _pytest.mark.expression import Expression

        expression = Expression.compile(markexpr)
    except Exception:  # an older or newer pytest, or a malformed expression: the safe side
        return False
    names = sorted(set(re.findall(r"[A-Za-z_][\w.-]*", markexpr)) - _WORDS - {PAID})[:12]
    for size in range(len(names) + 1):
        for others in itertools.combinations(names, size):
            marks = frozenset(others)
            if _selects(expression, marks | {PAID}) and not _selects(expression, marks):
                return True
    return False


def _selects(expression: object, marks: frozenset[str]) -> bool:
    """Whether a compiled `-m` expression selects a test that carries exactly these marks."""
    evaluate = getattr(expression, "evaluate")  # noqa: B009, pytest's private Expression
    return bool(evaluate(lambda name, /, **_: name in marks))


def paid_tag(nodeid: str) -> str:
    """The call log's tag for the calls of one paid test."""
    return f"pytest-{nodeid}"


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if asks_for_paid(str(config.option.markexpr or "")):
        return
    skip = pytest.mark.skip(reason=PAID_SKIP)
    for item in items:
        if item.get_closest_marker(PAID) is not None:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _model_gateway_replays(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    if request.node.get_closest_marker(PAID) is None:
        monkeypatch.setenv(MODE_ENV, "replay")
        yield
        return
    tag = paid_tag(request.node.nodeid)
    with ledger.tagged(tag):  # the test's every call, in the tasks it starts too
        yield
    ledger.take_spent(tag)  # the sum lives in the call log: nothing is kept here
