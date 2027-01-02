import struct
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from kotobridge.gguf_info import engine_for
from kotobridge.memory import TranslationMemory
from kotobridge.models import TranslationEntry
from kotobridge.quality import check
from kotobridge.translation import TranslationService
from kotobridge.vn_text import translate_line
from kotobridge.vntl import model_input
from kotobridge.vndb import name_pairs, vn_id
from kotobridge import auto, server_llm
from kotobridge.terms_match import mentions
from kotobridge.vn_format import pick_glossary
import requests
from kotobridge.furigana import names_from_furigana, romaji
from kotobridge.ai_review import review_entry
from kotobridge import autotune
from kotobridge.autotune import reshape
from kotobridge.terms import find_terms
from kotobridge.import_lines import fill
from kotobridge.ct2 import CT2Translator


def _text(value: str) -> bytes:
    raw = value.encode()
    return struct.pack("<Q", len(raw)) + raw


def _gguf(path: Path, architecture: str, tensors: list[str], tokens: list[str]) -> str:
    data = b"GGUF" + struct.pack("<IQQ", 3, len(tensors), 2)
    data += _text("general.architecture") + struct.pack("<I", 8) + _text(architecture)
    data += _text("tokenizer.ggml.tokens") + struct.pack("<IIQ", 9, 8, len(tokens)) + b"".join(map(_text, tokens))
    for name in tensors:
        data += _text(name) + struct.pack("<IQIQ", 1, 1, 0, 0)
    path.write_bytes(data)
    return str(path)


def test_engine_is_chosen_from_the_header(tmp_path):
    assert engine_for(_gguf(tmp_path / "a", "t5gemma2", ["x"], ["a"])) == "voxnexus"
    assert engine_for(_gguf(tmp_path / "b", "llama", ["output_norm.weight"], ["a"])) == "llama"


def test_broken_conversion_is_explained(tmp_path):
    with pytest.raises(RuntimeError, match="VoxNexus"):
        engine_for(_gguf(tmp_path / "c", "gemma", ["token_embd.weight"], ["<src=jpn_Jpan>"]))
    (tmp_path / "d").write_bytes(b"GGUF\x03")
    with pytest.raises(RuntimeError, match="not a complete GGUF"):
        engine_for(str(tmp_path / "d"))


@pytest.mark.parametrize("source, expected", [
    ("「やあ」", "“EN”"),
    ("「……！？」", "“......!?”"),
    ("{b}やあ{/b}", "{b}EN{/b}"),
    ("やあ[name]", "EN[name]"),
    ("「やあ[name]」", "“EN[name]”"),
])
def test_tags_quotes_and_punctuation_stay_out_of_the_model(source, expected):
    assert translate_line(source, "EN-US", lambda _text: "EN") == expected


class LineModel:
    max_batch_size = 1
    line_based = True
    segment_placeholders = True

    def __init__(self):
        self.calls = []

    def translate_with_context(self, texts, contexts, source, target, glossary=None, style_notes=""):
        self.calls.extend(texts)
        return ["Hi"]


def test_parallel_lines_keep_their_order():
    class Parallel(LineModel):
        workers = 3

        def translate_with_context(self, texts, contexts, source, target, glossary=None, style_notes=""):
            time.sleep(0.01 if texts[0] == "a0" else 0)
            return [texts[0].upper()]

    entries = [TranslationEntry.build(f"a{i}", "a.ks", [i], "Dialogue") for i in range(8)]
    assert TranslationService(Parallel()).translate_entries(entries, "JA", "EN-US")[0] == 8
    assert [entry.target for entry in entries] == [f"A{i}" for i in range(8)]


