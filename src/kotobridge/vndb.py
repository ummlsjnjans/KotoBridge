"""Character names for a game from vndb.org (only the title is sent)."""
from __future__ import annotations

import re

import requests

API = "https://api.vndb.org/kana"


def _query(endpoint: str, body: dict) -> list[dict]:
    reply = requests.post(f"{API}/{endpoint}", json=body, timeout=30)
    reply.raise_for_status()
    return reply.json()["results"]


def name_pairs(original: str, romanized: str) -> dict[str, str]:
    """Full name plus, when both have the same number of parts, family and given name separately."""
    japanese, english = original.split(), romanized.split()
    if not japanese or not english:
        return {}
    pairs = {"".join(japanese): romanized, original: romanized}
    if len(japanese) == len(english) > 1:
        pairs.update(zip(japanese, english))
    return pairs


def vn_id(text: str) -> str | None:
    """The game id in a VNDB link or typed id such as v12345, else None."""
    match = re.fullmatch(r"(?:https?://)?(?:www\.)?(?:vndb\.org/)?(v\d+)(?:[/?#.].*)?", text.strip())
    return match[1] if match else None


def search(title: str) -> list[tuple[str, str]]:
    if vn_id(title):
        return [(vn_id(title), "Linked game")]
    return [(item["id"], item["title"]) for item in _query(
        "vn", {"filters": ["search", "=", title], "fields": "title", "sort": "searchrank", "results": 8})]


def _sex(item: dict) -> str:
    value = item.get("sex") or item.get("gender")
    if isinstance(value, list):
        value = value[0] if value else None
    return {"m": "male", "f": "female"}.get(value, "")


def characters(vn_id: str) -> tuple[dict[str, str], dict[str, str]]:
    """(Japanese name -> English, Japanese name -> female/male) for one game."""
    query = {"filters": ["vn", "=", ["id", "=", vn_id]], "results": 100}
    try:
        results = _query("character", {**query, "fields": "name,original,sex"})
    except requests.HTTPError:  # older API versions call the field gender
        results = _query("character", {**query, "fields": "name,original,gender"})
    names: dict[str, str] = {}
    sexes: dict[str, str] = {}
    for item in results:
        if item.get("original") and item.get("name"):
            pairs = name_pairs(item["original"], item["name"])
            names.update(pairs)
            if _sex(item):
                sexes.update(dict.fromkeys(pairs, _sex(item)))
    return names, sexes
