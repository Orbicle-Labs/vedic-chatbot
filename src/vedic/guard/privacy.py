"""Whether a visitor's e-mail addresses and phone numbers are redacted (D-67, D-71).

D-67 redacted them at intake. The lead reversed it on 4 December (D-71): for the prototype a
contact detail a visitor types is kept as typed, stored with the question for the days of
retention and sent to the model with it. `config/app.yaml` `privacy.redact_contacts` puts the
redaction back for the full deployment without new code. One setting for all four places:

    the API's intake         the question and the session's earlier turns, at /v1/ask
    POST /v1/report          a report's note
    session C's answer path  `Services.redact_contacts`, set by `vedic.api.wiring`
    vedic eval routes        so the measure sees what understand sees in the service

The rule itself is `vedic.core.text.redact_contacts`, unchanged, with its tests.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from vedic.core.config import load_config
from vedic.core.text import redact_contacts


def redact_contacts_on(app: Mapping[str, Any] | None = None) -> bool:
    """config/app.yaml `privacy.redact_contacts`. Off when the key is missing (D-71). Anything
    but a true or false is refused, so a typo never decides what is stored."""
    config = load_config("app") if app is None else app
    value = (config.get("privacy") or {}).get("redact_contacts", False)
    if not isinstance(value, bool):
        raise ValueError("config/app.yaml privacy.redact_contacts must be true or false")
    return value


def kept(text: str, *, redact: bool) -> str:
    """The text as it is stored and passed on: redacted when the setting is on, else as typed."""
    return redact_contacts(text) if redact else text
