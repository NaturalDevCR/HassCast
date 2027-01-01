"""The server writes in English. This translates it for who reads it."""

import json
import re
from pathlib import Path

CATALOG = (Path(__file__).parent / "static" / "es.json").read_text()
SPANISH = json.loads(CATALOG)
PATTERNS = [
    (re.compile("(.+)".join(map(re.escape, k.split("{}"))), re.S), v)
    for k, v in SPANISH.items()
    if "{}" in k
]


def translate(text, language):
    if not (language or "").lower().startswith("es"):
        return text
    if text in SPANISH:
        return SPANISH[text]
    for pattern, spanish in PATTERNS:
        if found := pattern.fullmatch(text):
            parts = iter(found.groups())
            return re.sub(r"\{\}", lambda _: translate(next(parts), language), spanish)
    return text
