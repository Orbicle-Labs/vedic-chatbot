"""A test marked paid spends money with no ceiling, no estimate and no budget gate, so it runs
only when the mark expression asks for it (2 Dec: `pytest -m data` ran a paid search test three
times). These tests can never run a paid test, even if the rule broke: they read the rule, or
let pytest only collect the real paid test file (--collect-only executes nothing) and report
whether the rule marked it skipped."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

TESTS = Path(__file__).resolve().parents[1]
PAID_TEST = "tests/integration/search/test_typed_form_data.py"
NAME = "test_the_dense_arm_on_the_typed_question_only_against_all_forms"

# A plugin for the collecting process: after collection it prints each item with the skip mark
# the rule gave it, if any. --collect-only then stops before any setup or test.
REPORTER = """
def pytest_collection_finish(session):
    for item in session.items:
        skip = item.get_closest_marker("skip")
        reason = skip.kwargs.get("reason", "") if skip is not None else ""
        print(f"PLAN {item.name} skip={skip is not None} reason={reason}")
"""


def shared_conftest() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "shared_conftest_under_test", TESTS / "conftest.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "expression",
    ["paid", "data and paid", "paid and data", "(data and paid)", "data or paid", "not not paid"],
)
def test_a_mark_expression_that_names_paid_asks_for_paid_tests(expression: str) -> None:
    assert shared_conftest().asks_for_paid(expression)


@pytest.mark.parametrize(
    "expression",
    ["", "data", "not paid", "data and not paid", "not data and not paid", "not (paid)", "unpaid"],
)
def test_no_other_expression_asks_for_them(expression: str) -> None:
    assert not shared_conftest().asks_for_paid(expression)


def collect(tmp_path: Path, *args: str) -> str:
    """Collect the real paid test file in another process, and only collect it."""
    (tmp_path / "paid_plan_reporter.py").write_text(REPORTER, encoding="utf-8")
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([str(tmp_path), os.environ.get("PYTHONPATH", "")]),
    }
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-p", "paid_plan_reporter",
         "-p", "no:cacheprovider", *args, PAID_TEST],
        cwd=TESTS.parent,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        check=False,
    )  # fmt: skip
    return done.stdout + done.stderr


@pytest.mark.parametrize(
    "args",
    [
        ("-m", "data"),  # what CLAUDE.md's command table says for library tests
        ("-o", "addopts="),  # the project's own -m dropped, and only the file named
        ("-o", "addopts=", "-m", "data"),
    ],
)
def test_a_paid_test_is_skipped_unless_its_mark_is_asked_for(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    out = collect(tmp_path, *args)
    assert f"PLAN {NAME} skip=True" in out, out
    assert 'asks for paid, such as -m "data and paid"' in out, out


def test_asked_for_by_its_mark_a_paid_test_is_not_skipped(tmp_path: Path) -> None:
    out = collect(tmp_path, "-m", "data and paid")
    assert f"PLAN {NAME} skip=False" in out, out


def test_a_paid_test_s_calls_carry_its_name_as_their_tag() -> None:
    nodeid = f"{PAID_TEST}::{NAME}"
    assert shared_conftest().paid_tag(nodeid) == f"pytest-{nodeid}"
