import re
from typing import Dict, Tuple

PHONE_RE = re.compile(r"(?:\+?91[\s\-]?|0)?[6-9]\d{9}\b")
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b")


def redact_pii(text: str, known_address: str = "") -> Tuple[str, Dict[str, str]]:
    mapping: Dict[str, str] = {}
    redacted = text

    if known_address and len(known_address.strip()) > 6:
        placeholder = "[CUSTOMER_ADDRESS]"
        if known_address in redacted:
            mapping[placeholder] = known_address
            redacted = redacted.replace(known_address, placeholder)

    for idx, match in enumerate(PHONE_RE.findall(redacted), start=1):
        ph = f"[PHONE_{idx}]"
        mapping[ph] = match
        redacted = redacted.replace(match, ph, 1)

    for idx, match in enumerate(EMAIL_RE.findall(redacted), start=1):
        ph = f"[EMAIL_{idx}]"
        mapping[ph] = match
        redacted = redacted.replace(match, ph, 1)

    return redacted, mapping