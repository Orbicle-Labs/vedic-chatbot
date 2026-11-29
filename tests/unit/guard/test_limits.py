"""Rate limits (task D2.4): sliding windows per address and per session, hashed addresses."""

from __future__ import annotations

import pytest

from vedic.guard.limits import DAY_S, MINUTE_S, Limits, RateLimiter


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
    limits.check("198.51.100.1", "t")  # touching other keys does not drop these yet
    assert limits.check("192.0.2.7", "s") is None


def test_the_limits_come_from_config_and_must_be_above_zero() -> None:
    config = {
        "rate_limits": {"per_ip_per_minute": 6, "per_ip_per_day": 100, "per_session_per_minute": 4}
    }
    assert Limits.from_config(config) == Limits(6, 100, 4)
    assert Limits.from_config() == Limits(6, 100, 4)  # config/app.yaml as committed
    config["rate_limits"]["per_ip_per_day"] = 0
    with pytest.raises(ValueError, match="above 0"):
        Limits.from_config(config)
