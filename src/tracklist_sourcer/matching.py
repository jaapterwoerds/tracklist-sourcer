"""Fuzzy matching between tracklist entries and Bandcamp search results."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

# Noise that DJ tracklists add but Bandcamp titles usually don't (or vice versa).
_NOISE = re.compile(
    r"\((?:original|extended|club)(?: mix)?\)|\[[^\]]*\]|\b(?:original|extended) mix\b",
    re.IGNORECASE,
)
_FEAT = re.compile(r"\s*[\(\[]?\b(?:feat|ft|featuring)\b\.?.*?(?:[\)\]]|$)", re.IGNORECASE)
_PARENS = re.compile(r"\([^)]*\)")
# [Label - Cat no] blocks, including an unclosed one at the end of the string.
_BRACKETS = re.compile(r"\[[^\]]*(?:\]|$)")
_NON_WORD = re.compile(r"[^\w\s]")
_SPACES = re.compile(r"\s+")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.casefold().replace("&", " and ")
    text = _NOISE.sub(" ", text)
    text = _FEAT.sub(" ", text)
    text = _NON_WORD.sub(" ", text)
    return _SPACES.sub(" ", text).strip()


def base_title(title: str) -> str:
    """Title without remix/version info in parentheses, for search queries."""
    return normalize(_PARENS.sub(" ", _NOISE.sub(" ", title))) or normalize(title)


def similarity(a: str, b: str) -> float:
    a, b = normalize(a), normalize(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ratio = SequenceMatcher(None, a, b).ratio()
    # Token containment helps with "Artist A, Artist B" vs "Artist A" etc.
    # Only for multi-word strings, otherwise "Love" would match "Love Is Gone".
    ta, tb = set(a.split()), set(b.split())
    if min(len(ta), len(tb)) < 2:
        return ratio
    containment = len(ta & tb) / min(len(ta), len(tb))
    return max(ratio, 0.9 * containment)


def split_artist_title(name: str) -> tuple[str | None, str]:
    """Label/compilation pages often name tracks 'Artist - Title'."""
    parts = re.split(r"\s+[-–—]\s+", name, maxsplit=1)
    if len(parts) == 2:
        return parts[0], parts[1]
    return None, name


def version(title: str) -> str:
    """Remix/version info from parentheses, e.g. 'makam orchestra drama remix'.

    '(Original Mix)', '(Extended)', '(feat. …)' and the like normalize away to ''.
    """
    title = _BRACKETS.sub(" ", title)
    return " ".join(v for v in (normalize(m) for m in _PARENS.findall(title)) if v)


def same_version(a: str, b: str) -> bool:
    va, vb = version(a), version(b)
    if not va or not vb:
        return va == vb
    return SequenceMatcher(None, va, vb).ratio() >= 0.8


def title_variants(title: str) -> list[str]:
    """The title itself plus, for 'Title - Label' style entries, the part before the dash."""
    title = _SPACES.sub(" ", _BRACKETS.sub(" ", title)).strip() or title
    parts = re.split(r"\s+[-–—]\s+", title, maxsplit=1)
    return [title, parts[0]] if len(parts) == 2 and parts[0] else [title]


def score(artist: str, title: str, result_artist: str, result_name: str) -> float:
    """Return a 0..1 confidence that a Bandcamp result is the requested track."""
    embedded_artist, result_title = split_artist_title(result_name)
    artist_score = similarity(artist, result_artist)
    if embedded_artist:
        artist_score = max(artist_score, similarity(artist, embedded_artist))

    title_combined = 0.0
    for variant in title_variants(title):
        base_score = similarity(base_title(variant), base_title(result_title))
        if same_version(variant, result_title):
            title_score = max(similarity(variant, result_title), base_score)
        else:
            # A matching base title with different remix info is a weaker match, so the
            # original mix doesn't get auto-accepted when the set played a remix (or
            # vice versa) -- even when one title's words contain the other's.
            title_score = 0.75 * base_score
        title_combined = max(title_combined, title_score)

    return 0.4 * artist_score + 0.6 * title_combined
