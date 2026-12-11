"""Read the bank-feed-capture.md that Claude in Chrome writes into feed lines + what was actually done."""
from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .feed_suggest import FeedLine

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


@dataclass
class Actual:
    how: str = ""            # Created / Matched / Transferred / "" (still waiting)
    processed_on: str = ""   # YYYY-MM-DD
    type: str = ""           # Supplier Payment, Purchase Invoice, Bank Transfer, ...
    contact: str = ""        # contact, or "A → B" for transfers
    ledger: str = ""
    vat: str = ""


def _money(cell: str) -> float:
    c = cell.replace("£", "").replace(",", "").strip()
    return float(c) if re.fullmatch(r"-?\d+(\.\d+)?", c) else 0.0


def _date(cell: str) -> str:
    cell = cell.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cell):
        return cell
    for fmt in ("%a %d %b %Y", "%d %b %Y", "%a %b %d, %Y"):
        try:
            return datetime.strptime(cell, fmt).date().isoformat()
        except ValueError:
            pass
    return ""


def _clean(cell: str) -> str:
    return html.unescape(cell.strip().strip("`")).replace("\\|", "|").strip()


def _split_row(line: str) -> list[str]:
    parts = re.split(r"(?<!\\)\|", line.strip())
    return [p for p in parts[1:-1]]


def parse(path: Path) -> list[tuple[FeedLine, Actual]]:
    out = []
    account, header = "9771", None
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        if raw.startswith("#"):
            low = raw.lower()
            if "capital on tap" in low:
                account = "COT"
            elif "9771" in low:
                account = "9771"
            header = None
            continue
        if not raw.startswith("|"):
            header = None
            continue
        cells = [_clean(c) for c in _split_row(raw)]
        if header is None:
            header = [c.lower() for c in cells]
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        if not any("bank description" in h for h in header):
            continue
        row = dict(zip(header, cells))
        get = lambda *names: next((row[h] for h in header for n in names if h.startswith(n)), "")
        d = _date(get("bank date", "date"))
        out_amt, in_amt = _money(get("money out", "out")), _money(get("money in", "in"))
        if not d or not (out_amt or in_amt):
            continue
        desc = get("bank description")
        line = FeedLine(account, d, desc, in_amt - out_amt)
        how_cell = get("how")
        act = Actual()
        m = re.match(r"(Created|Matched|Transferred)\s+(\d{1,2})\s+(\w{3})", how_cell)
        if m:
            day, mon = int(m.group(2)), MONTHS[m.group(3).lower()]
            year = int(d[:4]) + (1 if mon < int(d[5:7]) - 6 else 0)
            act = Actual(m.group(1), f"{year:04d}-{mon:02d}-{day:02d}", get("type"), get("contact"),
                         get("ledger"), get("vat"))
        out.append((line, act))
    return out
