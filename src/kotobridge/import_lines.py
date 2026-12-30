"""Fill a project from a table of already-translated lines, matched by their Japanese."""
from __future__ import annotations

import csv
import re
from pathlib import Path

from kotobridge.segments import SPLIT, strip_ruby


def _key(text: str) -> str:
    return re.sub(r"\s+", "", strip_ruby(text))


def read_table(path: str) -> dict[str, str]:
    """CSV/TSV with 'japanese' and 'english' columns (or the first two columns)."""
    with open(path, encoding="utf-8-sig", newline="") as handle:
        delimiter = "\t" if Path(path).suffix.lower() in (".tsv", ".txt") else ","
        rows = list(csv.reader(handle, delimiter=delimiter, quoting=csv.QUOTE_NONE if delimiter == "\t" else csv.QUOTE_MINIMAL))
    if not rows:
        return {}
    header = [cell.strip().lower() for cell in rows[0]]
    if "japanese" in header and "english" in header:
        j, e, rows = header.index("japanese"), header.index("english"), rows[1:]
    else:
        j, e = 0, 1
    return {_key(r[j]): r[e].strip() for r in rows if len(r) > max(j, e) and r[j].strip() and r[e].strip()}


def fill(entries, known: dict[str, str]) -> int:
    """Translate entries whose every message is known. They count as edited, so nothing overwrites them."""
    filled = 0
    for entry in entries:
        if entry.status == "edited" and entry.target.strip():
            continue
        parts = SPLIT.split(strip_ruby(entry.source))
        words = [i for i in range(0, len(parts), 2) if parts[i].strip()]
        if not words or any(_key(parts[i]) not in known for i in words):
            continue
        for i in words:
            lead = parts[i][: len(parts[i]) - len(parts[i].lstrip())]
            parts[i] = lead + known[_key(parts[i])]
        entry.target, entry.status, filled = "".join(parts), "edited", filled + 1
    return filled
