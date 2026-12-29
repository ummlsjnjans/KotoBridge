"""Translate with previous lines as context: one line per block per batch, so context is always ready."""
from __future__ import annotations

from kotobridge.placeholders import PROTECTED_RE
from kotobridge.vn_format import BLOCK, entry_speaker, format_src, pick_glossary
from kotobridge.vn_text import translate_line


def speaker_names(entries, translator, glossary) -> dict[str, str]:
    """English for speaker names the user has not set, so the context reads like the training data."""
    unknown = list(dict.fromkeys(
        name for name in (entry_speaker(entry)[0] for entry in entries) if name and name not in glossary))
    names = {}
    for start in range(0, len(unknown), translator.batch_size):
        group = unknown[start:start + translator.batch_size]
        for name, english in zip(group, translator.translate_many(group, "JA", "EN-US")):
            names[name] = (english or name).strip().rstrip(".")
    return {**names, **glossary}


def previous_lines(entries, index, names) -> list[str]:
    lines, look = [], index - 1
    while look >= 0 and len(lines) < 5 and entries[look].file == entries[index].file and index - look <= 12:
        other = entries[look]
        if other.target.strip() and other.context.split(" · ", 1)[0] != "Name":
            speaker, _, _ = entry_speaker(other)
            text = " ".join(PROTECTED_RE.sub("", other.target).split())
            if speaker:
                text = f"{names.get(speaker, speaker)}: {text.removeprefix(names.get(speaker, speaker) + ': ')}"
            lines.append(text)
        look -= 1
    return lines[::-1]


def blocks(entries, wanted: list[int]) -> list[list[int]]:
    out: list[list[int]] = []
    for index in wanted:
        if not out or len(out[-1]) >= BLOCK or entries[out[-1][-1]].file != entries[index].file:
            out.append([])
        out[-1].append(index)
    return out


def translate_scenes(entries, wanted, translator, glossary, source_language, target_language, cancel, finish, beam=0):
    """Call finish(index, translation_or_None) for every wanted line, in context order within each block."""
    names = speaker_names(entries, translator, glossary)
    waiting = blocks(entries, wanted)
    active: list[list[int]] = []
    while (waiting or active) and not cancel.is_set():
        while waiting and len(active) < translator.batch_size:
            active.append(waiting.pop(0)[::-1])
        step = [block.pop() for block in active]
        active = [block for block in active if block]
        jobs, pieces = [], {}
        for index in step:
            entry = entries[index]
            speaker, body, tag = entry_speaker(entry)
            context = previous_lines(entries, index, names)
            name = names.get(speaker, speaker) if speaker else None

            def build(text, speaker=speaker, name=name, context=context):
                return format_src(text, name, context, pick_glossary(text, speaker, glossary))

            def collect(text, build=build):
                pieces[build(text)] = None
                return text

            translate_line(body, target_language, collect, quotes=False)
            jobs.append((index, body, tag, build))
        results = dict(zip(pieces, translator.translate_many(
            list(pieces), source_language, target_language, glossary=glossary, beam=beam)))
        for index, body, tag, build in jobs:
            def lookup(text, build=build):
                result = results[build(text)]
                if result is None:
                    raise ValueError("empty or cut-off translation")
                return result

            try:
                finish(index, tag + translate_line(body, target_language, lookup, quotes=False))
            except ValueError:
                finish(index, None)
