from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

from kotobridge.memory import TranslationMemory
from kotobridge.models import TranslationEntry
from kotobridge.placeholders import protect_placeholders
from kotobridge.providers import Translator
from kotobridge.quality import check
from kotobridge.scene_llm import translate_chat
from kotobridge.segments import readable
from kotobridge.vn_scenes import translate_scenes
from kotobridge.vn_text import translate_line


class TranslationService:
    def __init__(
        self,
        translator: Translator,
        memory: TranslationMemory | None = None,
        glossary: dict[str, str] | None = None,
        style_notes: str = "",
        characters: dict[str, str] | None = None,
    ):
        self.translator = translator
        self.memory = memory
        self.glossary = dict(glossary or {})
        self.style_notes = style_notes
        self.characters = dict(characters or {})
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

    def _memory_context(self, entry: TranslationEntry, window: str = "") -> str:
        material = entry.context + "\n" + self.style_notes + "\n" + repr(sorted(self.glossary.items())) + self.cache_id
        # a translator that reads the neighbouring lines must not reuse a result made next to different ones
        return material + window if getattr(self.translator, "uses_context", False) else material

    def _one_line(self, entry, context, source_language, target_language) -> str:
        translator = self.translator

        def model(text):
            return translator.translate_with_context(
                [text], [context], source_language, target_language,
                glossary=self.glossary, style_notes=self.style_notes,
            )[0]

        def segmented():
            return translate_line(entry.source, target_language, model)

        mask = protect_placeholders(entry.source)
        if getattr(translator, "segment_placeholders", False) or not mask.tokens:
            return segmented()
        try:
            return mask.restore(model(mask.text))
        except ValueError:
            return segmented()

    def _translate_lines(self, entries, pending, source_language, target_language, progress) -> int:
        """Line by line for local models. Identical lines are translated once, several at a time if possible."""
        done: dict[tuple, str] = {}
        translated = finished = 0
        loader = getattr(self.translator, "load", None)
        if pending and getattr(self.translator, "workers", 1) > 1 and loader:
            loader()  # the device decides how many lines can run at once
        workers = max(1, getattr(self.translator, "workers", 1))
        uses_context = getattr(self.translator, "uses_context", False)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            for start in range(0, len(pending), workers):
                if self.cancel.is_set():
                    break
                group, running = [], {}
                for index, entry in pending[start:start + workers]:
                    window = self._context_window(entries, index)
                    key = (entry.source, entry.context, window if uses_context else "")
                    group.append((entry, window, key))
                    if key not in done and key not in running:
                        running[key] = pool.submit(
                            self._one_line, entry, readable(window)[-1500:], source_language, target_language)
                for entry, window, key in group:
                    try:
                        target = done[key] if key in done else running[key].result()
                    except ValueError:  # one bad line must not stop a whole local run
                        entry.status = "failed"
                    else:
                        done[key] = entry.target = target
                        entry.status = "translated" if target.strip() else "untranslated"
                        if self.memory and target.strip():
                            self.memory.put(entry.source, target, source_language, target_language,
                                            self._memory_context(entry, window))
                        translated += 1
                    finished += 1
                    if progress:
                        progress(finished, len(pending))
        return translated

    def _translate_batched(self, entries, pending, source_language, target_language, progress) -> int:
        """For engines that take many sentences at once: gather the pieces of a group of lines, then fill them in."""
        translator = self.translator
        done: dict[str, str] = {}
        translated = finished = 0
        for start in range(0, len(pending), translator.batch_size):
            if self.cancel.is_set():
                break
            group = pending[start:start + translator.batch_size]
            pieces: dict[str, None] = {}

            def collect(text):
                pieces[text] = None
                return text

            for _, entry in group:
                if entry.source not in done:
                    translate_line(entry.source, target_language, collect)
            results = dict(zip(pieces, translator.translate_many(
                list(pieces), source_language, target_language, glossary=self.glossary)))

            def lookup(text):
                if results[text] is None:
                    raise ValueError("empty or cut-off translation")
                return results[text]

            for index, entry in group:
                try:
                    target = done.get(entry.source) or translate_line(entry.source, target_language, lookup)
                except ValueError:
                    entry.status = "failed"
                else:
                    done[entry.source] = entry.target = target
                    entry.status = "translated" if target.strip() else "untranslated"
                    if self.memory and target.strip():
                        self.memory.put(entry.source, target, source_language, target_language,
                                        self._memory_context(entry, self._context_window(entries, index)))
                    translated += 1
                finished += 1
            if progress:
                progress(finished, len(pending))
        return translated

    def _translate_chat(self, entries, pending, source_language, target_language, progress) -> int:
        translated = finished = 0

        def finish(index, target):
            nonlocal translated, finished
            entry = entries[index]
            finished += 1
            if target is None:
                entry.status = "failed"
            else:
                entry.target, translated = target, translated + 1
                entry.status = "translated" if target.strip() else "untranslated"
                if self.memory and target.strip():
                    self.memory.put(entry.source, target, source_language, target_language,
                                    self._memory_context(entry, self._context_window(entries, index)))
            if progress:
                progress(finished, len(pending))

        translate_chat(entries, [index for index, _ in pending], self.translator, self.glossary, self.characters,
                       target_language, self.style_notes, self.cancel, finish)
        return translated

    def _translate_vn(self, entries, pending, source_language, target_language, progress) -> int:
        """The VN fine-tune reads the previous English lines, so lines are filled in story order."""
        translated = finished = 0

        def finish(index, target):
            nonlocal translated, finished
            entry = entries[index]
            finished += 1
            if target is None:
                entry.status = "failed"
            else:
                entry.target = target
                entry.status = "translated" if target.strip() else "untranslated"
                if self.memory and target.strip():
                    self.memory.put(entry.source, target, source_language, target_language,
                                    self._memory_context(entry, self._context_window(entries, index)))
                translated += 1
            if progress:
                progress(finished, len(pending))

        translate_scenes(entries, [index for index, _ in pending], self.translator, self.glossary,
                         source_language, target_language, self.cancel, finish)
        return translated

    def improve(self, flagged, source_language, target_language, progress=None, entries=None) -> tuple[int, int]:
        """Translate flagged lines again with a wider search; keep a new result only if it has fewer problems."""
        if getattr(self.translator, "scene_mode", False) and entries is not None:
            improved = finished = 0
            positions = {id(entry): index for index, entry in enumerate(entries)}

            def redo(index, new):
                nonlocal improved, finished
                entry = entries[index]
                finished += 1
                if new and entry.status != "edited":
                    before = check(entry.source, entry.target, self.glossary, target_language)
                    if len(check(entry.source, new, self.glossary, target_language)) < len(before):
                        entry.target, entry.status, improved = new, "translated", improved + 1
                if progress:
                    progress(finished, len(flagged))

            translate_chat(entries, sorted(positions[id(e)] for e in flagged), self.translator, self.glossary,
                           self.characters, target_language, self.style_notes, self.cancel, redo)
            return improved, finished
        if getattr(self.translator, "vn_format", False) and entries is not None:
            improved = finished = 0
            positions = {id(entry): index for index, entry in enumerate(entries)}

            def finish(index, new):
                nonlocal improved, finished
                entry = entries[index]
                finished += 1
                if new and entry.status != "edited":
                    before = check(entry.source, entry.target, self.glossary, target_language)
                    if len(check(entry.source, new, self.glossary, target_language)) < len(before):
                        entry.target, entry.status = new, "translated"
                        improved += 1
                if progress:
                    progress(finished, len(flagged))

            translate_scenes(entries, sorted(positions[id(e)] for e in flagged), self.translator, self.glossary,
                             source_language, target_language, self.cancel, finish, beam=8)
            return improved, finished

        translator, improved, finished = self.translator, 0, 0
        for start in range(0, len(flagged), translator.batch_size):
            if self.cancel.is_set():
                break
            group = flagged[start:start + translator.batch_size]
            pieces: dict[str, None] = {}

            def collect(text):
                pieces[text] = None
                return text

            for entry in group:
                translate_line(entry.source, target_language, collect)
            results = dict(zip(pieces, translator.translate_many(
                list(pieces), source_language, target_language, glossary=self.glossary, beam=5)))
            for entry in group:
                finished += 1
                if entry.status == "edited":
                    continue
                try:
                    new = translate_line(entry.source, target_language, lambda text: results[text] or "")
                except KeyError:
                    continue
                before = check(entry.source, entry.target, self.glossary, target_language)
                after = check(entry.source, new, self.glossary, target_language)
                if new.strip() and len(after) < len(before):
                    entry.target, entry.status, improved = new, "translated", improved + 1
            if progress:
                progress(finished, len(flagged))
        return improved, finished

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
            cached = self.memory.get(entry.source, source_language, target_language, self._memory_context(entry, self._context_window(entries, index))) if self.memory else None
            if cached:
                entry.target = cached
                entry.status = "translated"
                cache_hits += 1
            else:
                pending.append((index, entry))

        if getattr(self.translator, "line_based", False):
            if getattr(self.translator, "scene_mode", False):
                run = self._translate_chat
            elif getattr(self.translator, "vn_format", False):
                run = self._translate_vn
            elif hasattr(self.translator, "translate_many"):
                run = self._translate_batched
            else:
                run = self._translate_lines
            count = run(entries, pending, source_language, target_language, progress)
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
