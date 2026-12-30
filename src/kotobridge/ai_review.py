"""Second pass: a chat model on this PC checks each draft message against the Japanese and corrects it."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from kotobridge.quality import check
from kotobridge.segments import readable, split_parts
from kotobridge.vn_scenes import previous_lines

SYSTEM = ("You are the editor of a visual novel translation from Japanese. Given the Japanese line and a draft, "
          "fix wrong meaning, wrong speaker or pronoun, missing parts and unnatural wording. "
          "Reply with the final line only. If the draft is already good, repeat it unchanged.")


def review_entry(reviewer, entries, index, glossary) -> str | None:
    """The improved translation of one entry, or None to keep the draft. Control codes are never touched."""
    entry = entries[index]
    source, target = split_parts(entry.source), split_parts(entry.target)
    words_source = [i for i in range(0, len(source), 2) if source[i].strip()]
    words_target = [i for i in range(0, len(target), 2) if target[i].strip()]
    if not words_source or len(words_source) != len(words_target):
        return None  # the messages cannot be matched up safely
    context = previous_lines(entries, index, glossary)
    for i, j in zip(words_source, words_target):
        japanese, draft = source[i].strip(), target[j].strip()
        terms = ", ".join(f"{k}={v}" for k, v in glossary.items() if k in japanese)
        user = (f"Earlier lines:\n{chr(10).join(context)}\n\nNames: {terms}\n"
                f"Japanese: {japanese}\nDraft: {draft}")
        try:
            answer = " ".join(reviewer._ask(SYSTEM, user).split())
        except ValueError:
            answer = draft
        if len(answer) > max(80, len(draft) * 3):  # an explanation, not a line
            answer = draft
        target[j] = target[j].replace(draft, answer)
        context = [*context, answer][-5:]
    new = "".join(target)
    if new == entry.target or len(check(entry.source, new, glossary)) > len(check(entry.source, entry.target, glossary)):
        return None
    return new


def review_all(reviewer, entries, wanted, glossary, cancel, progress, workers: int = 4) -> int:
    changed = finished = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for start in range(0, len(wanted), workers):
            if cancel.is_set():
                break
            group = wanted[start:start + workers]
            for index, new in zip(group, pool.map(lambda i: review_entry(reviewer, entries, i, glossary), group)):
                if new is not None:
                    entries[index].target, changed = new, changed + 1
                finished += 1
                progress(finished, len(wanted))
    return changed
