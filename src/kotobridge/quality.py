"""Automatic checks that catch likely bad translations, and Japanese sound effects."""
from __future__ import annotations

import re
import unicodedata

from kotobridge.placeholders import PROTECTED_RE
from kotobridge.segments import readable, strip_ruby
from kotobridge.terms_match import mentions

_JAPANESE = re.compile(r"[\u3041-\u30fa\u4e00-\u9fff]")
_LOOP = re.compile(r"\b(\w+(?:\s+\w+){0,3}?)(?:\W+\1\b){3,}", re.IGNORECASE)

SOUND_EFFECTS = {
    "どきどき": "*ba-dump ba-dump*", "どきっ": "*ba-dump*", "どくん": "*thump*", "ばたん": "*slam*",
    "ばたーん": "*SLAM*", "がちゃ": "*click*", "がちゃり": "*clack*", "こんこん": "*knock knock*",
    "とんとん": "*tap tap*", "ざーざー": "*shhhhh*", "ぴんぽーん": "*ding-dong*", "きーんこーんかーんこーん": "*ding dong dang dong*",
    "ごくり": "*gulp*", "ごくん": "*gulp*", "じー": "*staaare*", "ぱちぱち": "*clap clap*", "がたん": "*clunk*",
    "がたがた": "*rattle rattle*", "どん": "*thud*", "どーん": "*BOOM*", "ばん": "*bang*", "ざわざわ": "*murmur murmur*",
    "ちゅんちゅん": "*chirp chirp*", "にゃー": "Meow.", "わん": "Woof!", "ぐー": "*grrrowl*", "すーすー": "*zzz*",
    "ぽたぽた": "*drip drip*", "さらさら": "*rustle*", "きらきら": "*sparkle*", "はぁはぁ": "*pant pant*",
}


def sound_effect(text: str) -> str | None:
    """English for a line that is only a known sound effect, else None."""
    core = unicodedata.normalize("NFKC", text).strip()
    trimmed = core.rstrip("!?。.…~〜ー、 ")
    hiragana = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in trimmed)
    # try with the long mark kept (どーん) before trimming it (どんー)
    keep = core.rstrip("!?。.…~〜、 ")
    keep = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in keep)
    return SOUND_EFFECTS.get(keep) or SOUND_EFFECTS.get(hiragana)


def check(source: str, target: str, glossary: dict[str, str] | None = None, target_language: str = "EN-US") -> list[str]:
    """Return the reasons a translation looks wrong. An empty list is not proof that it is right."""
    if not target.strip():
        return []
    problems = []
    english = target_language.upper().startswith("EN")
    source = strip_ruby(source)
    source_tags, target_tags = PROTECTED_RE.findall(source), PROTECTED_RE.findall(target)
    if sorted(source_tags) != sorted(target_tags):
        problems.append("game tags differ")
    plain_source = unicodedata.normalize("NFKC", PROTECTED_RE.sub("", readable(source)))
    plain_target = unicodedata.normalize("NFKC", PROTECTED_RE.sub("", readable(target)))
    if english and _JAPANESE.search(plain_target):
        problems.append("Japanese left in the translation")
    words = sum(c.isalnum() for c in plain_source)
    if _LOOP.search(plain_target):
        problems.append("repeats itself")
    if english and words >= 12 and len(plain_target) < words * 0.8:
        problems.append("much too short")
    if len(plain_target) > max(60, words * 7):
        problems.append("much too long")
    if sorted(re.findall(r"\d+", plain_source)) != sorted(re.findall(r"\d+", plain_target.replace(",", ""))):
        if re.search(r"\d", plain_source):
            problems.append("numbers differ")
    if plain_source.rstrip(" 」』)\"").endswith("?") and "?" not in plain_target:
        problems.append("question lost")
    for term, replacement in (glossary or {}).items():
        if mentions(term, source) and replacement.casefold() not in target.casefold():
            problems.append(f"name/term missing: {replacement}")
    return problems
