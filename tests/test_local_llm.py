from kotobridge import local_llm
from kotobridge.models import TranslationEntry
from kotobridge.translation import TranslationService


class FakeLlama:
    metadata = {}

    def create_completion(self, prompt, **kwargs):
        text = "" if "Japanese: BAD" in prompt else "<think>x</think> Hello"
        return {"choices": [{"text": text}], "usage": {"completion_tokens": 1}}


def test_gguf_translates_and_skips_a_bad_line(monkeypatch):
    monkeypatch.setattr(local_llm, "load_model", lambda *a: FakeLlama())
    entries = [TranslationEntry.build(t, "a.ks", [i], "Dialogue") for i, t in enumerate(["BAD", "やあ"])]
    TranslationService(local_llm.GGUFTranslator("m.gguf")).translate_entries(entries, "JA", "EN-US")
    assert [(e.target, e.status) for e in entries][1] == ("Hello", "translated")
    assert entries[0].status == "failed"
    assert local_llm.chrf("same", "same") == 100
