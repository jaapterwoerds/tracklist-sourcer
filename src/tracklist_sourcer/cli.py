"""Command line interface."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

import httpx
from rich.console import Console
from rich.progress import Progress
from rich.prompt import Confirm, Prompt
from rich.table import Table

from .bandcamp import BandcampClient, BandcampTrack, Match
from .cart import CartResult, add_tracks_to_cart, default_browser_channel, default_profile_dir, open_browser
from .tracklist import Track, parse_tracklist
from .youtube import get_tracklist

console = Console()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tracklist-sourcer",
        description="Get the tracklist of a YouTube DJ set and add the tracks to your Bandcamp cart.",
    )
    p.add_argument("url", nargs="?", help="YouTube URL of the DJ set")
    p.add_argument("-f", "--tracklist-file", type=Path,
                   help="read the tracklist from a text file instead of YouTube ('Artist - Title' per line)")
    p.add_argument("--comments", action="store_true",
                   help="always scan YouTube comments for a tracklist (default: only when the description has none)")
    p.add_argument("--threshold", type=float, default=0.88,
                   help="match confidence (0-1) at which a Bandcamp result is accepted without asking (default 0.88)")
    p.add_argument("-y", "--yes", action="store_true",
                   help="non-interactive: accept confident matches, skip uncertain ones, don't ask for confirmation")
    p.add_argument("-n", "--dry-run", action="store_true", help="only show matches, don't touch the cart")
    p.add_argument("-o", "--export", type=Path, help="write tracklist + matches to a JSON file")
    p.add_argument("--nyp-price", type=float, default=1.0,
                   help="amount to pay for 'name your price' tracks with no minimum (default 1.00)")
    p.add_argument("--max-price", type=float, help="skip tracks whose minimum price is above this amount")
    p.add_argument("--profile-dir", type=Path, default=default_profile_dir(),
                   help="persistent browser profile holding your Bandcamp cart/login (default: %(default)s)")
    p.add_argument("--browser-channel", default=default_browser_channel(),
                   help="Playwright browser channel, e.g. 'chrome' (default: $TRACKLIST_SOURCER_BROWSER_CHANNEL "
                        "or bundled Chromium)")
    p.add_argument("--open-browser", action="store_true",
                   help="just open the browser profile on bandcamp.com (log in / check out later), then exit")
    return p


# --- steps -----------------------------------------------------------------


def load_tracks(args: argparse.Namespace) -> list[Track]:
    if args.tracklist_file:
        text = args.tracklist_file.read_text(encoding="utf-8")
        tracks = parse_tracklist(text) or parse_tracklist(text, require_marker=False)
        console.print(f"[bold]Tracklist[/] from {args.tracklist_file}: {len(tracks)} tracks")
        return tracks

    with console.status("Fetching YouTube metadata…"):
        result = get_tracklist(args.url, with_comments=args.comments)
    console.print(f"[bold]{result.title}[/] — {result.uploader or 'unknown uploader'}")
    console.print(f"Tracklist source: [cyan]{result.source}[/], {len(result.tracks)} tracks")
    return result.tracks


def show_tracks(tracks: list[Track]) -> None:
    table = Table(title="Tracklist", show_lines=False)
    table.add_column("#", justify="right")
    table.add_column("Time")
    table.add_column("Artist")
    table.add_column("Title")
    for i, t in enumerate(tracks, 1):
        style = "dim" if t.is_unknown else ""
        table.add_row(str(i), t.timestamp or "", t.artist, t.title, style=style)
    console.print(table)


def search(tracks: list[Track]) -> list[Match]:
    matches: list[Match] = []
    with BandcampClient() as client, Progress(console=console, transient=True) as progress:
        task = progress.add_task("Searching Bandcamp", total=len(tracks))
        for track in tracks:
            if track.is_unknown:
                matches.append(Match(track=track))
            else:
                try:
                    matches.append(client.find(track))
                except httpx.HTTPError as exc:
                    console.print(f"[red]Search failed for {track}: {exc}[/]")
                    matches.append(Match(track=track))
            progress.advance(task)
    return matches


def _confidence_style(c: float, threshold: float) -> str:
    return "green" if c >= threshold else "yellow" if c >= 0.6 else "red"


def resolve_uncertain(match: Match, index: int) -> BandcampTrack | None:
    """Ask the user to pick among candidates for a low-confidence match."""
    candidates = [(match.best, match.confidence), *match.alternatives]
    console.print(f"\n[bold]{index}. {match.track}[/] — no confident match. Candidates:")
    for i, (cand, conf) in enumerate(candidates, 1):
        album = f" [dim](on {cand.album})[/]" if cand.album else ""
        console.print(f"  {i}) {cand}{album}  [dim]{conf:.0%}  {cand.url}[/]")
    choice = Prompt.ask(
        "  Pick a number, or [bold]s[/] to skip",
        choices=[str(i) for i in range(1, len(candidates) + 1)] + ["s"],
        default="s",
        show_choices=False,
    )
    return None if choice == "s" else candidates[int(choice) - 1][0]


def select(matches: list[Match], *, threshold: float, interactive: bool) -> list[tuple[int, Match, BandcampTrack]]:
    selected: list[tuple[int, Match, BandcampTrack]] = []
    for i, m in enumerate(matches, 1):
        if m.best is None:
            continue
        if m.confidence >= threshold:
            selected.append((i, m, m.best))
        elif interactive:
            if pick := resolve_uncertain(m, i):
                selected.append((i, m, pick))
    return selected


def show_selection(matches: list[Match], selected: list[tuple[int, Match, BandcampTrack]], threshold: float) -> None:
    chosen = {i: bc for i, _, bc in selected}
    table = Table(title="Bandcamp matches")
    table.add_column("#", justify="right")
    table.add_column("Tracklist")
    table.add_column("Bandcamp")
    table.add_column("Conf.", justify="right")
    table.add_column("")
    for i, m in enumerate(matches, 1):
        if i in chosen:
            bc = chosen[i]
            conf = m.confidence if bc == m.best else next((c for t, c in m.alternatives if t == bc), 0.0)
            table.add_row(str(i), str(m.track), f"{bc}\n[dim]{bc.url}[/]",
                          f"[{_confidence_style(conf, threshold)}]{conf:.0%}[/]", "[green]✓[/]")
        else:
            reason = "ID" if m.track.is_unknown else ("not found" if m.best is None else "skipped")
            table.add_row(str(i), str(m.track), f"[dim]{reason}[/]", "", "[red]✗[/]")
    console.print(table)


def export(path: Path, matches: list[Match], selected: list[tuple[int, Match, BandcampTrack]]) -> None:
    chosen = {i: bc for i, _, bc in selected}
    data = [
        {
            "track": asdict(m.track),
            "best_match": asdict(m.best) if m.best else None,
            "confidence": round(m.confidence, 3),
            "selected": asdict(chosen[i]) if i in chosen else None,
        }
        for i, m in enumerate(matches, 1)
    ]
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    console.print(f"Wrote {path}")


def print_cart_result(r: CartResult) -> None:
    price = f" ({r.price:.2f})" if r.price is not None else ""
    icon = {"added": "[green]✓ added[/]", "skipped": "[yellow]– skipped[/]"}.get(r.status, "[red]✗ failed[/]")
    detail = f" [dim]{r.detail}[/]" if r.detail else ""
    console.print(f"{icon} {r.track}{price}{detail}")


def wait_for_enter() -> None:
    console.print(
        "\n[bold]The browser stays open[/] — review your cart (top right on any Bandcamp page) and check out there."
    )
    try:
        input("Press Enter here to close the browser… ")
    except (EOFError, KeyboardInterrupt):
        pass


# --- main ------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.open_browser:
        open_browser(profile_dir=args.profile_dir, channel=args.browser_channel,
                     url="https://bandcamp.com/login", wait_for_user=wait_for_enter)
        return 0

    if not args.url and not args.tracklist_file:
        build_parser().error("give a YouTube URL or --tracklist-file")

    interactive = not args.yes and sys.stdin.isatty()

    tracks = load_tracks(args)
    if not tracks:
        console.print("[red]No tracklist found.[/] Try --comments, or paste it into a file and use --tracklist-file.")
        return 1
    show_tracks(tracks)

    matches = search(tracks)
    selected = select(matches, threshold=args.threshold, interactive=interactive)
    show_selection(matches, selected, args.threshold)

    if args.export:
        export(args.export, matches, selected)
    if args.dry_run or not selected:
        if not selected:
            console.print("Nothing to add to the cart.")
        return 0

    if interactive:
        drop = Prompt.ask("Numbers to leave out (e.g. 3,7), or Enter to keep all", default="")
        drop_ids = {int(x) for x in drop.replace(" ", "").split(",") if x.isdigit()}
        selected = [s for s in selected if s[0] not in drop_ids]
        if not selected or not Confirm.ask(f"Add {len(selected)} tracks to your Bandcamp cart?", default=True):
            return 0

    results = add_tracks_to_cart(
        [bc for _, _, bc in selected],
        profile_dir=args.profile_dir,
        channel=args.browser_channel,
        nyp_price=args.nyp_price,
        max_price=args.max_price,
        on_result=print_cart_result,
        wait_for_user=wait_for_enter if interactive else None,
    )
    added = [r for r in results if r.status == "added"]
    total = sum(r.price or 0 for r in added)
    console.print(f"\n[bold]{len(added)}/{len(results)}[/] tracks added, ≈ {total:.2f} "
                  "[dim](prices are in each seller's currency)[/]")
    return 0 if added else 1


if __name__ == "__main__":
    raise SystemExit(main())
