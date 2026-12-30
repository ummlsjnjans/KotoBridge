"""Translate with previous lines as context. Blocks run side by side; inside a block, messages run in story order."""
from __future__ import annotations

from collections import deque

from kotobridge.segments import readable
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


def tagged(text: str, name: str | None) -> str:
    text = " ".join(text.split())
    return f"{name}: {text.removeprefix(name + ': ')}" if name else text


def previous_lines(entries, index, names) -> list[str]:
    lines: list[str] = []
    look = index - 1
    while look >= 0 and len(lines) < 5 and entries[look].file == entries[index].file and index - look <= 12:
        other = entries[look]
        if other.target.strip() and "name" not in other.context.split(" · ", 1)[0].lower():
            speaker = entry_speaker(other)[0]
            name = names.get(speaker, speaker) if speaker else None
            lines = [tagged(line, name) for line in readable(other.target).splitlines()][-5:] + lines
        look -= 1
    return lines[-5:]


def blocks(entries, wanted: list[int]) -> list[list[int]]:
    out: list[list[int]] = []
    for index in wanted:
        if not out or len(out[-1]) >= BLOCK or entries[out[-1][-1]].file != entries[index].file:
            out.append([])
        out[-1].append(index)
    return out


class _Line:
    """One entry being translated, message by message."""

    def __init__(self, entries, index, names, glossary, target_language):
        self.index, self.glossary, self.target_language = index, glossary, target_language
        self.speaker, self.body, self.tag = entry_speaker(entries[index])
        self.name = names.get(self.speaker, self.speaker) if self.speaker else None
        self.todo: list[str] = []
        self.done: dict[str, str | None] = {}
        translate_line(self.body, target_language, self._collect, quotes=False)
        self.todo = list(dict.fromkeys(self.todo))[::-1]

    def _collect(self, text):
        self.todo.append(text)
        return text

    def source(self, context, keep: int = 5) -> str:
        text = self.todo[-1]
        return format_src(text, self.name, list(context)[-keep:] if keep else [], pick_glossary(text, self.speaker, self.glossary))

    def result(self) -> str | None:
        def lookup(text):
            if self.done.get(text) is None:
                raise ValueError("empty or cut-off translation")
            return self.done[text]

        try:
            return self.tag + translate_line(self.body, self.target_language, lookup, quotes=False)
        except ValueError:
            return None


def translate_scenes(entries, wanted, translator, glossary, source_language, target_language, cancel, finish, beam=0):
    """Call finish(index, translation_or_None) for every wanted entry."""
    names = speaker_names([entries[i] for i in wanted], translator, glossary)
    waiting = blocks(entries, wanted)
    active: list[dict] = []
    while (waiting or active) and not cancel.is_set():
        while waiting and len(active) < translator.batch_size:
            indices = waiting.pop(0)
            active.append({"left": indices[::-1], "line": None,
                           "context": deque(previous_lines(entries, indices[0], names), maxlen=5)})
        step = []
        for block in active:
            while block["line"] is None and block["left"]:
                line = _Line(entries, block["left"].pop(), names, glossary, target_language)
                if line.todo:
                    block["line"] = line
                else:  # only codes or punctuation: nothing for the model
                    finish(line.index, line.result())
            if block["line"]:
                step.append((block, block["line"].source(block["context"], getattr(translator, "context_lines", 5))))
        if step:
            results = translator.translate_many(
                [source for _, source in step], source_language, target_language, glossary=glossary, beam=beam)
            for (block, _), english in zip(step, results):
                line = block["line"]
                line.done[line.todo.pop()] = english
                if english:
                    block["context"].append(tagged(english, line.name))
                if not line.todo:
                    finish(line.index, line.result())
                    block["line"] = None
        active = [block for block in active if block["line"] or block["left"]]
