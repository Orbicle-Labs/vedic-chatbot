"""uvicorn's access log, with the visitor's address hashed (task D3.4, ARCHITECTURE 11).

uvicorn writes one access line per request, and its first value is the client's address and
port. Behind Caddy with forwarded headers that is the visitor's address, which no log may hold.
The filter puts a salted hash of the address in its place and leaves the rest of the line.
The port is dropped first, so one visitor's requests share one hash within a process. The salt
is made when the process starts, so the hash cannot be turned back into the address.
"""

from __future__ import annotations

import hashlib
import logging
import secrets

ACCESS_LOGGER = "uvicorn.access"
_SALT = secrets.token_bytes(16)


def hashed(address: str) -> str:
    host, _, port = address.rpartition(":")
    if not host or not port.isdigit():
        host = address
    return "addr-" + hashlib.sha256(_SALT + host.encode("utf-8")).hexdigest()[:12]


class HashedAddress(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and args:
            record.args = (hashed(str(args[0])), *args[1:])
        return True


def install(name: str = ACCESS_LOGGER) -> None:
    """Add the filter once. uvicorn's own logging setup keeps a logger's filters."""
    logger = logging.getLogger(name)
    if not any(isinstance(f, HashedAddress) for f in logger.filters):
        logger.addFilter(HashedAddress())
