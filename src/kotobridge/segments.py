"""Game script blocks: drop furigana, keep control codes exactly, and translate one message at a time."""
from __future__ import annotations

import re

from kotobridge.placeholders import PROTECTED_RE

# Malie ruby: \a\1 base <newline> reading \0 - English needs only the base text
_RUBY = re.compile(r"\\a\\1([^\\\r\n]*)\r?\n[^\\\r\n]*\\0")
_CODES = r"(?:\\[abftrn0-6]|\r?\n|\[EMPTY(?:_LINE)?\])+"
SPLIT = re.compile(f"({_CODES}|{PROTECTED_RE.pattern})")
_LONG = 120


def strip_ruby(text: str) -> str:
    return _RUBY.sub(r"\1", text)


def split_parts(text: str) -> list[str]:
    """Even positions are words to translate, odd positions are kept byte for byte."""
    parts = SPLIT.split(strip_ruby(text))
    out: list[str] = []
    for index, part in enumerate(parts):
        if index % 2 == 0 and len(part) > _LONG:
            sentences = [s for s in re.split(r"(?<=[。！？])(?![」』）。！？])", part) if s]
            for number, sentence in enumerate(sentences):
                if number:
                    out.append("")
                out.append(sentence)
        else:
            out.append(part)
    return out


def readable(text: str) -> str:
    """For display only: no codes, one message per line."""
    shown = strip_ruby(text).replace("[EMPTY_LINE]", "\n").replace("[EMPTY]", "")
    shown = re.sub(r"(?:\\[abftrn0-6])+", "\n", shown)
    return "\n".join(line.strip() for line in shown.splitlines() if line.strip())
