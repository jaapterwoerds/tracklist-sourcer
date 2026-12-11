"""Parse free-form tracklists (YouTube descriptions, comments, chapters, text files)."""

from __future__ import annotations

import re
from dataclasses import dataclass

TIMESTAMP = r"\d{1,2}(?::\d{2}){1,2}"

# "00:00", "[00:00]", "(1:02:03)", optionally followed by a separator like "-", "|", "."
LEADING_TIMESTAMP = re.compile(rf"^\s*[\[(]?(?P<ts>{TIMESTAMP})[\])]?\s*[-–—|:.)]?\s*")
TRAILING_TIMESTAMP = re.compile(rf"\s*[\[(]?(?P<ts>{TIMESTAMP})[\])]?\s*$")
# "1.", "01)", "#3", "12 -", "01 " (zero padded only, so "808 State" is left alone)
LEADING_NUMBER = re.compile(r"^\s*(?:#?\d{1,3}\s*(?:[.)]|[-–—]\s)|0\d\s)\s*")
# Any leading track number, to follow a numbered list past "09" ("10 Artist - Title").
SEQ_NUMBER = re.compile(r"^\s*#?(?P<n>\d{1,3})(?!\d)")
# Separators between artist and title. Spaces are required so "Jay-Z" is not split.
ARTIST_TITLE_SEP = re.compile(r"\s+[-–—]\s+|\s+[-–—](?=\S)|(?<=\S)[-–—]\s+")
UNKNOWN = re.compile(r"^\s*(?:id|\?+|unknown)\s*$", re.IGNORECASE)
# 'Artist "Title" [Label]' / 'Artist – “Title” (Label)'
QUOTED_TITLE = re.compile(r'^(?P<artist>.+?)\s*[-–—:]?\s*["“](?P<title>[^"”]+)["”]\s*(?P<rest>.*)$')
VERSION_INFO = re.compile(r"\b(?:remix|mix|edit|dub|version|rework|vip|bootleg)\b", re.IGNORECASE)
# A line introducing a tracklist: "Tracklist:", "Setlist", "Playlist White Noise 1068:", "TL:"
SECTION_HEADER = re.compile(
    r"^\W*(?:track\s*list(?:ing)?|set\s*list|play\s*list|tl)\b.{0,60}$", re.IGNORECASE
)
MIN_UNMARKED_RUN = 3


@dataclass(frozen=True)
class Track:
    artist: str
    title: str
    timestamp: str | None = None

    def __str__(self) -> str:
        return f"{self.artist} - {self.title}"

    @property
    def is_unknown(self) -> bool:
        """True for 'ID - ID' style placeholders that cannot be looked up."""
        return bool(UNKNOWN.match(self.artist) or UNKNOWN.match(self.title))


def parse_line(line: str, *, require_marker: bool = True) -> Track | None:
    """Parse a single tracklist line into a Track.

    With ``require_marker`` the line must start with a timestamp or a track number
    (or end with a timestamp). This keeps random description lines like
    "Follow me - instagram.com/..." out of the tracklist.
    """
    text = line.strip()
    if not text or "://" in text:
        return None

    timestamp = None
    has_marker = False

    if m := LEADING_TIMESTAMP.match(text):
        timestamp = m["ts"]
        text = text[m.end():]
        has_marker = True
    elif m := LEADING_NUMBER.match(text):
        text = text[m.end():]
        has_marker = True
        # Numbered lines sometimes carry a timestamp after the number: "01. [00:00] ..."
        if m := LEADING_TIMESTAMP.match(text):
            timestamp = m["ts"]
            text = text[m.end():]

    if m := TRAILING_TIMESTAMP.search(text):
        timestamp = timestamp or m["ts"]
        text = text[: m.start()]
        has_marker = True

    if require_marker and not has_marker:
        return None

    quoted = QUOTED_TITLE.match(text)
    if quoted and not ARTIST_TITLE_SEP.search(quoted["artist"]):
        artist, title = quoted["artist"].strip(), quoted["title"].strip()
        # Keep version info that follows the quotes, drop labels: 'X "Y" (Z Remix) [Label]'
        rest = re.findall(r"\(([^)]*)\)", quoted["rest"])
        version = next((r for r in rest if VERSION_INFO.search(r)), None)
        if version:
            title = f"{title} ({version})"
    else:
        parts = ARTIST_TITLE_SEP.split(text, maxsplit=1)
        if len(parts) != 2:
            return None
        artist, title = (p.strip(" \t\"'“”") for p in parts)
    if not artist or not title:
        return None
    return Track(artist=artist, title=title, timestamp=timestamp)


