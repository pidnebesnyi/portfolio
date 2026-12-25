"""One place that takes credentials out of whatever a test run publishes.

`redact()` replaces every registered secret and anything shaped like a JWT. Secrets are registered
where the framework already knows them (the settings, and every value the HTTP client masks), so a
test does not have to remember anything. It is applied to:

- the failure report pytest prints (tests/conftest.py),
- everything Allure writes: results, steps, parameters and text attachments (mask_allure_writes),
- Playwright traces of failed tests (tests/utils/allure_evidence.py).
"""

import functools
import re
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import attr
from allure_commons.logger import AllureFileLogger

MASK = "***"
# Shorter values occur in ordinary text, and no real credential of this suite is that short.
MIN_SECRET_LENGTH = 8
# The dots also cover a token pytest shortened with "..." in the middle.
_JWT = re.compile(r"eyJ[\w-]{2,}\.[\w.-]*")

# pytest shortens a long value to its two ends around this; an end this long is worth hiding.
_CUT = "..."
MIN_FRAGMENT_LENGTH = 4

_secrets: set[str] = set()


def register(value: object) -> None:
    if isinstance(value, str) and len(value) >= MIN_SECRET_LENGTH:
        _secrets.add(value)


def register_url_password(url: str) -> None:
    register(urlsplit(url).password)


def _redact_ends(text: str, secret: str) -> str:
    """Mask the start of `secret` left before a cut and its end left after one."""
    parts = text.split(_CUT)
    lengths = range(len(secret) - 1, MIN_FRAGMENT_LENGTH - 1, -1)
    for index in range(len(parts) - 1):
        before, after = parts[index], parts[index + 1]
        if start := next((n for n in lengths if before.endswith(secret[:n])), 0):
            parts[index] = before[:-start] + MASK
        if end := next((n for n in lengths if after.startswith(secret[-n:])), 0):
            parts[index + 1] = MASK + after[end:]
    return _CUT.join(parts)


def redact(text: str) -> str:
    # Tokens first: the fragment search below would eat the "eyJ" a shortened one is known by.
    text = _JWT.sub(MASK, text)
    # Longest first: a secret that contains another one is replaced whole.
    for secret in sorted(_secrets, key=len, reverse=True):
        text = text.replace(secret, MASK)
        if _CUT in text:
            text = _redact_ends(text, secret)
    return text


def _redact_bytes(data: bytes) -> bytes:
    """Text is redacted; binary content (pictures, video, fonts) is returned as it is."""
    try:
        return redact(data.decode()).encode()
    except UnicodeDecodeError:
        return data


def redact_zip(path: Path) -> None:
    """Rewrite a Playwright trace with its text entries redacted; the viewer still opens it."""
    with zipfile.ZipFile(path) as archive:
        entries = [(info, archive.read(info)) for info in archive.infolist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for info, data in entries:
            archive.writestr(info.filename, _redact_bytes(data))


def _redact_model(node: Any) -> Any:
    """Redact every string of an Allure result or container, in place where it can be."""
    if isinstance(node, str):
        return redact(node)
    if isinstance(node, list):
        return [_redact_model(item) for item in node]
    if attr.has(type(node)):
        for field in attr.fields(type(node)):
            setattr(node, field.name, _redact_model(getattr(node, field.name)))
    return node


def mask_allure_writes() -> None:
    """Wrap the hooks through which Allure's file logger writes everything. Must run before
    allure-pytest creates its logger, so call it when conftest is imported. Idempotent."""
    if getattr(AllureFileLogger, "_redacting", False):
        return
    for name, clean in (
        ("report_result", _redact_model),
        ("report_container", _redact_model),
        ("report_attached_data", lambda b: redact(b) if isinstance(b, str) else _redact_bytes(b)),
    ):
        original = getattr(AllureFileLogger, name)

        # functools.wraps keeps pluggy's hook marker and the argument names it reads.
        @functools.wraps(original)
        def wrapper(self: Any, first: Any, *rest: Any, _call=original, _clean=clean) -> None:
            _call(self, _clean(first), *rest)

        setattr(AllureFileLogger, name, wrapper)
    AllureFileLogger._redacting = True
