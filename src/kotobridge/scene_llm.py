"""Chat models translate a run of consecutive lines in one request, so they can follow the scene."""
from __future__ import annotations

import re

from kotobridge.segments import readable
from kotobridge.terms_match import mentions
from kotobridge.vn_format import entry_speaker
from kotobridge.vn_scenes import previous_lines
from kotobridge.vn_text import translate_line

SCENE = 20  # messages per request
_NUMBERED = re.compile(r"^\s*(\d+)\s*[.):|]\s*(.+?)\s*$", re.M)


def system_prompt(target: str, speakers, characters, glossary, text: str, notes: str) -> str:
    lines = [f"You are a professional visual novel translator from Japanese into natural {target}.",
             "Translate meaning, tone and each character's voice, not word by word. Keep honorifics.",
             "Use context to get the subject and pronouns right. Keep every number; one output line per input line."]
    cast = []
    for japanese, sex in characters.items():
        if japanese in speakers or mentions(japanese, text):
            cast.append(f"{japanese} = {glossary.get(japanese, japanese)} ({sex})")
    if cast:
        lines.append("Characters: " + "; ".join(cast))
    terms = [f"{k}={v}" for k, v in glossary.items() if mentions(k, text) and k not in characters]
    if terms:
        lines.append("Always use: " + ", ".join(terms))
    if notes.strip():
        lines.append(notes.strip())
    lines.append("Reply only with the numbered translations, like '1. ...'. Do not repeat the speaker tags.")
    return "\n".join(lines)


def parse(reply: str, count: int) -> dict[int, str]:
    reply = re.sub(r"<think>.*?(</think>|$)", "", reply, flags=re.S)
    found: dict[int, str] = {}
    for number, text in _NUMBERED.findall(reply):
        index = int(number) - 1
        if 0 <= index < count:
            found.setdefault(index, re.sub(r"^\[[^\]]{1,30}\]\s*", "", text))
    if count == 1 and not found and reply.strip():
        found[0] = reply.strip().splitlines()[-1]
    return found


def _ask(translator, items, before, characters, glossary, target, notes) -> dict[int, str]:
    """items are (speaker_ja, speaker_shown, japanese)."""
    text = "\n".join(japanese for _, _, japanese in items)
    system = system_prompt(target, {speaker for speaker, _, _ in items}, characters, glossary, text, notes)
    body = "\n".join(f"{n}. " + (f"[{shown}] " if shown else "") + japanese
                     for n, (_, shown, japanese) in enumerate(items, 1))
    user = (("Already translated, for context:\n" + "\n".join(before) + "\n\n") if before else "") + body
    return parse(translator.chat(system, user, 64 + 2 * len(text) + 12 * len(items)), len(items))


def translate_chat(entries, wanted, translator, glossary, characters, target_language, notes, cancel, finish):
    """Call finish(index, translation_or_None) for every wanted entry."""
    target = "English" if target_language.upper().startswith("EN") else target_language
    group: list[tuple[int, str, str, list[tuple]]] = []  # index, body, tag, messages

    def flush():
        items = list(dict.fromkeys(item for _, _, _, messages in group for item in messages))
        results: dict[tuple, str] = {}
        if items:
            before = previous_lines(entries, group[0][0], glossary)
            for size in (len(items), 6, 1):  # ask again, in smaller groups, for anything skipped
                left = [item for item in items if item not in results]
                for start in range(0, len(left), size or 1):
                    part = left[start:start + size]
                    for position, english in _ask(
                            translator, part, before, characters, glossary, target, notes).items():
                        results[part[position]] = english
                if len(results) == len(items):
                    break
        for index, body, tag, messages in group:
            lookup = {item[2]: results.get(item) for item in messages}

            def one(text, lookup=lookup):
                if lookup.get(text.strip()) is None:
                    raise ValueError("missing from the reply")
                return lookup[text.strip()]

            try:
                finish(index, tag + translate_line(body, target_language, one, quotes=False))
            except ValueError:
                finish(index, None)
        group.clear()

    size = 0
    for index in wanted:
        if cancel.is_set():
            break
        entry = entries[index]
        speaker, body, tag = entry_speaker(entry)
        shown = glossary.get(speaker, speaker) if speaker else None
        messages: list[tuple] = []

        def collect(text, speaker=speaker, shown=shown, messages=messages):
            messages.append((speaker, shown, text.strip()))
            return text

        translate_line(body, target_language, collect, quotes=False)
        if group and (size + len(messages) > SCENE or entries[group[-1][0]].file != entry.file):
            flush()
            size = 0
        group.append((index, body, tag, messages))
        size += len(messages)
    if group and not cancel.is_set():
        flush()