def test_ct2_model_gets_the_reference_input_format(tmp_path, monkeypatch):
    for name in ("model.bin", "tokenizer.json"):
        (tmp_path / name).write_text("x")
    (tmp_path / "config.json").write_text("{}")
    seen = []

    class Tokenizer:
        def token_to_id(self, token):
            return 1

        def encode(self, text, add_special_tokens):
            return SimpleNamespace(tokens=[text])

        def decode(self, ids, skip_special_tokens):
            return "Hi"

    class Model:
        def translate_batch(self, batch, **_):
            seen.extend(batch)
            return [SimpleNamespace(hypotheses=[["Hi"]])]

    translator = CT2Translator(str(tmp_path / "model.bin"))
    monkeypatch.setattr(translator, "load", lambda: (Model(), Tokenizer(), {}))
    assert translator.translate(["a\nb"], "JA", "EN-US") == ["Hi"]
    assert seen == [["<bos>", "<src=jpn_Jpan>", "<tgt=eng_Latn>", "a b", "<eos>"]]


def test_repeated_lines_are_translated_once_and_progress_completes(tmp_path):
    model, seen = LineModel(), []
    memory = TranslationMemory(tmp_path / "m.sqlite3")
    entries = [TranslationEntry.build("やあ", "a.ks", [i], "Dialogue") for i in range(3)]
    TranslationService(model, memory).translate_entries(entries, "JA", "EN-US", progress=lambda *a: seen.append(a))
    memory.close()
    assert model.calls == ["やあ"]
    assert [entry.target for entry in entries] == ["Hi"] * 3
    assert seen[-1] == (3, 3)


def test_checks_flag_bad_lines_and_pass_good_ones():
    assert check("今日は雨だ。", "It is raining today.") == []
    assert "Japanese left in the translation" in check("雨だ", "It is 雨")
    assert "repeats itself" in check("雨だ", "no no no no no no")
    assert "question lost" in check("雨？", "Rain.")
    assert "name/term missing: Kanna" in check("栞奈だ", "It's Hana.", {"栞奈": "Kanna"})
    assert translate_line("ドキドキ……", "EN-US", lambda _: "EN") == "*ba-dump ba-dump*"


def test_batched_engine_translates_a_group_in_one_call():
    class Batched(LineModel):
        batch_size = 16
        calls = []

        def translate_many(self, texts, source, target, glossary=None, beam=0):
            self.calls.append(list(texts))
            return [None if t == "bad" else t.upper() for t in texts]

    model = Batched()
    entries = [TranslationEntry.build(s, "a.ks", [i], "Dialogue") for i, s in enumerate(["ab", "「cd」", "ab", "bad"])]
    TranslationService(model).translate_entries(entries, "JA", "EN-US")
    assert model.calls == [["ab", "cd", "bad"]]
    assert [e.target for e in entries] == ["AB", "“CD”", "AB", ""]
    assert entries[3].status == "failed"


def test_vn_model_gets_previous_english_lines_like_the_notebook():
    class VN:
        vn_format, line_based, batch_size, seen = True, True, 8, []

        def translate_many(self, texts, source, target, glossary=None, beam=0):
            self.seen.extend(texts)
            return ["Morning." if "おはよう" in t else "Sakuno" if t.startswith("桜乃") else "Yes." for t in texts]

    entries = [TranslationEntry.build("「おはよう」", "a", [0], "Dialogue · Speaker: 桜乃"),
               TranslationEntry.build("はい", "a", [1], "Dialogue")]
    TranslationService(VN(), glossary={"桜乃": "Sakuno"}).translate_entries(entries, "JA", "EN-US")
    assert VN.seen == ["SPK:Sakuno | CTX: | G:桜乃=Sakuno || JA:「おはよう」",
                       "SPK: | CTX:Sakuno: Morning. | G: || JA:はい"]
    assert [e.target for e in entries] == ["Morning.", "Yes."]


def test_vntl_prompt_is_turned_into_the_training_input():
    prompt = ("<<METADATA>>\nName: Sato Hana (佐藤 花) | Gender: Female\n<<TRANSLATE>>\n<<JAPANESE>>\nやあ\n"
              "<<ENGLISH>>\nHi.</s>\n<<JAPANESE>>\n花「元気？」\n<<ENGLISH>>\n")
    assert model_input(prompt) == ("SPK:Hana | CTX:Hi. | G:花=Hana || JA:「元気？」", "[Hana]: ")


