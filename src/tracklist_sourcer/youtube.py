"""Fetch a YouTube video's metadata and locate its tracklist."""

from __future__ import annotations

from dataclasses import dataclass

from yt_dlp import YoutubeDL

from .tracklist import Track, parse_tracklist, tracks_from_chapters

MIN_TRACKS = 3


@dataclass
class VideoTracklist:
    title: str
    uploader: str | None
    source: str  # "description", "chapters", "comment by …" or "none"
    tracks: list[Track]


def fetch_video_info(
    url: str,
    *,
    with_comments: bool = False,
    max_comments: int = 300,
    max_replies_per_thread: int = 2,
) -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
    }
    if with_comments:
        opts["getcomments"] = True
        # Top-sorted comments; tracklists are usually top-level comments, so cap the
        # replies per thread -- otherwise a few busy threads eat the whole budget.
        # yt-dlp format: max-comments, max-parents, max-replies, max-replies-per-thread.
        opts["extractor_args"] = {
            "youtube": {
                "max_comments": [str(max_comments), "all", "all", str(max_replies_per_thread)],
                "comment_sort": ["top"],
            }
        }
    with YoutubeDL(opts) as ydl:
        return ydl.extract_info(url, download=False)


def extract_tracklist(info: dict) -> VideoTracklist:
    """Pick the best tracklist among description, chapters and comments."""
    candidates: list[tuple[str, list[Track]]] = [
        ("description", parse_tracklist(info.get("description") or "")),
        ("chapters", tracks_from_chapters(info.get("chapters") or [])),
    ]
    for comment in info.get("comments") or []:
        tracks = parse_tracklist(comment.get("text") or "")
        if len(tracks) >= MIN_TRACKS:
            author = comment.get("author") or "unknown"
            candidates.append((f"comment by {author}", tracks))

    source, tracks = max(candidates, key=lambda c: len(c[1]))
    if not tracks:
        source = "none"
    return VideoTracklist(
        title=info.get("title") or "",
        uploader=info.get("uploader"),
        source=source,
        tracks=tracks,
    )


def get_tracklist(url: str, *, with_comments: bool = False) -> VideoTracklist:
    info = fetch_video_info(url, with_comments=with_comments)
    result = extract_tracklist(info)
    if len(result.tracks) < MIN_TRACKS and not with_comments:
        # Little or nothing in description/chapters: also scan the top comments.
        info = fetch_video_info(url, with_comments=True)
        with_comments_result = extract_tracklist(info)
        if len(with_comments_result.tracks) > len(result.tracks):
            result = with_comments_result
    return result
