"""The 256 VNTL leaderboard lines, rebuilt from published result files as the training notebook does."""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import quote

import requests

from kotobridge.vn_format import format_src, pick_glossary, split_speaker

REPO = "https://huggingface.co/datasets/lmg-anon/vntl-leaderboard"
API = "https://huggingface.co/api/datasets/lmg-anon/vntl-leaderboard/tree/main?recursive=true"


def download(cache: Path) -> list[dict]:
    if not cache.is_file():
        listing = requests.get(API, timeout=30)
        listing.raise_for_status()
        files = sorted(item["path"] for item in listing.json()
                       if item["path"].endswith(".jsonl") and "vntl-gemma2-2b" in item["path"] and "Q8_0" in item["path"])
        if len(files) != 2:
            raise RuntimeError(f"The VNTL dataset layout changed: expected 2 result files, found {len(files)}.")
        rows = []
        for name in files:
            reply = requests.get(f"{REPO}/resolve/main/{quote(name)}", timeout=60)
            reply.raise_for_status()
            rows.extend(json.loads(line) for line in reply.content.decode("utf-8").splitlines() if line.strip())
        if not rows or not all("prompt" in row and "expected" in row for row in rows):
            raise RuntimeError("The VNTL result files changed format.")
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return json.loads(cache.read_text(encoding="utf-8"))


def lines_of(prompt: str) -> list[tuple[str, str]]:
    pairs = []
    for block in prompt.split("<<JAPANESE>>")[1:]:
        japanese, _, english = block.partition("<<ENGLISH>>")
        pairs.append((japanese.strip(), english.replace("</s>", "").strip()))
    return pairs


def model_input(prompt: str) -> tuple[str, str]:
    """(input line for the model, speaker prefix to put before its answer) - notebook cell 5e."""
    meta = prompt.split("<<JAPANESE>>")[0]
    glossary: dict[str, str] = {}
    for english, japanese in re.findall(r"Name:\s*([^|(\n]+?)\s*\(([^)]+)\)", meta):
        glossary[japanese.replace(" ", "")] = english.strip()
        if len(japanese.split()) == len(english.split()) > 1:
            glossary.update(zip(japanese.split(), english.split()))
    for field in re.findall(r"Aliases:\s*([^|\n\[]+)", meta):
        glossary.update({ja.strip(): en.strip() for en, ja in re.findall(r"([^,(]+)\(([^)]+)\)", field)})
    lines = lines_of(prompt)
    context = []
    for _, english in lines[:-1][-5:]:
        speaker, text = split_speaker(english)
        context.append(f"{speaker}: {text}" if speaker else text)
    speaker_ja, japanese = split_speaker(lines[-1][0])
    speaker = glossary.get(speaker_ja, speaker_ja)
    source = format_src(japanese, speaker, context, pick_glossary(japanese, speaker_ja, glossary))
    return source, f"[{speaker}]: " if speaker else ""
