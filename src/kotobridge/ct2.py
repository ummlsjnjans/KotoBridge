"""CTranslate2 exports of VoxNexus-MT / T5Gemma 2 (a folder with model.bin and tokenizer.json)."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from kotobridge.voxnexus import language_code, parallel_workers

LANGUAGE_TAGS = {
    "ja": "jpn_Jpan", "en": "eng_Latn", "zh": "zho_Hans", "ko": "kor_Hang",
    "es": "spa_Latn", "fr": "fra_Latn", "de": "deu_Latn",
}
_MAX_OUTPUT = 256
_lock = threading.Lock()
_loaded: tuple | None = None  # (key, translator, tokenizer, config, device)


def model_folder(path: str) -> Path | None:
    """The CTranslate2 folder for a chosen path (the folder itself or its model.bin), else None."""
    chosen = Path(path)
    folder = chosen.parent if chosen.name.lower() == "model.bin" else chosen
    return folder if (folder / "model.bin").is_file() else None


class CT2Translator:
    max_batch_size = 1
    skip_bad_lines = True
    line_based = True
    batch_size = 32
    beam = 2
    segment_placeholders = True

    def __init__(self, path: str, gpu_layers: int = 0, workers: int = 0):
        folder = model_folder(path)
        missing = [] if folder is None else [n for n in ("config.json", "tokenizer.json") if not (folder / n).is_file()]
        if folder is None or missing:
            raise RuntimeError(
                "Choose model.bin inside the CTranslate2 folder. The folder also needs config.json, "
                "tokenizer.json and shared_vocabulary.json" + (f" (missing: {', '.join(missing)})." if missing else ".")
            )
        self.folder, self.gpu_layers = folder, gpu_layers
        self.workers = workers or parallel_workers(os.cpu_count() or 1)
        self.device, self.tokens = "CPU", 0
        self._count_lock = threading.Lock()

    @property
    def cache_id(self) -> str:
        stat = (self.folder / "model.bin").stat()
        return f"ct2:{self.folder}:{stat.st_size}:{stat.st_mtime_ns}"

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
                            str(self.folder), device="cpu", inter_threads=self.workers, intra_threads=threads)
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
        # Same input as the reference engine: BOS <src> <tgt> text EOS, on a single line
        body = tokenizer.encode(text.replace("\r", " ").replace("\n", " "), add_special_tokens=False).tokens
        tokens = [*tags, *body]
        if not config.get("add_source_bos"):
            tokens.insert(0, config.get("bos_token") or "<bos>")
        if not config.get("add_source_eos"):
            tokens.append(config.get("eos_token") or "<eos>")
        return tokens

    def translate_many(self, texts, source_language, target_language, glossary=None, beam: int = 0) -> list[str | None]:
        """Translate a batch in one call, which is far faster than one line at a time. None marks a bad result."""
        terms = sorted((glossary or {}).items(), key=lambda item: -len(item[0]))
        batch = []
        for text in texts:
            for term, replacement in terms:
                text = text.replace(term, replacement)
            batch.append(self._tokens(text, source_language, target_language))
        if not batch:
            return []
        model, tokenizer, _ = self.load()
        results = model.translate_batch(
            batch, beam_size=beam or self.beam, max_decoding_length=_MAX_OUTPUT,
            max_batch_size=1024, batch_type="tokens")
        outputs = []
        for result in results:
            produced = result.hypotheses[0]
            with self._count_lock:
                self.tokens += len(produced)
            ids = [tokenizer.token_to_id(token) for token in produced]
            output = tokenizer.decode([i for i in ids if i is not None], skip_special_tokens=True).strip()
            outputs.append(output if output and len(produced) < _MAX_OUTPUT else None)
        return outputs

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
                text = text.replace(term, replacement)
            output.append(self._one(text, source_language, target_language))
        return output
