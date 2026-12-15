"""Redact secrets from messages that SDK/adapter/pip code produced, before anything is written.

Only free-text diagnostic fields are redacted. Response bodies (the evidence used to reproduce a
finding) are never altered.
"""
from __future__ import annotations

import re

PATTERNS = [
    (re.compile(r"(?i)(authorization\s*[:=]\s*)(bearer|basic|token)?\s*[^\s'\",]+"), r"\1\2 [REDACTED]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer [REDACTED]"),
    (re.compile(r"\b(sk|pk|rk)_(live|test)_[A-Za-z0-9]{8,}"), r"\1_\2_[REDACTED]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"), "gh*_[REDACTED]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AKIA[REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "[REDACTED_JWT]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"(?i)\b(password|passwd|secret|api[_-]?key|token)(\s*[:=]\s*)['\"]?[^\s'\",&]+"), r"\1\2[REDACTED]"),
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)([^:/\s@]+):([^@\s/]+)@"), r"\1\2:[REDACTED]@"),
]
FIELDS = {"message", "traceback", "stderr", "error"}


def redact(text: str) -> str:
    for pattern, repl in PATTERNS:
        text = pattern.sub(repl, text)
    return text


def redact_messages(node) -> None:
    """In place: redact string values under diagnostic keys anywhere in the results tree."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k in FIELDS and isinstance(v, str):
                node[k] = redact(v)
            elif k != "body" and k != "reduced":
                redact_messages(v)
    elif isinstance(node, list):
        for v in node:
            redact_messages(v)
