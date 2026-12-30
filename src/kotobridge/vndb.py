"""Character names for a game from vndb.org (only the title is sent)."""
from __future__ import annotations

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


def search(title: str) -> list[tuple[str, str]]:
    return [(item["id"], item["title"]) for item in _query(
        "vn", {"filters": ["search", "=", title], "fields": "title", "sort": "searchrank", "results": 8})]


def characters(vn_id: str) -> dict[str, str]:
    names: dict[str, str] = {}
    for item in _query("character", {
            "filters": ["vn", "=", ["id", "=", vn_id]], "fields": "name,original", "results": 100}):
        if item.get("original") and item.get("name"):
            names.update(name_pairs(item["original"], item["name"]))
    return names
