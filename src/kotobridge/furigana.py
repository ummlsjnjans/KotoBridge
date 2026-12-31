"""The script's own furigana says how names are read. Two readings side by side are a family and given name."""
from __future__ import annotations

import re

_GROUP = r"\\a\\1([\u4e00-\u9fff々]{1,4})\r?\n([\u3041-\u3096ー]{1,8})\\0"
_FULL_NAME = re.compile(_GROUP + _GROUP)

_KANA = dict(zip(
    "あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをんがぎぐげござじずぜぞだぢづでどばびぶべぼぱぴぷぺぽぁぃぅぇぉ",
    ("a i u e o ka ki ku ke ko sa shi su se so ta chi tsu te to na ni nu ne no ha hi fu he ho ma mi mu me mo ya yu yo "
     "ra ri ru re ro wa o n ga gi gu ge go za ji zu ze zo da ji zu de do ba bi bu be bo pa pi pu pe po a i u e o").split()))


def romaji(kana: str) -> str:
    out, double = "", False
    for index, char in enumerate(kana):
        if char == "っ":
            double = True
            continue
        if char in "ゃゅょ" and out.endswith("i"):
            vowel = {"ゃ": "a", "ゅ": "u", "ょ": "o"}[char]
            out = out[:-1] + ("" if out[:-1].endswith(("sh", "ch", "j")) else "y") + vowel
            continue
        if char == "ー":
            continue
        piece = _KANA.get(char, "")
        if double and piece:
            piece, double = ("t" if piece.startswith("ch") else piece[0]) + piece, False
        out += piece
    return out.capitalize()


def names_from_furigana(entries) -> dict[str, str]:
    names: dict[str, str] = {}
    for entry in entries:
        for family, family_kana, given, given_kana in _FULL_NAME.findall(entry.source):
            last, first = romaji(family_kana), romaji(given_kana)
            names.update({family + given: f"{last} {first}", family: last, given: first})
    return names
