"""Try several ways of feeding and decoding a model on lines with known translations; keep what scores best."""
from __future__ import annotations

import hashlib
import json
import re
import time

from kotobridge.local_llm import chrf

DEFAULTS_KEY = "tune/"
_FIELDS = re.compile(r"^SPK:(.*?) \| CTX:(.*?) \| G:(.*?) \|\| JA:(.*)$", re.S)


def model_key(path: str) -> str:
    return DEFAULTS_KEY + hashlib.sha1(path.encode("utf-8")).hexdigest()[:12]


def reshape(source: str, context_lines: int, style: str) -> str:
    """Rebuild a prepared input with fewer previous lines, or in another plain style when nothing is known."""
    match = _FIELDS.match(source)
    speaker, context, glossary, japanese = match.groups() if match else ("", "", "", source.removeprefix("JA: "))
    kept = " / ".join(context.split(" / ")[-context_lines:]) if context and context_lines else ""
    if speaker or kept or glossary:
        return f"SPK:{speaker} | CTX:{kept} | G:{glossary} || JA:{japanese}"
    return {"ja": f"JA: {japanese}", "spk": f"SPK: | CTX: | G: || JA:{japanese}"}.get(style, japanese)


def recipes(translator) -> list[dict]:
    """Settings worth trying for this kind of model, the current habit first."""
    if getattr(translator, "vn_format", False):
        grid = [{"context_lines": c, "beam": b, "plain": "bare"} for c in (5, 2, 0) for b in (4, 2, 1)]
        return grid + [{"context_lines": 0, "beam": 2, "plain": style} for style in ("ja", "spk")]
    if hasattr(translator, "translate_many"):
        return [{"beam": b} for b in (2, 1, 4)]
    if hasattr(translator, "style"):
        return [{"style": s} for s in ("auto", "vntl", "chat")]
    return [{}]


_SETTINGS = {
    "context_lines": ("context_lines", "previous lines"), "beam": ("fixed_beam", "search width"),
    "plain": ("plain", "plain input"), "style": ("style", "prompt"), "pool": ("pool", "votes between"),
    "length": ("length_penalty", "length bias"), "repeat": ("repeat", "repeat penalty"),
}


def apply(translator, recipe: dict) -> None:
    for key, value in recipe.items():
        if key in _SETTINGS:
            setattr(translator, _SETTINGS[key][0], value)


def label(recipe: dict) -> str:
    return ", ".join(f"{_SETTINGS[k][1]} {v}" for k, v in recipe.items()
                     if k in _SETTINGS and (k, v) not in (("pool", 0), ("length", 1.1), ("repeat", 1.0))) or "current settings"


def refinements(best: dict) -> list[dict]:
    """Variations around the first winner: more candidates to vote between, and decoding penalties."""
    changes = [{"pool": 8}, {"pool": 16}, {"length": 0.9}, {"length": 1.4}, {"repeat": 1.05}]
    return [{**best, **change} for change in changes]


def _measure(translator, recipe, rows) -> dict:
    apply(translator, {"pool": 0, "length": 1.1, "repeat": 1.0, **recipe} if hasattr(translator, "pool") else recipe)
    sources = [source for source, _, _ in rows]
    if "context_lines" in recipe:
        sources = [reshape(s, recipe["context_lines"], recipe["plain"]) for s in sources]
    started = time.perf_counter()
    if hasattr(translator, "translate_many"):
        outputs = translator.translate_many(sources, "JA", "EN-US")
    else:
        outputs = []
        for source in sources:
            try:
                outputs.append(translator.translate([source], "JA", "EN-US")[0])
            except ValueError:
                outputs.append(None)
    seconds = time.perf_counter() - started
    score = sum(chrf(prefix + (out or ""), expected)
                for out, (_, expected, prefix) in zip(outputs, rows)) / max(len(rows), 1)
    return {"recipe": recipe, "score": score, "seconds": seconds}


def run(translator, rows: list[tuple[str, str, str]], progress=None, cancel=None, check=()) -> list[dict]:
    """rows are (input, expected, speaker prefix). Returns one result per recipe, best first.

    check holds different lines: the three leaders are re-scored on them, so a lucky sample cannot win."""
    results: list[dict] = []
    queue = recipes(translator)
    refine = hasattr(translator, "pool") and getattr(translator, "vn_format", False)
    total = len(queue) + (5 if refine else 0) + (3 if check else 0)

    def stopped():
        return cancel is not None and cancel.is_set()

    def step(result):
        if progress:
            progress(min(total, step.done + 1), total, result)
        step.done += 1

    step.done = 0
    for stage in (1, 2):
        for recipe in queue:
            if stopped():
                break
            results.append(_measure(translator, recipe, rows))
            step(results[-1])
        if stage == 2 or not refine or not results:
            break
        queue = refinements(winner(sorted(results, key=lambda r: -r["score"]))["recipe"])
    results.sort(key=lambda r: -r["score"])
    if check and not stopped():
        leaders = results[:3]
        for leader in leaders:
            again = _measure(translator, leader["recipe"], check)
            leader["second"] = again["score"]
            leader["checked"] = True
            step(leader)
        leaders.sort(key=lambda r: -(r["score"] + r["second"]))
        results = leaders + results[3:]
    return results


def winner(results: list[dict]) -> dict:
    """The fastest recipe within half a point of the best score (among the double-checked ones, if any)."""
    results = [r for r in results if r.get("checked")] or results
    def total(result):
        return (result["score"] + result.get("second", result["score"])) / 2

    best = max(map(total, results))
    return min((r for r in results if total(r) >= best - 0.5), key=lambda r: r["seconds"])


def dumps(recipe: dict) -> str:
    return json.dumps(recipe, sort_keys=True)
