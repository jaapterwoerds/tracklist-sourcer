"""Add tracks to the Bandcamp cart by driving a real browser.

Bandcamp's cart lives in the browser's cookies, so we use a persistent browser
profile: the cart survives between runs and you check out in that same browser
window (log in there if you want purchases in your collection).
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from playwright.sync_api import BrowserContext, Page, Playwright, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from .bandcamp import BandcampTrack


def default_profile_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "tracklist-sourcer" / "browser-profile"


def default_browser_channel() -> str | None:
    return os.environ.get("TRACKLIST_SOURCER_BROWSER_CHANNEL") or None


@dataclass
class CartResult:
    track: BandcampTrack
    status: str  # "added" | "skipped" | "failed"
    detail: str = ""
    price: float | None = None


def _launch(p: Playwright, profile_dir: Path, channel: str | None) -> BrowserContext:
    profile_dir.mkdir(parents=True, exist_ok=True)
    return p.chromium.launch_persistent_context(
        str(profile_dir),
        channel=channel,
        headless=False,
        no_viewport=True,
        args=["--start-maximized"],
    )


def _dismiss_cookie_banner(page: Page) -> None:
    button = page.get_by_role(
        "button", name=re.compile(r"^\s*(accept necessary only|reject all|accept all)\s*$", re.I)
    ).first
    try:
        button.click(timeout=1500)
    except PlaywrightTimeout:
        pass


def _tralbum_data(page: Page) -> dict:
    raw = page.locator("[data-tralbum]").first.get_attribute("data-tralbum", timeout=10_000)
    return json.loads(raw) if raw else {}


def _add_one(page: Page, track: BandcampTrack, *, nyp_price: float, max_price: float | None) -> CartResult:
    page.goto(track.url, wait_until="domcontentloaded")
    _dismiss_cookie_banner(page)

    data = _tralbum_data(page)
    if data.get("freeDownloadPage"):
        return CartResult(track, "skipped", "free download — grab it from the track page")

    minimum = float((data.get("current") or {}).get("minimum_price") or 0)
    price = minimum if minimum > 0 else nyp_price
    if max_price is not None and price > max_price:
        return CartResult(track, "skipped", f"price {price:.2f} above --max-price", price)

    buy = page.locator(".buy-link:visible", has_text=re.compile(r"buy digital track", re.I)).first
    try:
        buy.click(timeout=5000)
    except PlaywrightTimeout:
        return CartResult(track, "skipped", "not sold as a single track (album only?)")

    price_input = page.locator("#userPrice:visible").first
    try:
        price_input.fill(f"{price:.2f}", timeout=5000)
    except PlaywrightTimeout:
        return CartResult(track, "failed", "price field not found in buy dialog", price)

    add = page.locator("button:visible", has_text=re.compile(r"^\s*add to cart\s*$", re.I)).first
    try:
        with page.expect_response(lambda r: "/cart/cb" in r.url, timeout=10_000) as resp_info:
            add.click(timeout=5000)
    except PlaywrightTimeout:
        return CartResult(track, "failed", "no cart response after clicking 'Add to cart'", price)

    resp = resp_info.value
    if not resp.ok:
        return CartResult(track, "failed", f"cart request returned HTTP {resp.status}", price)
    return CartResult(track, "added", "", price)


def add_tracks_to_cart(
    tracks: Iterable[BandcampTrack],
    *,
    profile_dir: Path,
    channel: str | None = None,
    nyp_price: float = 1.0,
    max_price: float | None = None,
    on_result: Callable[[CartResult], None] | None = None,
    wait_for_user: Callable[[], None] | None = None,
) -> list[CartResult]:
    results: list[CartResult] = []
    with sync_playwright() as p:
        context = _launch(p, profile_dir, channel)
        page = context.pages[0] if context.pages else context.new_page()
        for track in tracks:
            try:
                result = _add_one(page, track, nyp_price=nyp_price, max_price=max_price)
            except Exception as exc:  # keep going with the rest of the tracklist
                result = CartResult(track, "failed", f"{type(exc).__name__}: {exc}")
            results.append(result)
            if on_result:
                on_result(result)

        # Reload the last page so the cart sidebar reflects everything added.
        if any(r.status == "added" for r in results):
            last_added = next(r for r in reversed(results) if r.status == "added")
            page.goto(last_added.track.url, wait_until="domcontentloaded")
        if wait_for_user:
            wait_for_user()
        context.close()
    return results


def open_browser(*, profile_dir: Path, channel: str | None, url: str, wait_for_user: Callable[[], None]) -> None:
    """Open the persistent profile (e.g. to log in or to check out later)."""
    with sync_playwright() as p:
        context = _launch(p, profile_dir, channel)
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(url, wait_until="domcontentloaded")
        wait_for_user()
        context.close()
