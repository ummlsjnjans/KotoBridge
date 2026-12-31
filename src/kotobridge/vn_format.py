"""The input format of the VN-VoxNexus fine-tune (VoxNexus_VN notebook). Training and inference must match."""
from __future__ import annotations

import re

from kotobridge.terms_match import mentions

SPEAKER = re.compile(r'^\s*(?:\[([^\]]{1,30})\][:：]\s*|【([^】]{1,20})】\s*|([^「『\s:：]{1,12})(?=[「『]))(.*)$', re.S)
BLOCK = 200  # lines per block: blocks are translated side by side, context is kept inside each


def format_src(japanese: str, speaker=None, context=None, glossary=None) -> str:
    japanese = " ".join(japanese.split())
    if not (speaker or context or glossary):
        return f"JA: {japanese}"
    terms = ",".join(f"{k}={v}" for k, v in (glossary or {}).items())
    previous = " / ".join((context or [])[-5:])
    return f"SPK:{speaker or ''} | CTX:{previous} | G:{terms} || JA:{japanese}"


def pick_glossary(japanese: str, speaker_ja: str | None, glossary: dict[str, str], limit: int = 8):
    haystack = japanese + " " + (speaker_ja or "")
    hits = {k: v for k, v in glossary.items() if k == speaker_ja or mentions(k, haystack)}
    return dict(sorted(hits.items(), key=lambda kv: -len(kv[0]))[:limit])


def split_speaker(line: str) -> tuple[str | None, str]:
    match = SPEAKER.match(line)
    if not match:
        return None, line.strip()
    return (match[1] or match[2] or match[3]).strip(), match[4].strip()


def entry_speaker(entry) -> tuple[str | None, str, str]:
    """(Japanese speaker, line without speaker tag, the tag that was removed)."""
    if "Speaker: " in entry.context:
        name = entry.context.split("Speaker: ", 1)[1].split(" · ", 1)[0].split(" / ")[0].strip()
        return name, entry.source, ""
    speaker, body = split_speaker(entry.source)
    if speaker and body and entry.source.endswith(body):
        return speaker, body, entry.source[: -len(body)]
    return None, entry.source, ""
