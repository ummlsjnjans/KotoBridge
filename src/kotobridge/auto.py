"""Everything Translate does by itself: names before, settings once, a second try on bad lines after."""
from __future__ import annotations

from pathlib import Path

import requests

from kotobridge import autotune, vndb
from kotobridge.furigana import names_from_furigana
from kotobridge.quality import check
from kotobridge.vntl import download, model_input


def add_names(project) -> int:
    """Fill the glossary without overwriting anything the user chose. VNDB spellings beat furigana."""
    found = names_from_furigana(project.entries)
    try:
        matches = vndb.search(project.project_name)
        if len(matches) == 1:  # never guess between several games
            names, sexes = vndb.characters(matches[0][0])
            found.update(names)
            for name, sex in sexes.items():
                project.characters.setdefault(name, sex)
    except (requests.RequestException, KeyError, ValueError):
        pass  # offline: the furigana names are still good
    new = {name: english for name, english in found.items() if name not in project.glossary}
    project.glossary.update(new)
    return len(new)


def tune_once(translator, settings, note, cancel) -> None:
    """Run Auto-Tune the first time a VN model is used and remember the result."""
    if not getattr(translator, "vn_format", False):
        return
    key = autotune.model_key(str(translator.folder / "model.bin"))
    if settings.value(key, ""):
        return
    try:
        rows = download(Path.home() / ".kotobridge" / "vntl-lines.json")
    except (OSError, ValueError, RuntimeError, requests.RequestException):
        return

    def sample(start):
        picked = [(model_input(row["prompt"]), row["expected"]) for row in rows[start::4]]
        return [(source, expected, prefix) for (source, prefix), expected in picked]

    note("First run with this model: tuning it once (several minutes)…")
    results = autotune.run(translator, sample(0), cancel=cancel, check=sample(2), progress=lambda done, total, _: note(
        f"Tuning this model once: {done}/{total}"))
    if results and not cancel.is_set():
        best = autotune.winner(results)["recipe"]
        autotune.apply(translator, {"pool": 0, "length": 1.1, "repeat": 1.0, **best})
        settings.setValue(key, autotune.dumps(best))


def fix_bad_lines(service, entries, source, target, progress) -> int:
    translator = service.translator
    if not (hasattr(translator, "translate_many") or getattr(translator, "scene_mode", False)):
        return 0
    flagged = [e for e in entries
               if e.status == "translated" and check(e.source, e.target, service.glossary, target)]
    if not flagged or service.cancel.is_set():
        return 0
    return service.improve(flagged, source, target, progress, entries=entries)[0]
