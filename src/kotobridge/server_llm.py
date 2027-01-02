"""Any chat model through an OpenAI-style server on this PC (Ollama, LM Studio, llama-server)."""
from __future__ import annotations

import time

import requests

DEFAULT_URL = "http://localhost:11434/v1"  # Ollama


class ServerTranslator:
    max_batch_size = 1
    skip_bad_lines = True
    line_based = True
    uses_context = True
    scene_mode = True

    def __init__(self, url: str, model: str, key: str = ""):
        if not model.strip():
            raise ValueError("Type the model name, for example the one shown by 'ollama list'.")
        self.url, self.model = url.rstrip("/") or DEFAULT_URL, model.strip()
        self.cache_id = f"server:{self.url}:{self.model}"
        if key and not self.url.startswith("https://") and "//localhost" not in self.url and "//127.0.0.1" not in self.url:
            raise ValueError("An API key is only sent over https.")
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}

    def _ask(self, system: str, user: str) -> str:
        try:
            for wait in (5, 15, 45, None):
                reply = requests.post(f"{self.url}/chat/completions", timeout=300, headers=self.headers, json={
                    "model": self.model, "temperature": 0.2,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
                if reply.status_code not in (429, 500, 502, 503) or wait is None:
                    break
                time.sleep(wait)  # free tiers limit requests per minute
            reply.raise_for_status()
            text = reply.json()["choices"][0]["message"]["content"]
        except (requests.RequestException, KeyError, IndexError, ValueError) as exc:
            raise RuntimeError(f"The model server at {self.url} did not answer: {exc}") from exc
        text = text.split("</think>")[-1].strip()
        if not text:
            raise ValueError("The model returned nothing.")
        return text

    def chat(self, system: str, user: str, max_tokens: int) -> str:
        try:
            return self._ask(system, user)
        except ValueError:
            return ""

    def translate_with_context(self, texts, contexts, source_language, target_language, glossary=None, style_notes=""):
        output = []
        for text, context in zip(texts, contexts):
            system = (f"You translate a visual novel from {source_language} to {target_language}. "
                      "Reply with the translation of the LINE only, no notes.")
            terms = {k: v for k, v in (glossary or {}).items() if k in text or k in context}
            if terms:
                system += " Use these names: " + ", ".join(f"{k}={v}" for k, v in terms.items()) + "."
            if style_notes:
                system += " " + style_notes
            output.append(self._ask(system, f"Surrounding lines, for context:\n{context}\n\nLINE:\n{text}"))
        return output

    def translate(self, texts, source_language, target_language):
        return self.translate_with_context(texts, [""] * len(texts), source_language, target_language)
