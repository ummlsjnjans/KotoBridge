"""In-process GGUF translation through llama-cpp-python. No model server."""
from __future__ import annotations

import os
import re
import threading

LANG = {"JA": "Japanese", "ZH": "Chinese", "KO": "Korean", "EN": "English", "EN-US": "English",
        "ES": "Spanish", "FR": "French", "DE": "German", "AUTO": "the source language"}
_lock = threading.Lock()
_loaded: tuple | None = None  # (key, Llama)


def load_model(path: str, n_ctx: int = 4096, gpu_layers: int = 0):
    global _loaded
    try:
        from llama_cpp import Llama
    except ImportError as exc:
        raise RuntimeError("llama-cpp-python is not installed. Run: pip install llama-cpp-python") from exc
    key = (path, n_ctx, gpu_layers)
    with _lock:
        if _loaded is None or _loaded[0] != key:
            _loaded = None  # free the old model first
            try:
                llm = Llama(model_path=path, n_ctx=n_ctx, n_gpu_layers=gpu_layers, verbose=False)
            except Exception as exc:  # not ValueError: that would mark every line "failed" and hide the cause
                raise RuntimeError(
                    f"llama.cpp could not load this model ({exc}). It may be a newer or unsupported architecture, "
                    "or there is not enough memory."
                ) from exc
            _loaded = (key, llm)
        return _loaded[1]


class GGUFTranslator:
    max_batch_size = 1
    skip_bad_lines = True
    line_based = True

    def __init__(self, path: str, style: str = "chat", n_ctx: int = 4096, gpu_layers: int = 0, temperature: float = 0.0):
        if not path:
            raise ValueError("Choose a GGUF model first (Local model button).")
        self.path, self.style, self.n_ctx, self.gpu_layers, self.temperature = path, style, n_ctx, gpu_layers, temperature
        self.tokens = 0

    @property
    def cache_id(self) -> str:
        try:
            stat = os.stat(self.path)
            version = f"{stat.st_size}:{stat.st_mtime_ns}"  # a replaced model must not reuse old results
        except OSError:
            version = ""
        return f"gguf:{self.path}:{version}:{self.style}:{self.temperature}"

    @property
    def scene_mode(self) -> bool:
        """Instruction-tuned models (they ship a chat template) translate whole scenes."""
        return self.style == "auto" and bool(self.load().metadata.get("tokenizer.chat_template"))

    def chat(self, system: str, user: str, max_tokens: int) -> str:
        llm = self.load()
        with _lock:  # one user message: some chat templates reject a system role
            result = llm.create_chat_completion(
                messages=[{"role": "user", "content": f"{system}\n\n{user}"}],
                temperature=self.temperature, max_tokens=min(1536, max(128, max_tokens)))
        self.tokens += result.get("usage", {}).get("completion_tokens", 0)
        return result["choices"][0]["message"]["content"] or ""

    def load(self):
        return load_model(self.path, self.n_ctx, self.gpu_layers)

    def _prompt(self, llm, text, context, source, target, glossary, notes):
        src, dst = LANG.get(source.upper(), source), LANG.get(target.upper(), target)
        terms = "".join(f"\n{a} = {b}" for a, b in (glossary or {}).items() if a in text)
        style = self.style
        if style == "auto":
            style = "chat" if llm.metadata.get("tokenizer.chat_template") else "vntl"
        if style == "vntl":
            meta = "\n".join(filter(None, [terms.strip(), notes.strip()]))
            return (f"<<METADATA>>\n{meta}\n<<TRANSLATE>>\n<<{src.upper()}>>\n{text}\n<<{dst.upper()}>>\n",
                    [f"<<{src.upper()}>>", "<<", "\n\n"])
        system = f"Translate the visual novel line from {src} to {dst}. Reply with the translation only."
        if terms:
            system += "\nGlossary:" + terms
        if notes.strip():
            system += "\nStyle: " + notes.strip()
        if context:
            system += "\nContext (do not translate):\n" + context
        template = llm.metadata.get("tokenizer.chat_template")
        if not template:
            return f"{system}\n\n{src}: {text}\n{dst}:", ["\n"]
        from jinja2.sandbox import ImmutableSandboxedEnvironment

        def fail(message):
            raise ValueError(message)

        def piece(token):
            return llm.detokenize([token], special=True).decode("utf-8", "ignore") if token >= 0 else ""

        env = ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True)
        bos, eos = piece(llm.token_bos()), piece(llm.token_eos())
        prompt = env.from_string(template).render(
            messages=[{"role": "system", "content": system}, {"role": "user", "content": text}],
            add_generation_prompt=True, enable_thinking=False, bos_token=bos, eos_token=eos,
            raise_exception=fail,
        )
        if bos and prompt.startswith(bos):
            prompt = prompt[len(bos):]
        return prompt, [s for s in (eos, "<|im_end|>") if s]

    def translate_with_context(self, texts, contexts, source_language, target_language, glossary=None, style_notes=""):
        llm = load_model(self.path, self.n_ctx, self.gpu_layers)
        output = []
        for text, context in zip(texts, contexts):
            prompt, stop = self._prompt(llm, text, context, source_language, target_language, glossary, style_notes)
            with _lock:
                result = llm.create_completion(prompt, max_tokens=min(512, 64 + 3 * len(text)), temperature=self.temperature, stop=stop)
            self.tokens += result.get("usage", {}).get("completion_tokens", 0)
            answer = re.sub(r"<think>.*?(</think>|$)", "", result["choices"][0]["text"], flags=re.S).strip()
            if not answer:
                raise ValueError("The model returned an empty translation. Try the other prompt format.")
            output.append(answer)
        return output

    def translate(self, texts, source_language, target_language):
        return self.translate_with_context(texts, [""] * len(texts), source_language, target_language)


def chrf(output: str, reference: str) -> float:
    """Rough character n-gram F2 score (0-100). Not the VNTL leaderboard metric."""
    from collections import Counter
    scores = []
    for n in range(1, 7):
        a, b = (Counter(s[i:i + n] for i in range(len(s) - n + 1)) for s in (output.lower(), reference.lower()))
        if not a or not b:
            continue
        hit = sum((a & b).values())
        p, r = hit / sum(a.values()), hit / sum(b.values())
        scores.append(5 * p * r / (4 * p + r) if hit else 0.0)
    return 100 * sum(scores) / len(scores) if scores else 0.0
