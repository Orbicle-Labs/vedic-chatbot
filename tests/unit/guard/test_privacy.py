"""D-71: one setting says whether a visitor's contact details are redacted. Invented text only."""

from __future__ import annotations

import pytest

from vedic.guard import privacy

TYPED = "Write to an.invented@example.test or call 00000 00000: what is a lamp?"


def test_the_prototype_keeps_contact_details_as_typed() -> None:
    # The lead reversed D-67 on 4 Dec (D-71): config/app.yaml says false.
    assert privacy.redact_contacts_on() is False


def test_the_setting_is_read_and_off_when_missing() -> None:
    assert privacy.redact_contacts_on({"privacy": {"redact_contacts": True}}) is True
    assert privacy.redact_contacts_on({"privacy": {"redact_contacts": False}}) is False
    assert privacy.redact_contacts_on({}) is False
    assert privacy.redact_contacts_on({"privacy": None}) is False


@pytest.mark.parametrize("value", ["yes", "false", 1, None])
def test_a_setting_that_is_not_true_or_false_is_refused(value: object) -> None:
    with pytest.raises(ValueError, match="must be true or false"):
        privacy.redact_contacts_on({"privacy": {"redact_contacts": value}})


def test_the_text_is_kept_as_typed_or_redacted_by_d67_s_rule() -> None:
    assert privacy.kept(TYPED, redact=False) == TYPED
    assert privacy.kept(TYPED, redact=True) == "Write to [e-mail] or call [phone]: what is a lamp?"
