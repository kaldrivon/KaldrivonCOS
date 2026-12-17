"""Remove secrets from anything that may be logged or shown in a diagnostic report."""
from __future__ import annotations

import re
from typing import Any

_KEYS = re.compile(r"(pass(word)?|secret|token|authorization|api[-_]?key|private[-_]?key|credential|cookie)", re.I)
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{6,}")
_PEM = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S)
MASK = "***"


def text(s: str) -> str:
    return _PEM.sub(MASK, _BEARER.sub(lambda m: f"{m.group(1)} {MASK}", s))


def value(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: (MASK if isinstance(k, str) and _KEYS.search(k) and not k.endswith(("_file", "_env")) else value(x))
                for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [value(x) for x in v]
    if isinstance(v, str):
        return text(v)
    return v
