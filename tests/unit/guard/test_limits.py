"""Rate limits (task D2.4): sliding windows per address and per session, hashed addresses."""

from __future__ import annotations

import pytest

from vedic.guard.limits import DAY_S, MINUTE_S, REPORTS, Limits, RateLimiter


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def limiter(clock: Clock, minute: int = 3, day: int = 5, session: int = 2) -> RateLimiter:
    return RateLimiter(Limits(minute, day, session), clock=clock, salt=b"invented-salt")


def test_an_address_gets_its_questions_per_minute_and_then_waits() -> None:
    clock = Clock()
    limits = limiter(clock, session=99)
    assert [limits.check("10.0.0.1", f"s{n}") for n in range(3)] == [None, None, None]
    refused = limits.check("10.0.0.1", "s9")
    assert refused is not None and refused.message_key == "limits.address_minute"
    assert refused.retry_after_s == MINUTE_S + 1
    assert limits.check("10.0.0.2", "s9") is None  # another address is not touched
    clock.now += MINUTE_S
    assert limits.check("10.0.0.1", "s9") is None  # the window slid on


def test_a_refused_question_is_not_counted() -> None:
    clock = Clock()
    limits = limiter(clock, minute=1, session=99)
    assert limits.check("a", "s") is None
    for _ in range(5):
        assert limits.check("a", "s") is not None
    clock.now += MINUTE_S
    assert limits.check("a", "s") is None


def test_a_session_has_its_own_limit_and_an_address_its_daily_one() -> None:
    clock = Clock()
    limits = limiter(clock, minute=99, day=4, session=2)
    assert limits.check("a", "s1") is None and limits.check("a", "s1") is None
    refused = limits.check("a", "s1")
    assert refused is not None and refused.message_key == "limits.session_minute"
    assert limits.check("a", "s2") is None and limits.check("a", "s3") is None
    refused = limits.check("a", "s4")
    assert refused is not None and refused.message_key == "limits.address_day"
    clock.now += DAY_S
    assert limits.check("a", "s4") is None


def test_addresses_are_kept_only_as_salted_hashes_and_idle_ones_are_forgotten() -> None:
    clock = Clock()
    limits = limiter(clock)
    limits.check("192.0.2.7", "s")
    key = limits.address_key("192.0.2.7")
    assert len(key) == 16 and "192.0.2.7" not in key
    other = RateLimiter(Limits(3, 5, 2), clock=clock, salt=b"another-salt")
    assert other.address_key("192.0.2.7") != key
    assert len(limits) == 3
    clock.now += DAY_S + 1
    limits.check("198.51.100.1", "t")  # another visitor's question sweeps the idle windows away
    assert len(limits) == 3  # only the new visitor's three
    assert limits.check("192.0.2.7", "s") is None


def test_visitors_who_never_come_back_leave_nothing_behind() -> None:
    """The audit of 2 Dec: 1,000 visitors, one question each, all long gone, and 3,000 windows
    still held, for as long as the process lived."""
    clock = Clock()
    limits = limiter(clock, minute=99, day=99, session=99)
    for n in range(1000):
        assert limits.check(f"192.0.2.{n}", f"session-{n}") is None
    assert len(limits) == 3000
    clock.now += DAY_S + 1
    assert limits.check("198.51.100.1", "new") is None  # one question from anyone
    assert len(limits) == 3


def test_a_sweep_keeps_every_window_that_still_counts() -> None:
    clock = Clock()
    limits = limiter(clock, minute=2, day=3, session=99)
    assert limits.check("busy", "s1") is None and limits.check("busy", "s1") is None
    clock.now += MINUTE_S + 1  # the minute windows are over, the day window is not
    assert limits.check("other", "s2") is None  # sweeps
    # busy: its day window with two questions is kept, its minute and session windows are gone
    assert len(limits) == 1 + 3
    assert limits.check("busy", "s3") is None  # the third question of its day
    refused = limits.check("busy", "s4")
    assert refused is not None and refused.message_key == "limits.address_day"
    # The first of the three leaves the day window first: retry when it has.
    assert refused.retry_after_s == DAY_S - (MINUTE_S + 1) + 1


