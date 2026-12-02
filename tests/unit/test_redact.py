"""`vedic.core.text.redact_contacts` (D-67, #229): a visitor's e-mail addresses and phone numbers
become fixed markers before the question is stored or read, and a mantra reference never does.
Invented text only: invented addresses, numbers and questions."""

from __future__ import annotations

import pytest

from vedic.core.text import EMAIL_MARK, PHONE_MARK, redact_contacts


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("My email is test.user@example.com, remember it.", "My email is [e-mail], remember it."),
        ("write to a.b+c@mail.example.org", "write to [e-mail]"),
        ("मेरा ईमेल test.user@example.com है", "मेरा ईमेल [e-mail] है"),
    ],
)
def test_an_email_address_becomes_the_marker(typed: str, expected: str) -> None:
    assert redact_contacts(typed) == expected


@pytest.mark.parametrize(
    "phone",
    [
        "00000 00000",
        "0000000000",
        "+91 98765 43210",
        "022-1234-5678",
        "98765-43210",
        "९८७६५ ४३२१०",  # Devanagari digits
        "०९८७६ ५४३२१",  # a Devanagari leading zero
        "022 2345 6789",  # a leading 0 with 11 digits
    ],
)
@pytest.mark.parametrize(
    "frame",
    [
        "My phone is {}. Tell me a mantra.",
        "मेरा फ़ोन {} है, कोई मन्त्र बताओ।",
        "Mera phone {} hai, koi mantra batao",
        "{}",
    ],
)
def test_a_phone_number_becomes_the_marker(phone: str, frame: str) -> None:
    assert redact_contacts(frame.format(phone)) == frame.format(PHONE_MARK)


@pytest.mark.parametrize(
    "question",
    [
        "What does 10/129/1 say about the beginning?",
        "Explain 1.1.1 and 1.164.46.",
        "What is said in 19/71/1?",
        "१०.१२९.१ का अर्थ क्या है?",
        "Rigveda 10 129 1 ka arth batao",
        "Atharva 20 127 14 and 20-127-14",
        "atharva/15/1/1/1 and atharva 15.1.1.1",
        "Sama 1875 kya kehta hai?",
        "mantras 1 2 3 4 5 6 7 8",
        "mantras 11 12 13 14 of the hymn",
        "RV 10.90.1-16, verses 1 to 16",
        "a 7-digit run 1234567 stays",
        "What do the Vedas say about fire?",
        # D on #230: ranges of 4-digit verse numbers, a year range and a date stay whole.
        "Samaveda 1107-1110 ka arth",
        "सामवेद ११०७-१११० का अर्थ",
        "SV 1107 1108 1109",
        "Was the Rigveda composed 1500-1200 BCE?",
        "between the years 1500 1200",
        "asked on 01-12-2026",
        "a bare local 2345 6789 is left, the price of the rule",
    ],
)
def test_a_reference_or_a_plain_question_comes_back_exactly_as_typed(question: str) -> None:
    assert redact_contacts(question) == question


@pytest.mark.parametrize(
    "phone",
    [
        "+91 98 76 54 32 10",  # five groups after the code (#229)
        "+91-98-76-54-32-10",
        "+1 222 333 44 55 66",  # six groups in all, the code of one digit
        "+1 415 555 0100",  # a one-digit code was missed before #229's fix
        "+७ ९८७ ६५४ ३२ १०",  # Devanagari digits, a one-digit code
        "+९१ ९८ ७६ ५४ ३२ १०",  # Devanagari digits
    ],
)
def test_a_phone_after_a_plus_is_redacted_whole_up_to_six_groups(phone: str) -> None:
    assert redact_contacts(f"call {phone} today") == "call [phone] today"


def test_a_seventh_group_after_a_plus_is_left_as_typed() -> None:
    # Six groups is the cap, so no run of numbers is taken whole by a stray "+".
    assert redact_contacts("+1 22 33 44 55 66 77") == "[phone] 77"


@pytest.mark.parametrize(
    "question",
    [
        "mantras 11 12 13 14 15 16 of the hymn",
        "verses 10+11 12 13 14 15 16",  # a "+" after a digit starts no phone
        "verses 10 + 11 12 13 14 15 16",  # a "+" before a space starts no phone
    ],
)
def test_many_short_groups_without_a_leading_plus_stay_as_typed(question: str) -> None:
    assert redact_contacts(question) == question


@pytest.mark.parametrize(
    "serials",
    [
        "10001-10010",  # a range
        "10501 10502",  # two in a row
        "10001 10002 10003",  # three
        "10100 10200 10300 10400",  # four, the most one match holds
        "10552-10552",  # one serial twice
        "१०००१-१००१०",  # Devanagari digits
        "१०५०१ १०५०२",
    ],
)
@pytest.mark.parametrize(
    "frame",
    ["Rigveda serials {} ka arth", "ऋग्वेद क्रमांक {} का अर्थ", "{}"],
)
def test_a_run_of_five_digit_rigveda_serial_numbers_stays_whole(serials: str, frame: str) -> None:
    """Until 2 Dec such a run became [phone] (#229, X's probe): ten digits with a group of
    five. Only the Rigveda's last serial numbers have five digits, and they all begin with 10."""
    assert redact_contacts(frame.format(serials)) == frame.format(serials)


@pytest.mark.parametrize(
    "phone",
    [
        "98765-43210",  # a mobile in two halves: not serial numbers
        "10010-10001",  # falling: no range of serials runs backwards
        "10001 98765",  # only the first half is a serial number
        "98765 10001",
        "10001-11000",  # the second is past any five-digit serial
        "11000 11001",
        "+10001 10010",  # a plus is a phone, whatever follows
        "+91 10001 10002",
        "010001 10002",  # a leading 0 makes the first group six digits
        "100011 10002",
        "९८७६५-४३२१०",  # Devanagari digits
        "१००१०-१०००१",
    ],
)
@pytest.mark.parametrize("frame", ["call {} today", "मेरा फ़ोन {} है", "{}"])
def test_what_only_looks_like_serial_numbers_is_still_a_phone(phone: str, frame: str) -> None:
    assert redact_contacts(frame.format(phone)) == frame.format(PHONE_MARK)


def test_only_the_matches_change_with_no_normalising_and_no_spacing() -> None:
    # Two spaces, a trailing space and a decomposed character stay exactly as they were.
    typed = "Agni  and Soma: call 98765 43210 now  é "
    assert redact_contacts(typed) == "Agni  and Soma: call [phone] now  é "


def test_a_reference_next_to_a_phone_keeps_the_reference_whole() -> None:
    typed = "Rigveda 10 129 1, mera number 98765 43210 hai"
    assert redact_contacts(typed) == "Rigveda 10 129 1, mera number [phone] hai"


def test_redacting_twice_gives_the_same_result() -> None:
    typed = "Email test.user@example.com, phone +91 98765 43210, verse 10/129/1."
    once = redact_contacts(typed)
    assert once == "Email [e-mail], phone [phone], verse 10/129/1."
    assert redact_contacts(once) == once
    assert "@" not in EMAIL_MARK and not any(c.isdigit() for c in EMAIL_MARK + PHONE_MARK)
