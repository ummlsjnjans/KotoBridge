"""When does a glossary term really occur? A one-kanji name such as 百 is also an ordinary word."""
from __future__ import annotations

import re

_HONORIFIC = r"(?:さん|ちゃん|くん|君|様|先輩|せんぱい|先生)"


def mentions(term: str, text: str) -> bool:
    if len(term) != 1:
        return term in text
    return re.search(re.escape(term) + _HONORIFIC, text) is not None
