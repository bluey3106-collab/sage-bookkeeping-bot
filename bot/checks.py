"""Small read-only checks that turn into notes on the morning review sheet."""
from __future__ import annotations

from datetime import date


def _month(d: str) -> str:
    return (d or "")[:7]                      # '2026-09-14' -> '2026-09'


def _months_between(first: str, last: str) -> list[str]:
    y, m = int(first[:4]), int(first[5:7])
    out = []
    while f"{y:04d}-{m:02d}" <= last:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _label(ym: str) -> str:
    return date(int(ym[:4]), int(ym[5:7]), 1).strftime("%b %Y")


def missing_monthly_journals(journals: list[dict], expected: list[dict], today: date) -> list[str]:
    """For each expected monthly journal (e.g. Depn, Prepay, wages 'Month'), list the
    completed months since it was first seen that have no journal. Matching is on the
    reference/description text, ignoring case."""
    last_done = _month((today.replace(day=1)).isoformat())
    y, m = int(last_done[:4]), int(last_done[5:7])
    last_done = f"{y - 1:04d}-12" if m == 1 else f"{y:04d}-{m - 1:02d}"   # previous month
    notes = []
    for exp in expected:
        needle = exp["match"].lower()
        seen = sorted({_month(j.get("date", "")) for j in journals
                       if needle in f"{j.get('reference') or ''} {j.get('description') or ''}".lower()})
        if not seen:
            notes.append(f"{exp['name']} journal ('{exp['match']}'): none found at all in the period read - check.")
            continue
        missing = [mo for mo in _months_between(seen[0], last_done) if mo not in seen]
        if missing:
            notes.append(f"{exp['name']} journal ('{exp['match']}') missing for: "
                         + ", ".join(_label(mo) for mo in missing) + " - post or confirm with Yashveer.")
    return notes
