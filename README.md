# tracklist-sourcer

Give it a YouTube DJ set, get the tracks in your Bandcamp cart.

1. **Tracklist** — pulled with `yt-dlp` from the video description, chapters, or (as a
   fallback) the top comments. Whichever source yields the most tracks wins.
   Lines like `00:00 Artist - Title`, `[04:12] Artist – Title`, `01. Artist - Title`
   and `Artist - Title 15:20` are recognised; `ID - ID` entries are skipped.
   Radio-show style setlists without timestamps or numbers (e.g. Dave Clarke's
   White Noise) are picked up when they follow a `Tracklist:` / `Setlist:` /
   `Playlist:` header or form a block of 3+ consecutive lines, including
   `Artist - Title - Label` and `Artist "Title" (Label)` formats.
2. **Matching** — each track is searched on Bandcamp and fuzzy-scored on artist +
   title (handles label pages that name tracks `Artist - Title`, `feat.`, `(Original Mix)`,
   `[Label]` noise; a different remix is *not* auto-accepted). Confident matches are
   accepted; for the rest you pick from candidates or skip.
3. **Cart** — a real browser (Playwright, persistent profile) opens each track page,
   clicks *Buy Digital Track*, enters the minimum price and *Add to cart*. The browser
   stays open so you can review and check out.

## Development (Nix)

```sh
nix develop          # python + yt-dlp, httpx, rich, playwright, pytest, ruff
pytest
python -m tracklist_sourcer 'https://www.youtube.com/watch?v=…'
```

Or run without a shell: `nix run . -- 'https://www.youtube.com/watch?v=…'`.

Browsers: on Linux the shell points Playwright at nixpkgs' browsers. On macOS
nixpkgs has no Playwright browsers, so it drives your installed **Google Chrome**
(`TRACKLIST_SOURCER_BROWSER_CHANNEL=chrome`; override with `--browser-channel`).

## Usage

```sh
tracklist-sourcer URL                 # interactive: review matches, then fill the cart
tracklist-sourcer URL --dry-run -o matches.json   # just show/export matches
tracklist-sourcer URL --comments      # also look for tracklists in comments
tracklist-sourcer -f tracklist.txt    # tracklist from a text file instead
tracklist-sourcer URL -y              # non-interactive, only confident matches
tracklist-sourcer --open-browser      # open the profile to log in / check out later
```

Options: `--threshold 0.88` (auto-accept confidence), `--nyp-price 1.0` (amount for
name-your-price tracks with no minimum), `--max-price` (skip pricier tracks),
`--profile-dir` (default `~/.local/share/tracklist-sourcer/browser-profile`).

### Notes

- Bandcamp's cart is stored in browser cookies, so it lives in the tool's browser
  profile, not your everyday browser. Check out in the window the tool opens
  (log in there first via `--open-browser` if you want purchases in your collection).
  The cart persists between runs.
- Tracks that are only sold as part of an album, and free downloads, are skipped
  and reported.
- Prices are in each seller's currency.
