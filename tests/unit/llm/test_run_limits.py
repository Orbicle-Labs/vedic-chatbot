"""A measuring run's own output limits (#215, #219): the request and the cap check count them,
nothing outside `vedic eval run` reaches them, and the file's limits come back afterwards."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from vedic.llm import config
from vedic.llm.errors import GatewayError, UnknownRole

SRC = Path(__file__).resolve().parents[3] / "src" / "vedic"


def requests(tmp_path: Path, role: str) -> tuple[dict[str, object], float]:
    from vedic.llm.gateway import _claude_worst, claude_call

    (tmp_path / "p").mkdir(exist_ok=True)
    (tmp_path / "p" / "v1.md").write_text("An invented prompt.", encoding="utf-8")
    os.environ["VEDIC_PROMPTS_DIR"] = str(tmp_path)
    try:
        call = claude_call(role, ("p", 1), "q", None)
        return call.request, _claude_worst(call, "q")
    finally:
        del os.environ["VEDIC_PROMPTS_DIR"]


def test_a_runs_limit_reaches_the_request_and_the_cap_check_then_goes(tmp_path: Path) -> None:
    file_limit = config.model_book().role("write_normal").max_tokens
    before, worst_before = requests(tmp_path, "write_normal")
    with config.run_limits({"write_normal": 1800, "plan_deep": 1200}) as kept:
        during, worst_during = requests(tmp_path, "write_normal")
        assert requests(tmp_path, "plan_deep")[0]["max_tokens"] == 1200
    after, _ = requests(tmp_path, "write_normal")
    assert kept == {"write_normal": file_limit, "plan_deep": 700}
    assert before["max_tokens"] == after["max_tokens"] == file_limit
    assert during["max_tokens"] == 1800
    assert worst_during > worst_before  # the gateway's cap check counts the run's limit
    assert during["model"] == before["model"]  # a limit changes no model


@pytest.mark.parametrize(
    ("limits", "error"),
    [
        ({"no_such_role": 100}, UnknownRole),
        ({"judge": 100}, GatewayError),  # batch only
        ({"write_normal": 0}, GatewayError),
        ({"write_normal": config.MAX_RUN_LIMIT + 1}, GatewayError),
    ],
)
def test_a_wrong_limit_is_refused_and_leaves_the_file_as_it_is(
    limits: dict[str, int], error: type[Exception]
) -> None:
    with pytest.raises(error), config.run_limits(limits):
        pass
    assert config.model_book().role("write_normal").max_tokens == 1200


def test_nothing_but_the_eval_command_sets_a_runs_limits() -> None:
    # The API, the answer path and search read the file as it is (the lead tab, #215).
    users = sorted(
        str(path.relative_to(SRC))
        for path in SRC.rglob("*.py")
        if "run_limits(" in path.read_text(encoding="utf-8")
    )
    assert users == ["evals\\cli.py", "llm\\config.py"] or users == [
        "evals/cli.py",
        "llm/config.py",
    ]
