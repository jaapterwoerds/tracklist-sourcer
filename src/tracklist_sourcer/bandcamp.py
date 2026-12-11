"""Search Bandcamp for tracks."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import httpx

from .matching import base_title, normalize, score, title_variants
from .tracklist import Track

SEARCH_URL = "https://bandcamp.com/api/bcsearch_public_api/1/autocomplete_elastic"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
)


@dataclass(frozen=True)
class BandcampTrack:
    id: int
    name: str
    artist: str
    album: str | None
    url: str

    def __str__(self) -> str:
        return f"{self.artist} - {self.name}"


@dataclass
class Match:
    track: Track
    best: BandcampTrack | None = None
    confidence: float = 0.0
    alternatives: list[tuple[BandcampTrack, float]] = field(default_factory=list)


class BandcampClient:
    def __init__(self, *, delay: float = 0.4, timeout: float = 15.0):
        self._delay = delay
        self._last = 0.0
        self._http = httpx.Client(
            timeout=timeout,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            follow_redirects=True,
        )

    def __enter__(self) -> BandcampClient:
        return self

    def __exit__(self, *exc) -> None:
        self._http.close()

    def _throttle(self) -> None:
        wait = self._last + self._delay - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()

    def search_tracks(self, query: str) -> list[BandcampTrack]:
        self._throttle()
        resp = self._http.post(
            SEARCH_URL,
            json={"search_text": query, "search_filter": "t", "full_page": False, "fan_id": None},
        )
        resp.raise_for_status()
        results = (resp.json().get("auto") or {}).get("results") or []
        tracks = []
        for r in results:
            if r.get("type") != "t" or not r.get("item_url_path"):
                continue
            tracks.append(
                BandcampTrack(
                    id=int(r["id"]),
                    name=r.get("name") or "",
                    artist=r.get("band_name") or "",
                    album=r.get("album_name"),
                    url=r["item_url_path"],
                )
            )
        return tracks

    def find(self, track: Track) -> Match:
        """Search with a couple of query variants and keep the best-scoring results."""
        # Verbatim first (keeps apostrophes and remix names, which Bandcamp search
        # needs), without "[Label - Cat no]" blocks, which make it find nothing.
        variants = title_variants(track.title)
        queries = [f"{track.artist} {t}" for t in variants] + [
            f"{normalize(track.artist)} {base_title(t)}" for t in variants
        ]
        seen: dict[int, tuple[BandcampTrack, float]] = {}
        for query in dict.fromkeys(queries):  # de-duplicate, keep order
            for result in self.search_tracks(query):
                if result.id not in seen:
                    seen[result.id] = (
                        result,
                        score(track.artist, track.title, result.artist, result.name),
                    )
            if seen and max(s for _, s in seen.values()) >= 0.9:
                break
        ranked = sorted(seen.values(), key=lambda x: x[1], reverse=True)
        if not ranked:
            return Match(track=track)
        best, confidence = ranked[0]
        return Match(track=track, best=best, confidence=confidence, alternatives=ranked[1:5])