def _mark_numbered_sequence(lines: list[str]) -> list[str]:
    """Rewrite bare numbers that continue a numbered list into explicit markers.

    "01 A - B" … "09 C - D" are recognised as numbered, but "10 E - F" is not, since a
    bare number could be part of a name ("808 State"). When it is exactly one more
    than the previous line's number it's a track number, so turn it into "10. E - F".
    """
    out: list[str] = []
    prev: int | None = None
    for line in lines:
        m = None if LEADING_TIMESTAMP.match(line) else SEQ_NUMBER.match(line)
        n = int(m["n"]) if m else None
        if m and prev is not None and n == prev + 1 and not LEADING_NUMBER.match(line):
            line = f"{n}. {line[m.end():].strip()}"
        if m and (prev is not None and n == prev + 1 or LEADING_NUMBER.match(line)):
            prev = n
        else:
            prev = None
        out.append(line)
    return out


def _accepted_lines(lines: list[str]) -> list[Track | None]:
    """Decide which lines are tracks.

    A line counts when it has a timestamp/number marker, or when it is an unmarked
    'Artist - Title' line that is either inside a section introduced by a header
    ("Tracklist:", "Setlist:", …) or part of a run of consecutive such lines.
    """
    headers = [bool(SECTION_HEADER.match(line.strip())) for line in lines]
    marked = [None if h else parse_line(line) for h, line in zip(headers, lines)]
    unmarked = [
        None if h else m or parse_line(line, require_marker=False)
        for h, m, line in zip(headers, marked, lines)
    ]
    accepted: list[Track | None] = list(marked)

    in_section = False
    section_has_tracks = False
    section_is_marked = False  # timestamped/numbered list: don't mix in unmarked lines
    for i, line in enumerate(lines):
        stripped = line.strip()
        if headers[i]:
            in_section, section_has_tracks, section_is_marked = True, False, False
            continue
        if not in_section:
            continue
        if marked[i] is not None:
            section_has_tracks = section_is_marked = True
        elif unmarked[i] is not None and not section_is_marked:
            accepted[i] = unmarked[i]
            section_has_tracks = True
        if section_has_tracks and (not stripped or (marked[i] is None and accepted[i] is None)):
            in_section = False  # a blank line or other text after the list ends the section

    run: list[int] = []
    for i in [*range(len(lines)), None]:  # sentinel flushes the last run
        if i is not None and marked[i] is None and unmarked[i] is not None:
            run.append(i)
            continue
        if len(run) >= MIN_UNMARKED_RUN:
            for j in run:
                accepted[j] = unmarked[j]
        run = []
    return accepted


def parse_tracklist(text: str, *, require_marker: bool = True) -> list[Track]:
    """Parse every recognisable track line from a block of text, de-duplicated.

    With ``require_marker=False`` every 'Artist - Title' line counts (for text files
    that contain nothing but a tracklist).
    """
    lines = _mark_numbered_sequence(text.splitlines())
    if require_marker:
        candidates = _accepted_lines(lines)
    else:
        candidates = [parse_line(line, require_marker=False) for line in lines]

    tracks: list[Track] = []
    seen: set[tuple[str, str]] = set()
    for track in candidates:
        if track is None:
            continue
        key = (track.artist.casefold(), track.title.casefold())
        if key in seen:
            continue
        seen.add(key)
        tracks.append(track)
    return tracks


def tracks_from_chapters(chapters: list[dict]) -> list[Track]:
    """YouTube chapters are titled 'Artist - Title' in many DJ set uploads."""
    tracks = []
    for chapter in chapters or []:
        track = parse_line(chapter.get("title", ""), require_marker=False)
        if track is None:
            continue
        start = chapter.get("start_time")
        if start is not None:
            start = int(start)
            h, rem = divmod(start, 3600)
            m, s = divmod(rem, 60)
            track = Track(track.artist, track.title, f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}")
        tracks.append(track)
    return tracks