def test_ai_review_changes_words_but_never_codes():
    class Reviewer:
        def _ask(self, system, user):
            return "Better." if "やあ" in user else "Bye."

    entries = [TranslationEntry.build("やあ\\a\\6\nまたね\\a\\6", "a", [0], "Dialogue")]
    entries[0].target = "Yo.\\a\\6\nBye.\\a\\6"
    assert review_entry(Reviewer(), entries, 0, {}) == "Better.\\a\\6\nBye.\\a\\6"


def test_vndb_names_are_split_into_family_and_given():
    assert name_pairs("芦原 栞奈", "Ashihara Kanna") == {
        "芦原栞奈": "Ashihara Kanna", "芦原 栞奈": "Ashihara Kanna", "芦原": "Ashihara", "栞奈": "Kanna"}


@pytest.mark.parametrize("speed, width", [("fast", 1), ("balanced", 2), ("best", 4)])
def test_speed_setting_and_identical_lines_decoded_once(tmp_path, monkeypatch, speed, width):
    for name in ("model.bin", "tokenizer.json"):
        (tmp_path / name).write_text("x")
    (tmp_path / "config.json").write_text("{}")
    calls = []

    class Tokenizer:
        def token_to_id(self, token):
            return 1

        def encode(self, text, add_special_tokens):
            return SimpleNamespace(tokens=[text])

        def decode(self, ids, skip_special_tokens):
            return "Hi"

    class Model:
        def translate_batch(self, batch, **options):
            calls.append((len(batch), options["beam_size"]))
            return [SimpleNamespace(hypotheses=[["Hi"]]) for _ in batch]

    translator = CT2Translator(str(tmp_path / "model.bin"), speed=speed)
    monkeypatch.setattr(translator, "load", lambda: (Model(), Tokenizer(), {}))
    assert translator.translate_many(["a", "a", "b"], "JA", "EN-US") == ["Hi"] * 3
    assert calls == [(2, width)]


def test_reshape_keeps_only_the_newest_context():
    full = "SPK:Sakuno | CTX:a / b / c | G:x=y || JA:はい"
    assert reshape(full, 1, "bare") == "SPK:Sakuno | CTX:c | G:x=y || JA:はい"
    assert reshape("JA: はい", 0, "bare") == "はい"


def test_autotune_picks_the_setting_that_scores_best():
    class Model:
        vn_format, context_lines, fixed_beam, plain = True, 5, 0, "bare"

        def translate_many(self, texts, source, target):
            return ["Hello there." if self.fixed_beam == 2 else "No." for _ in texts]

    model = Model()
    results = autotune.run(model, [("やあ", "Hello there.", "")])
    assert autotune.winner(results)["recipe"]["beam"] == 2


def test_names_are_found_by_honorific_and_common_words_are_not():
    entries = [TranslationEntry.build("栞奈ちゃんとお兄ちゃんはアパートだ。", "a", [i], "Dialogue") for i in range(5)]
    assert [term for term, _ in find_terms(entries)] == ["栞奈"]


def test_import_fills_only_complete_blocks_and_keeps_codes():
    block = TranslationEntry.build("　やあ\\a\\6\nまたね\\a\\6", "a", [0], "Dialogue")
    partial = TranslationEntry.build("やあ\\a\\6\n知らない\\a\\6", "a", [1], "Dialogue")
    assert fill([block, partial], {"やあ": "Hi.", "またね": "Bye."}) == 1
    assert block.target == "　Hi.\\a\\6\nBye.\\a\\6" and block.status == "edited" and not partial.target


def test_autotune_refines_the_winner_and_rechecks_it():
    class Model:
        vn_format, context_lines, fixed_beam, plain = True, 5, 0, "bare"
        pool, length_penalty, repeat = 0, 1.1, 1.0

        def translate_many(self, texts, source, target):
            return ["Hello there." if self.pool == 16 else "Hello." for _ in texts]

    rows = [("やあ", "Hello there.", "")]
    results = autotune.run(Model(), rows, check=rows)
    best = autotune.winner(results)
    assert best["recipe"]["pool"] == 16 and best["checked"]


