"""CTranslate2 exports of VoxNexus-MT / T5Gemma 2 (a folder with model.bin and tokenizer.json)."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from kotobridge.local_llm import chrf
from kotobridge.autotune import reshape
from kotobridge.terms_match import mentions
from kotobridge.voxnexus import language_code, parallel_workers

LANGUAGE_TAGS = {
    "ja": "jpn_Jpan", "en": "eng_Latn", "zh": "zho_Hans", "ko": "kor_Hang",
    "es": "spa_Latn", "fr": "fra_Latn", "de": "deu_Latn",
}
_MAX_OUTPUT = 256
# (beam width, candidates to choose from). "best" is what the training notebook used.
SPEEDS = {"fast": (1, 1), "balanced": (2, 2), "best": (4, 4)}
_lock = threading.Lock()
_loaded: tuple | None = None  # (key, translator, tokenizer, config, device)


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def model_folder(path: str) -> Path | None:
    """The CTranslate2 folder for a chosen path (the folder itself or its model.bin), else None."""
    chosen = Path(path)
    folder = chosen.parent if chosen.name.lower() == "model.bin" else chosen
    return folder if (folder / "model.bin").is_file() else None


class CT2Translator:
    max_batch_size = 1
    skip_bad_lines = True
    line_based = True
    batch_size = 64
    beam = 2
    segment_placeholders = True

    def __init__(self, path: str, gpu_layers: int = 0, workers: int = 0, speed: str = "balanced"):
        folder = model_folder(path)
        missing = [] if folder is None else [n for n in ("config.json", "tokenizer.json") if not (folder / n).is_file()]
        if folder is None or missing:
            raise RuntimeError(
                "Choose model.bin inside the CTranslate2 folder. The folder also needs config.json, "
                "tokenizer.json and shared_vocabulary.json" + (f" (missing: {', '.join(missing)})." if missing else ".")
            )
        self.folder, self.gpu_layers = folder, gpu_layers
        self.speed = speed if speed in SPEEDS else "balanced"
        # previous lines given to the model, search width override and plain input style (set by Auto-Tune)
        self.context_lines = {"fast": 1, "balanced": 3, "best": 5}[self.speed]
        self.fixed_beam, self.plain = 0, "bare"
        # candidates to vote between, and decoding penalties (0 / None = the speed setting's default)
        self.pool, self.length_penalty, self.repeat = 0, 1.1, 1.0
        self.workers = workers or parallel_workers(os.cpu_count() or 1)
        self.device, self.tokens = "CPU", 0
        # parity.json is written by the VN fine-tuning notebook; its models expect the notebook's input format
        self.vn_format = (folder / "parity.json").is_file()
        self.add_bos, self.use_mbr = True, False
        if self.vn_format:
            self.add_bos = _read_json(folder / "parity.json").get("add_bos") is not False
            self.use_mbr = _read_json(folder / "winner.json").get("mbr", True)
        self._count_lock = threading.Lock()

    @property
    def cache_id(self) -> str:
        stat = (self.folder / "model.bin").stat()
        return f"ct2:{self.folder}:{stat.st_size}:{stat.st_mtime_ns}:{'vn' if self.vn_format else 'plain'}:{self.speed}:{self.context_lines}:{self.fixed_beam}:{self.plain}:{self.pool}:{self.length_penalty}:{self.repeat}"

    def load(self):
        global _loaded
        key = (self.cache_id, self.gpu_layers, self.workers)
        with _lock:
            if _loaded is None or _loaded[0] != key:
                _loaded = None
                try:
                    import ctranslate2
                    from tokenizers import Tokenizer

                    tokenizer = Tokenizer.from_file(str(self.folder / "tokenizer.json"))
                    config = json.loads((self.folder / "config.json").read_text(encoding="utf-8"))
                    model, device = None, "CPU"
                    if self.gpu_layers and ctranslate2.get_cuda_device_count():
                        try:  # NVIDIA only, and it needs the CUDA libraries installed
                            model = ctranslate2.Translator(str(self.folder), device="cuda")
                            model.translate_batch([[config.get("eos_token", "<eos>")]], max_decoding_length=1)
                            device = "GPU (CUDA)"
                        except (RuntimeError, ValueError):
                            model = None
                    if model is None:
                        threads = max(1, (os.cpu_count() or 2) // 2 // self.workers)
                        model = ctranslate2.Translator(
                            str(self.folder), device="cpu", compute_type="int8",
                            inter_threads=self.workers, intra_threads=threads)
                except ImportError as exc:
                    raise RuntimeError("CTranslate2 is not installed: pip install ctranslate2 tokenizers") from exc
                except Exception as exc:  # unsupported or damaged model: say why instead of failing every line
                    raise RuntimeError(f"CTranslate2 could not load this model: {exc}") from exc
                _loaded = (key, model, tokenizer, config, device)
            _, model, tokenizer, config, self.device = _loaded
        return model, tokenizer, config

    def _tokens(self, text: str, source: str, target: str) -> list[str]:
        _, tokenizer, config = self.load()
        tags = []
        for side, code in (("src", language_code(source, text)), ("tgt", language_code(target, text))):
            tag = f"<{side}={LANGUAGE_TAGS.get(code, code)}>"
            if tokenizer.token_to_id(tag) is None:
                raise RuntimeError(f"This model has no language tag {tag}.")
            tags.append(tag)
        if self.vn_format and self.plain != "bare" and not text.startswith(("JA: ", "SPK:")):
            text = reshape(text, 0, self.plain)
        # Same input as the reference engine: BOS <src> <tgt> text EOS, on a single line
        body = tokenizer.encode(text.replace("\r", " ").replace("\n", " "), add_special_tokens=False).tokens
        tokens = [*tags, *body[-380:]]  # as in training: drop the oldest context first
        if self.add_bos if self.vn_format else not config.get("add_source_bos"):
            tokens.insert(0, config.get("bos_token") or "<bos>")
        if self.vn_format or not config.get("add_source_eos"):
            tokens.append(config.get("eos_token") or "<eos>")
        return tokens

    def translate_many(self, texts, source_language, target_language, glossary=None, beam: int = 0) -> list[str | None]:
        """Translate a batch in one call, which is far faster than one line at a time. None marks a bad result."""
        # the fine-tune reads the glossary from its own input line; other models get names substituted
        terms = [] if self.vn_format else sorted((glossary or {}).items(), key=lambda item: -len(item[0]))
        batch = []
        for text in texts:
            for term, replacement in terms:
                if mentions(term, text):
                    text = text.replace(term, replacement)
            batch.append(self._tokens(text, source_language, target_language))
        if not batch:
            return []
        model, tokenizer, _ = self.load()
        width, count = SPEEDS[self.speed]
        if self.fixed_beam:
            width = count = self.fixed_beam
        if not self.vn_format:
            count = 1
        width = max(beam, width)
        if self.pool and self.vn_format:
            width, count = max(width, self.pool), self.pool
        options = {"beam_size": width, "num_hypotheses": min(count, width)}
        if self.vn_format:
            options["length_penalty"] = self.length_penalty
        if self.repeat != 1.0:
            options["repetition_penalty"] = self.repeat
        unique = list(dict.fromkeys(map(tuple, batch)))  # identical lines are decoded once
        decoded = dict(zip(unique, model.translate_batch(
            [list(tokens) for tokens in unique],
            # a model stuck repeating itself would otherwise run to the limit and stall the whole batch
            max_decoding_length=min(_MAX_OUTPUT, 48 + 3 * max(len(t.rsplit("JA:", 1)[-1]) for t in texts)),
            max_batch_size=2048, batch_type="tokens", **options)))
        results = [decoded[tuple(tokens)] for tokens in batch]
        outputs = []
        for text, result in zip(texts, results):
            candidates = []
            for produced in result.hypotheses:
                with self._count_lock:
                    self.tokens += len(produced)
                ids = [tokenizer.token_to_id(token) for token in produced]
                output = tokenizer.decode([i for i in ids if i is not None], skip_special_tokens=True).strip()
                if output and len(produced) < _MAX_OUTPUT:
                    candidates.append(output)
            outputs.append(self._choose(text, candidates, glossary or {}) if candidates else None)
        return outputs

    def alternatives(self, texts, source_language, target_language, glossary=None) -> list[list[str]]:
        """Several readings of each input, best first, for the review screen."""
        model, tokenizer, _ = self.load()
        results = model.translate_batch(
            [self._tokens(text, source_language, target_language) for text in texts],
            beam_size=8, num_hypotheses=4, length_penalty=1.1, max_decoding_length=_MAX_OUTPUT)
        out = []
        for result in results:
            readings = [tokenizer.decode([i for i in map(tokenizer.token_to_id, h) if i is not None],
                                         skip_special_tokens=True).strip() for h in result.hypotheses]
            out.append(list(dict.fromkeys(r for r in readings if r)))
        return out

    def _choose(self, text: str, candidates: list[str], glossary: dict[str, str]) -> str:
        if not self.vn_format:
            return candidates[0]
        japanese = text.rsplit("JA:", 1)[-1]
        wanted = [english.lower() for term, english in glossary.items() if mentions(term, japanese)]

        def hits(candidate):
            return sum(name in candidate.lower() for name in wanted)

        best = max(map(hits, candidates))
        top = [c for c in candidates if hits(c) == best]
        unique = list(dict.fromkeys(top))
        if not self.use_mbr or len(unique) < 3:
            return top[0]
        return max(unique, key=lambda one: sum(chrf(one, other) for other in top if other != one))

    def _one(self, text: str, source: str, target: str) -> str:
        output = self.translate_many([text], source, target)[0]
        if output is None:
            raise ValueError("The model returned an empty or cut-off translation.")
        return output

    def translate(self, texts, source_language, target_language):
        return [self._one(text, source_language, target_language) for text in texts]

    def translate_with_context(self, texts, contexts, source_language, target_language, glossary=None, style_notes=""):
        # sentence-level model: it takes no instructions, so glossary names are substituted in the source
        output = []
        for text in texts:
            for term, replacement in sorted((glossary or {}).items(), key=lambda item: -len(item[0])):
                if mentions(term, text):
                    text = text.replace(term, replacement)
            output.append(self._one(text, source_language, target_language))
        return output
