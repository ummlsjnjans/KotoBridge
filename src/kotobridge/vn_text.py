"""Visual-novel line handling for local models: keep quotes and game tags away from the model."""
from __future__ import annotations

import re
from typing import Callable

from kotobridge.placeholders import PROTECTED_RE
from kotobridge.quality import sound_effect

_QUOTES = {("「", "」"): ("“", "”"), ("『", "』"): ("‘", "’"), ("（", "）"): ("(", ")")}
_PUNCTUATION = str.maketrans({"…": "...", "‥": "..", "！": "!", "？": "?", "。": ".", "、": ",", "　": " ",
                              "～": "~", "―": "—"})
_TAGS = re.compile(f"({PROTECTED_RE.pattern})")


def translate_line(text: str, target_language: str, translate: Callable[[str], str], quotes: bool = True) -> str:
    """Translate the words in a line; tags, wrapping quotes and punctuation-only pieces are handled here."""
    parts = _TAGS.split(text)
    return "".join(part if index % 2 else _piece(part, target_language, translate, quotes) for index, part in enumerate(parts))


def _piece(text: str, target_language: str, translate: Callable[[str], str], quotes: bool) -> str:
    core = text.strip()
    if not core:
        return text
    head, tail = text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]
    english = target_language.upper().startswith("EN")
    opening = closing = ""
    for (left, right), (new_left, new_right) in (_QUOTES.items() if quotes else ()):
        starts, ends = core.startswith(left), core.endswith(right)
        # only strip a quote that wraps the piece (or was split from its partner by a tag)
        if starts and core.count(left) == 1 and (ends or right not in core):
            opening, core = new_left if english else left, core[1:]
        if ends and core.count(right) == 1 and left not in core:
            closing, core = new_right if english else right, core[:-1]
    if not any(char.isalnum() for char in core):
        core = core.translate(_PUNCTUATION) if english else core
    elif english and sound_effect(core):
        core = sound_effect(core)
    else:
        core = translate(core)
    return f"{head}{opening}{core}{closing}{tail}"
