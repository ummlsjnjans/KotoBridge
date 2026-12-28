from __future__ import annotations

import threading

from kotobridge.memory import TranslationMemory
from kotobridge.models import TranslationEntry
from kotobridge.placeholders import protect_placeholders
from kotobridge.providers import Translator
from kotobridge.vn_text import translate_line


class TranslationService:
    def __init__(
        self,
        translator: Translator,
        memory: TranslationMemory | None = None,
        glossary: dict[str, str] | None = None,
        style_notes: str = "",
    ):
        self.translator = translator
        self.memory = memory
        self.glossary = dict(glossary or {})
        self.style_notes = style_notes
        self.cancel = threading.Event()
        self.cache_id = getattr(translator, "cache_id", "")

    @staticmethod
    def _context_window(entries: list[TranslationEntry], index: int) -> str:
        current = entries[index]
        neighbors: list[str] = []
        for offset in (-2, -1, 1, 2):
            other_index = index + offset
            if 0 <= other_index < len(entries):
                other = entries[other_index]
                if other.file == current.file and other.source.strip():
                    label = "Before" if offset < 0 else "After"
                    neighbors.append(f"{label}: {other.source[:350]}")
        details = [current.context.strip()] if current.context.strip() else []
        details.extend(neighbors)
        return "\n".join(details)

    def _memory_context(self, entry: TranslationEntry) -> str:
        return entry.context + "\n" + self.style_notes + "\n" + repr(sorted(self.glossary.items())) + self.cache_id

    def _translate_lines(self, entries, pending, source_language, target_language, progress) -> int:
        """One line at a time for local models. Identical lines are translated once."""
        translator = self.translator
        segment = getattr(translator, "segment_placeholders", False)
        done: dict[tuple[str, str], str] = {}
        translated = finished = 0

        def model(text, context):
            return translator.translate_with_context(
                [text], [context], source_language, target_language,
                glossary=self.glossary, style_notes=self.style_notes,
            )[0]

        for index, entry in pending:
            if self.cancel.is_set():
                break
            key = (entry.source, entry.context)
            context = self._context_window(entries, index)
            try:
                target = done.get(key)
                if target is None:
                    def segmented():
                        return translate_line(entry.source, target_language, lambda text: model(text, context))

                    mask = protect_placeholders(entry.source)
                    if segment or not mask.tokens:
                        target = segmented()
                    else:
                        try:
                            target = mask.restore(model(mask.text, context))
                        except ValueError:
                            target = segmented()
            except ValueError:  # one bad line must not stop a whole local run
                entry.status = "failed"
            else:
                done[key] = entry.target = target
                entry.status = "translated" if target.strip() else "untranslated"
                if self.memory and target.strip():
                    self.memory.put(entry.source, target, source_language, target_language, self._memory_context(entry))
                translated += 1
            finished += 1
            if progress:
                progress(finished, len(pending))
        return translated

    def translate_entries(
        self,
        entries: list[TranslationEntry],
        source_language: str,
        target_language: str,
        progress=None,
    ) -> tuple[int, int]:
        pending: list[tuple[int, TranslationEntry]] = []
        cache_hits = 0
        for index, entry in enumerate(entries):
            if entry.target.strip() or not entry.source.strip():
                continue
            cached = self.memory.get(entry.source, source_language, target_language, self._memory_context(entry)) if self.memory else None
            if cached:
                entry.target = cached
                entry.status = "translated"
                cache_hits += 1
            else:
                pending.append((index, entry))

        if getattr(self.translator, "line_based", False):
            count = self._translate_lines(entries, pending, source_language, target_language, progress)
            return count, cache_hits

        translated_count = 0
        batch_size = max(1, min(32, int(getattr(self.translator, "max_batch_size", 12))))
        for start in range(0, len(pending), batch_size):
            if self.cancel.is_set():
                break
            batch_with_indices = pending[start:start + batch_size]
            batch = [item[1] for item in batch_with_indices]
            masked = [protect_placeholders(entry.source) for entry in batch]
            texts = [item.text for item in masked]
            contexts = [self._context_window(entries, index) for index, _entry in batch_with_indices]
            contextual = getattr(self.translator, "translate_with_context", None)
            if callable(contextual):
                results = contextual(
                    texts, contexts, source_language, target_language,
                    glossary=self.glossary, style_notes=self.style_notes,
                )
            else:
                results = self.translator.translate(texts, source_language, target_language)
            if len(results) != len(batch):
                raise RuntimeError("The translator returned a mismatched batch length.")
            restored = [mask.restore(result) for mask, result in zip(masked, results)]
            for entry, target in zip(batch, restored):
                entry.target = target
                entry.status = "translated" if entry.target.strip() else "untranslated"
                if self.memory and entry.target.strip():
                    self.memory.put(entry.source, entry.target, source_language, target_language, self._memory_context(entry))
                translated_count += 1
                if progress:
                    progress(translated_count, len(pending))
        return translated_count, cache_hits
