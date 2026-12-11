"""Stage 1 of the bank feed: read-only capture of Sage's bank feed screens.

The bot opens its OWN Chrome window (a separate profile kept in data/browser_profile,
so it stays logged in between runs). YOU log in and click to the bank feed screen.
The bot never clicks, types or changes anything - when you press Enter in PowerShell it
saves what is on screen: a full-page screenshot, the page HTML and the visible text.

Those captures are what the bank feed reader is then built and tested against.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from . import config

PROFILE_DIR = config.DATA_DIR / "browser_profile"   # holds the Sage login cookie - git-ignored
SAGE_START = "https://www.sage.com/en-gb/products/login/"   # Sage login page -> choose Sage Accounting; override with sage_login_url in rules


def slug(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", text or "").strip("-")
    return s[:50] or "page"


def save_capture(page, folder: Path, label: str) -> dict:
    """Save screenshot + HTML (+ every frame's HTML) + visible text of `page`. Returns what was saved."""
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{datetime.now():%H%M%S}-{slug(label)}"
    shot = folder / f"{stem}.png"
    page.screenshot(path=str(shot), full_page=True)
    html = folder / f"{stem}.html"
    html.write_text(page.content(), encoding="utf-8")
    frames = [f for f in page.frames if f != page.main_frame]
    for i, fr in enumerate(frames, 1):
        try:
            (folder / f"{stem}.frame{i}.html").write_text(fr.content(), encoding="utf-8")
        except Exception as e:                      # cross-site frames can refuse - note and move on
            (folder / f"{stem}.frame{i}.txt").write_text(f"could not read frame {fr.url}: {e}", encoding="utf-8")
    text = folder / f"{stem}.txt"
    text.write_text(f"URL: {page.url}\nTitle: {page.title()}\n\n" + page.inner_text("body"), encoding="utf-8")
    return {"screenshot": shot, "html": html, "text": text, "frames": len(frames), "url": page.url}


def run(client_key: str) -> Path:
    from playwright.sync_api import sync_playwright

    rules = config.load_rules(client_key)
    folder = config.OUTPUT_DIR / "feed captures" / f"{rules['short_name']} {datetime.now():%Y-%m-%d}"
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(str(PROFILE_DIR), headless=False,
                                                    viewport={"width": 1600, "height": 1000})
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        start = rules.get("sage_login_url") or SAGE_START
        if page.url in ("", "about:blank"):
            try:
                page.goto(start, timeout=30000)
            except Exception as e:
                print(f"(Couldn't open {start} by itself: {str(e)[:80]})")
        print(f"If the window is blank, click its address bar, type your usual Sage address and press Enter.")
        print(__doc__.split("\n\n")[1])
        print("\nIn the bot's Chrome window:")
        print(f"  1. Log in to Sage (spare account) and open {rules['client_name']}.")
        print("  2. Go to Banking -> the account -> its bank feed / 'to process' list.")
        print("  3. Scroll to the bottom so every line has loaded.")
        print("Then come back here, type a short label (e.g. 9771 feed) and press Enter.")
        print("Type q and Enter when you've captured everything.\n")
        n = 0
        while True:
            label = input("Label for this screen (q to finish): ").strip()
            if label.lower() == "q":
                break
            page = ctx.pages[-1]                     # the tab you're looking at
            saved = save_capture(page, folder, label or f"capture {n + 1}")
            n += 1
            print(f"  saved: {saved['screenshot'].name} (+ html, text, {saved['frames']} frame(s))  {saved['url']}")
        ctx.close()
    print(f"\n{n} screen(s) saved in: {folder}")
    return folder
