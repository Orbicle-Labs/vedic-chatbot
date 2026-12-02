"""The review API's admin tokens. Invented tokens only."""

from __future__ import annotations

from structlog.testing import capture_logs

from vedic.guard import admin


def test_tokens_are_read_as_label_and_token_pairs_and_a_bad_pair_is_never_logged() -> None:
    with capture_logs() as logs:
        tokens = admin.parse_tokens(
            "Reader One:invented-token-aaaa, reader-two:invented-token-bbbb,"
            "no-colon-here,:empty-label,empty-token:, , " + "x" * 41 + ":long-label"
        )
    assert tokens == {"invented-token-aaaa": "Reader One", "invented-token-bbbb": "reader-two"}
    [line] = logs
    assert line == {"event": "admin_tokens_skipped", "count": 4, "log_level": "warning"}
    assert admin.parse_tokens(None) == {} and admin.parse_tokens("") == {}


def test_a_bearer_token_names_its_reviewer_and_anything_else_names_none() -> None:
    tokens = {"invented-token-aaaa": "Reader One"}
    assert admin.reviewer_for("Bearer invented-token-aaaa", tokens) == "Reader One"
    for header in (
        None,
        "",
        "invented-token-aaaa",
        "Bearer invented-token-aaab",
        "Basic invented-token-aaaa",
        "Bearer ",
    ):
        assert admin.reviewer_for(header, tokens) is None
    assert admin.reviewer_for("Bearer invented-token-aaaa", {}) is None


def test_ten_failures_in_the_window_block_an_address_until_it_passes() -> None:
    now = [0.0]
    attempts = admin.FailedAttempts(clock=lambda: now[0])
    for _ in range(admin.FAILURES_PER_WINDOW - 1):
        attempts.failed("192.0.2.1")
    assert not attempts.blocked("192.0.2.1")
    attempts.failed("192.0.2.1")
    assert attempts.blocked("192.0.2.1") and not attempts.blocked("192.0.2.2")
    now[0] = admin.WINDOW_S + 1
    assert not attempts.blocked("192.0.2.1")


def test_only_an_address_with_a_failure_in_the_window_is_held() -> None:
    """Before 2 Dec, asking whether an address was blocked kept it for good, so every address
    that ever reached a review route stayed in memory."""
    now = [0.0]
    attempts = admin.FailedAttempts(clock=lambda: now[0])
    for n in range(500):
        assert not attempts.blocked(f"198.51.100.{n}")  # a reviewer with a right token
    assert len(attempts) == 0
    for n in range(300):
        attempts.failed(f"192.0.2.{n}")
    assert len(attempts) == 300
    now[0] = admin.WINDOW_S + 1
    attempts.failed("203.0.113.9")  # one more failure, from anyone, sweeps the old ones away
    assert len(attempts) == 1
    assert not attempts.blocked("192.0.2.7") and len(attempts) == 1


def test_a_sweep_never_unblocks_an_address_inside_its_window() -> None:
    now = [0.0]
    attempts = admin.FailedAttempts(clock=lambda: now[0])
    attempts.failed("192.0.2.200")  # an old failure of another address
    now[0] = admin.WINDOW_S - 5
    for _ in range(admin.FAILURES_PER_WINDOW):
        attempts.failed("192.0.2.1")
    now[0] = admin.WINDOW_S + 1
    attempts.failed("192.0.2.2")  # sweeps: the old address goes, the blocked one stays blocked
    assert attempts.blocked("192.0.2.1")
    assert len(attempts) == 2
