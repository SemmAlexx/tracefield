"""A transparent candidate-pattern contract. Never verifies an issued identity."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from pathlib import Path

from . import readers

RULES = [
    {
        "id": "email",
        "label": "Email pattern",
        "description": "ASCII email-shaped text; deliverability and ownership are not verified.",
    },
    {
        "id": "pan",
        "label": "PAN-shaped text",
        "description": "Five uppercase letters, four digits, one uppercase letter. No issued PAN verification.",
    },
    {
        "id": "aadhaar",
        "label": "Labelled 12-digit ID",
        "description": "Twelve digits in an aadhaar/aadhar-labelled field. Not an Aadhaar verification or checksum assertion.",
    },
    {
        "id": "phone",
        "label": "Labelled phone pattern",
        "description": "7–15 digits in a phone/mobile/telephone-labelled field. No country or ownership verification.",
    },
]
CONTRACT = {
    "version": "tracefield-patterns-1",
    "rules": RULES,
    "adapterVersion": "flat-cells-1",
    "mask": "entire matched value",
    "aadhaarContext": ["aadhaar", "aadhar"],
}
RULE_HASH = hashlib.sha256(
    Path(__file__).read_bytes() + Path(readers.__file__).read_bytes()
).hexdigest()
EMAIL = re.compile(
    r"(?<![\w.+-])[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?\.[A-Za-z]{2,24}(?![\w.-])"
)
PAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{5}[0-9]{4}[A-Z](?![A-Za-z0-9])")
TWELVE = re.compile(r"(?<![0-9])(?:[0-9]{4}[ -]?){2}[0-9]{4}(?![0-9])")
PHONE = re.compile(r"(?<![0-9])\+?[0-9][0-9 ()-]{5,25}[0-9](?![0-9])")


def observations(value: str, field: str):
    """Return rule/span pairs only within bounded input cells."""
    found = [("email", m.start(), m.end()) for m in EMAIL.finditer(value)]
    found += [("pan", m.start(), m.end()) for m in PAN.finditer(value)]
    context = field.casefold()
    if any(s in context for s in ("aadhaar", "aadhar")):
        found += [("aadhaar", m.start(), m.end()) for m in TWELVE.finditer(value)]
    if any(s in context for s in ("phone", "mobile", "telephone")):
        for m in PHONE.finditer(value):
            if 7 <= sum(c.isdigit() for c in m.group()) <= 15:
                found.append(("phone", m.start(), m.end()))
    return sorted(set(found), key=lambda x: (x[1], x[0]))


def digest(secret: bytes, *values: str) -> str:
    return hmac.new(
        secret,
        json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode(),
        hashlib.sha256,
    ).hexdigest()


def finding(
    secret: bytes,
    source_id: str,
    locator: str,
    field: str,
    value: str,
    rule: str,
    start: int,
    end: int,
):
    identity = digest(secret, source_id, locator, rule, RULE_HASH, value[start:end])
    return {
        "id": "f_" + identity[:32],
        "locator": locator,
        "field": field,
        "rule": rule,
        "masked": "••••••••",
        "matchLength": end - start,
        "start": start,
        "end": end,
    }