def test_chat_model_translates_a_scene_and_is_asked_again_for_skipped_lines():
    class Chat:
        line_based, scene_mode, calls = True, True, []

        def chat(self, system, user, max_tokens):
            self.calls.append((system, user))
            if len(self.calls) == 1:
                return "<think>x</think>\n1. [Sakuno] Morning."
            return "1. Yes."

    entries = [TranslationEntry.build("おはよう\\a\\6", "a", [0], "Dialogue · Speaker: 桜乃"),
               TranslationEntry.build("はい", "a", [1], "Dialogue")]
    service = TranslationService(Chat(), glossary={"桜乃": "Sakuno"}, characters={"桜乃": "female"})
    assert service.translate_entries(entries, "JA", "EN-US")[0] == 2
    assert [e.target for e in entries] == ["Morning.\\a\\6", "Yes."]
    assert "Sakuno (female)" in Chat.calls[0][0] and "1. [Sakuno] おはよう\n2. はい" in Chat.calls[0][1]


def test_full_names_are_read_from_furigana():
    entry = TranslationEntry.build("\\a\\1水本\nみずもと\\0\\a\\1杏理\nあんり\\0がいた。\\a\\1贅沢\nぜいたく\\0だ", "a", [0], "Dialogue")
    assert names_from_furigana([entry]) == {"水本杏理": "Mizumoto Anri", "水本": "Mizumoto", "杏理": "Anri"}
    assert [romaji(k) for k in ("きょうこ", "しゅんじ", "まっちゃ")] == ["Kyouko", "Shunji", "Matcha"]


@pytest.mark.parametrize("text, expected", [
    ("https://vndb.org/v12345", "v12345"), ("vndb.org/v7/chars", "v7"), ("v99", "v99"), ("Kamiyu", None)])
def test_vndb_link_or_id(text, expected):
    assert vn_id(text) == expected


def test_one_kanji_name_needs_an_honorific():
    assert mentions("百", "百ちゃんだ") and not mentions("百", "百回")
    assert check("百回見た", "I saw it a hundred times.", {"百": "Momo"}) == []
    assert pick_glossary("百回", None, {"百": "Momo"}) == {}
    assert pick_glossary("はい", "百", {"百": "Momo"}) == {"百": "Momo"}


def test_names_are_added_without_replacing_the_users_and_offline_is_fine(monkeypatch):
    def offline(*_):
        raise requests.ConnectionError()

    monkeypatch.setattr(auto.vndb, "search", offline)
    entry = TranslationEntry.build("\\a\\1水本\nみずもと\\0\\a\\1杏理\nあんり\\0だ", "a", [0], "Dialogue")
    project = SimpleNamespace(entries=[entry], project_name="x", glossary={"杏理": "Annie"}, characters={})
    assert auto.add_names(project) == 2
    assert project.glossary["杏理"] == "Annie" and project.glossary["水本"] == "Mizumoto"


def test_api_key_is_sent_and_rate_limits_are_retried(monkeypatch):
    seen, waits = [], []

    def post(url, timeout, headers, json):
        seen.append(headers)
        status = 429 if len(seen) == 1 else 200
        return SimpleNamespace(status_code=status, raise_for_status=lambda: None,
                               json=lambda: {"choices": [{"message": {"content": "Hi"}}]})

    monkeypatch.setattr(server_llm.requests, "post", post)
    monkeypatch.setattr(server_llm.time, "sleep", waits.append)
    assert server_llm.ServerTranslator("https://x/v1", "m", "k")._ask("s", "u") == "Hi"
    assert seen == [{"Authorization": "Bearer k"}] * 2 and waits == [5]
    with pytest.raises(ValueError):
        server_llm.ServerTranslator("http://example.com/v1", "m", "k")
