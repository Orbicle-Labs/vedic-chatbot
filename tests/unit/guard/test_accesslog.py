"""uvicorn's access log holds a hash of the address, never the address (D3.4)."""

from __future__ import annotations

import logging

from vedic.guard import accesslog

FORMAT = '%s - "%s %s HTTP/%s" %d'  # uvicorn's access line


def access_line(client: str) -> logging.LogRecord:
    record = logging.LogRecord(
        accesslog.ACCESS_LOGGER, logging.INFO, __file__, 1, FORMAT,
        (client, "POST", "/v1/ask", "1.1", 200), None,
    )  # fmt: skip
    assert accesslog.HashedAddress().filter(record)
    return record


def test_an_access_line_never_holds_the_address() -> None:
    line = access_line("203.0.113.7:51234").getMessage()
    assert "203.0.113.7" not in line and "51234" not in line
    assert line.startswith("addr-") and line.endswith('"POST /v1/ask HTTP/1.1" 200')


def test_one_visitor_keeps_one_hash_across_ports_and_two_visitors_differ() -> None:
    first = access_line("203.0.113.7:51234").args
    again = access_line("203.0.113.7:60001").args
    other = access_line("198.51.100.2:51234").args
    assert first is not None and again is not None and other is not None
    assert first[0] == again[0] != other[0]
    # IPv6, as uvicorn writes it: the port after the last colon
    assert accesslog.hashed("::1:5000") == accesslog.hashed("::1:5001")
    assert accesslog.hashed("").startswith("addr-")  # no client known


def test_the_api_installs_the_filter_once() -> None:
    from vedic.api import app  # noqa: F401  # importing the app installs it

    accesslog.install()
    filters = logging.getLogger(accesslog.ACCESS_LOGGER).filters
    assert sum(isinstance(f, accesslog.HashedAddress) for f in filters) == 1
