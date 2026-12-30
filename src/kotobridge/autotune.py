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


def apply(translator, recipe: dict) -> None:
    names = {"context_lines": "context_lines", "beam": "fixed_beam", "plain": "plain", "style": "style"}
    for key, value in recipe.items():
        if key in names:
            setattr(translator, names[key], value)


def label(recipe: dict) -> str:
    words = {"context_lines": "previous lines", "beam": "search width", "plain": "plain input", "style": "prompt"}
    return ", ".join(f"{words[k]} {v}" for k, v in recipe.items() if k in words) or "current settings"


def run(translator, rows: list[tuple[str, str, str]], progress=None, cancel=None) -> list[dict]:
    """rows are (input, expected, speaker prefix). Returns one result per recipe, best first."""
    results, options = [], recipes(translator)
    for number, recipe in enumerate(options):
        if cancel is not None and cancel.is_set():
            break
        apply(translator, recipe)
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
        results.append({"recipe": recipe, "score": score, "seconds": seconds})
        if progress:
            progress(number + 1, len(options), results[-1])
    return sorted(results, key=lambda r: -r["score"])


def winner(results: list[dict]) -> dict:
    """The fastest recipe within half a point of the best score."""
    best = results[0]["score"]
    return min((r for r in results if r["score"] >= best - 0.5), key=lambda r: r["seconds"])


def dumps(recipe: dict) -> str:
    return json.dumps(recipe, sort_keys=True)