def test_a_sweep_runs_at_most_once_a_minute_and_a_refusal_is_as_before() -> None:
    clock = Clock()
    limits = limiter(clock, minute=1, day=99, session=99)
    assert limits.check("a", "s") is None
    clock.now += 30
    refused = limits.check("a", "s")  # inside the minute: no sweep has run, and none is needed
    assert refused is not None and refused.retry_after_s == 31
    clock.now += 31
    assert limits.check("a", "s") is None
    assert len(limits) == 3


def test_new_sessions_from_one_address_do_not_pile_up() -> None:
    """Every question may carry a new session ID, so the session windows are the ones a
    visitor can multiply. They live one minute past their last question."""
    clock = Clock()
    limits = limiter(clock, minute=99, day=10_000, session=99)
    for n in range(500):
        clock.now += 1
        assert limits.check("one-address", f"fresh-{n}") is None
    # Two address windows, and the session windows of the last minute and of the stretch since
    # the last sweep: never the 500 that were made.
    assert len(limits) <= 2 + 2 * MINUTE_S


def test_the_limits_come_from_config_and_must_be_above_zero_or_null() -> None:
    config: dict[str, dict[str, object]] = {
        "rate_limits": {"per_ip_per_minute": 6, "per_ip_per_day": 100, "per_session_per_minute": 4}
    }
    assert Limits.from_config(config) == Limits(6, 100, 4)
    config["rate_limits"]["per_ip_per_minute"] = None
    assert Limits.from_config(config) == Limits(None, 100, 4)
    for typo in (0, -1, True, "6", 6.5):
        config["rate_limits"]["per_ip_per_day"] = typo
        with pytest.raises(ValueError, match="above 0, or null"):
            Limits.from_config(config)
    del config["rate_limits"]["per_ip_per_day"]
    with pytest.raises(ValueError, match="missing"):
        Limits.from_config(config)


def test_the_committed_config_has_no_limit_that_can_hinder_a_question() -> None:
    # The lead, 9 Dec (via Brain): the prototype goes to the society with the limits off.
    assert Limits.from_config() == Limits(None, None, None)


def test_reports_keep_limits_of_their_own_when_the_questions_have_none() -> None:
    # Brain, 9 Dec: a report is a write route, so it stays limited.
    assert Limits.from_config(section=REPORTS) == Limits(6, 100, 4)
    config = {REPORTS: {"per_ip_per_minute": 6, "per_ip_per_day": 0, "per_session_per_minute": 4}}
    with pytest.raises(ValueError, match=r"report_limits\.per_ip_per_day"):
        Limits.from_config(config, section=REPORTS)


def test_with_every_limit_off_no_question_is_refused_or_kept() -> None:
    clock = Clock()
    limits = RateLimiter(Limits(None, None, None), clock=clock, salt=b"invented-salt")
    assert all(limits.check("10.0.0.1", "s1") is None for _ in range(1000))
    assert len(limits) == 0  # nothing is counted, so nothing is kept


def test_a_limit_that_is_off_leaves_the_others_as_they_were() -> None:
    clock = Clock()
    limits = RateLimiter(Limits(None, 4, 2), clock=clock, salt=b"invented-salt")
    assert limits.check("a", "s1") is None and limits.check("a", "s1") is None
    refused = limits.check("a", "s1")
    assert refused is not None and refused.message_key == "limits.session_minute"
    assert limits.check("a", "s2") is None and limits.check("a", "s3") is None
    refused = limits.check("a", "s4")
    assert refused is not None and refused.message_key == "limits.address_day"
    assert len(limits) == 4  # the day window and three session windows; no minute window
