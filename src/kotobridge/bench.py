"""Headless benchmark: python -m kotobridge.bench MODEL.gguf [pairs.tsv]"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

import requests

from kotobridge.ct2 import CT2Translator, model_folder
from kotobridge.gguf_info import engine_for
from kotobridge.local_llm import GGUFTranslator, chrf
from kotobridge.voxnexus import VoxNexusTranslator

SAMPLES = [
    ("おはよう。よく眠れた？", "Good morning. Did you sleep well?"),
    ("べ、別にあんたのためじゃないんだからね！", "I-It's not like I did it for you!"),
    ("先輩、今日は一緒に帰りませんか？", "Senpai, would you like to walk home together today?"),
    ("雨が降りそうだから、傘を持っていこう。", "It looks like rain, so let's take an umbrella."),
    ("……もう、誰も失いたくないんだ。", "...I don't want to lose anyone else."),
    ("冗談だよ。そんなに怒るなって。", "I'm joking. Don't get so mad."),
]


def load_pairs(path: str) -> list[tuple[str, str]]:
    """Japanese/English pairs from TSV, or JSONL such as a notebook's benchmark output."""
    pairs = []
    for row in Path(path).read_text(encoding="utf-8-sig").splitlines():
        if not row.strip():
            continue
        if path.lower().endswith((".jsonl", ".json")):
            item = json.loads(row)
            source = next((item[k] for k in ("source", "ja", "japanese", "src", "input") if k in item), None)
            if source is None:
                raise ValueError(f"No Japanese field in this file. Fields found: {', '.join(item)}")
            reference = next((item[k] for k in ("reference", "ref", "en", "english", "target", "tgt") if k in item), "")
            pairs.append((str(source), str(reference)))
        else:
            cells = row.split("\t")
            pairs.append((cells[0], cells[1] if len(cells) > 1 else ""))
    return pairs


def load_link(link: str) -> list[tuple[str, str]]:
    """Benchmark pairs from a web link to a TSV or JSONL file."""
    if not link.startswith("https://"):
        raise ValueError("Paste a link that starts with https://")
    link = link.replace("/blob/", "/resolve/" if "huggingface.co" in link else "/raw/")
    reply = requests.get(link, timeout=60)
    reply.raise_for_status()
    suffix = ".jsonl" if link.split("?")[0].endswith((".jsonl", ".json")) else ".tsv"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"pairs{suffix}"
        path.write_bytes(reply.content)
        pairs = load_pairs(str(path))
    if not any(reference for _, reference in pairs):
        raise ValueError("That file has no Japanese/English pairs.")
    return pairs


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print(__doc__)
        return 2
    pairs = SAMPLES
    try:
        if len(argv) > 1:
            pairs = load_pairs(argv[1])
        folder = model_folder(argv[0])
        voxnexus = not folder and engine_for(argv[0]) == "voxnexus"
        translator = CT2Translator(argv[0], -1) if folder else VoxNexusTranslator(argv[0], int(os.environ.get("KOTOBRIDGE_GPU_LAYERS", "-1"))) if voxnexus else GGUFTranslator(argv[0], "auto", gpu_layers=-1)
        start = time.perf_counter()
        translator.load()
        print(f"engine: {'ctranslate2' if folder else 'voxnexus' if voxnexus else 'llama.cpp'} · {getattr(translator, 'device', '')} · load {time.perf_counter() - start:.2f} s")
        total, scores = 0.0, []
        for japanese, reference in pairs:
            start = time.perf_counter()
            try:
                output = translator.translate([japanese], "JA", "EN-US")[0]
            except ValueError as exc:
                output = f"<failed: {exc}>"
            seconds = time.perf_counter() - start
            total += seconds
            if reference:
                scores.append(chrf(output, reference))
            print(f"{seconds:6.2f}s  {japanese} -> {output}")
        score = f" · chrF {sum(scores) / len(scores):.1f}" if scores else ""
        print(f"{len(pairs)} lines · {total / max(len(pairs), 1):.3f} s/line · "
              f"{translator.tokens / max(total, 1e-9):.1f} tok/s{score}")
    except (RuntimeError, OSError, UnicodeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
