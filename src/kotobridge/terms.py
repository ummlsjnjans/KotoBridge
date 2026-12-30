"""Find likely names and recurring terms in a script, so they can be given one spelling."""
from __future__ import annotations

import re
from collections import Counter

from kotobridge.segments import readable

_HONORIFIC = re.compile(r"([\u4e00-\u9fff]{1,4}|[\u30a1-\u30fa\u30fc]{2,10}|[\u3041-\u3096]{2,4})(?=さん|ちゃん|くん|君|先輩|せんぱい|様|先生|殿)")
_KATAKANA = re.compile(r"[\u30a1-\u30fa\u30fc]{3,12}")
# honorific or katakana words that are ordinary language, not names
_COMMON = set("兄 姉 母 父 嬢 客 姉貴 兄貴 爺 婆 お兄 お姉 お母 お父 おじ おば お嬢 お客 皆 みな あなた おまえ 神 王 お前 お爺 お婆 ご苦労 お疲れ "
              "アパート バイト テレビ ホント ダメ コト モノ ヤツ バカ ドア ベッド テーブル パンツ シャワー コンビニ "
              "レベル ハード サービス タイプ イメージ ゲーム メール スマホ デート クラス".split())


def find_terms(entries, minimum: int = 4, limit: int = 60) -> list[tuple[str, int]]:
    names, katakana = Counter(), Counter()
    for entry in entries:
        text = readable(entry.source)
        names.update(_HONORIFIC.findall(text))
        katakana.update(_KATAKANA.findall(text))
    found = {term: count for term, count in names.items() if count >= minimum and term not in _COMMON}
    for term, count in katakana.items():
        # katakana used very often and not an everyday word is usually a person or place
        if count >= minimum * 3 and term not in _COMMON and len(set(term.replace("ー", ""))) > 1:
            found[term] = max(count, found.get(term, 0))
    return sorted(found.items(), key=lambda kv: -kv[1])[:limit]
