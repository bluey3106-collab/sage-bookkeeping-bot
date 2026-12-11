"""Shadow test: run the bank feed suggestions on lines that were ALREADY processed and compare.

    python -m bot feed-test --client ics --capture "C:\\path\\bank-feed-capture.md"

To be fair, the bot only gets to know what Sage held BEFORE those lines were processed:
history, aliases and transfers are cut off the day before the earliest line, invoices count
as open if they were still unpaid then, and an entry only counts as "already in Sage" if it
was created before the line was processed.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from . import capture_report, config, feed_suggest as fs, history
from .allocations import OpenItem, pence
from .learn import _safe
from .review_sheet import _header
from .sage_api import SageClient
from .snapshot import resolve_business

GREEN, AMBER, RED, GREY = "E2EFDA", "FFF2CC", "FCE4D6", "EDEDED"
ACCOUNT_NAMES = {"9771": "9771", "COT": "Capital on Tap"}


def _n(o) -> str:
    return (o or {}).get("displayed_as", "") if isinstance(o, dict) else (o or "")


def expected_action(a: capture_report.Actual) -> str:
    if a.how == "Transferred" or a.type == "Bank Transfer":
        return "Transfer"
    if a.how == "Matched":
        return "Match"
    return "Create"


def _same(x: str, y: str) -> bool:
    nx, ny = history.normalise_payee(x), history.normalise_payee(y)
    return bool(nx and ny) and (nx == ny or nx in ny or ny in nx)


def _code(nominal: str) -> str:
    import re
    m = re.search(r"\((\d{4,5})\)", nominal or "") or re.match(r"(\d{4,5})\s*-", nominal or "")
    return m.group(1) if m else ""


def verdict(s: fs.LineSuggestion, a: capture_report.Actual) -> tuple[str, str]:
    """('Agree' | 'Right action' | 'Different' | 'Bot asked you', note)"""
    want = expected_action(a)
    if s.action == "Flag":
        return "Bot asked you", f"Actually: {want}"
    if s.action != want:
        return "Different", f"Bot said {s.action}, actually {want}"
    if want == "Transfer":
        other = [p.strip() for p in a.contact.replace("->", "→").split("→")]
        ok = any(_same(s.transfer_account, p) or (_code(s.transfer_account) and _code(s.transfer_account) in p) for p in other) \
            or any(w in s.transfer_account.lower() and w in a.contact.lower() for w in ("worldpay", "stripe", "capital on tap", "directors loan", "personal"))
        return ("Agree", "") if ok else ("Right action", f"Different account: {a.contact}")
    if want == "Create" and a.ledger:
        return ("Agree", "") if _code(s.nominal) == _code(a.ledger) else ("Right action", f"Nominal: actually {a.ledger}")
    if a.contact:
        return ("Agree", "") if _same(s.contact, a.contact) else ("Right action", f"Contact: actually {a.contact}")
    return "Agree", ""


def paid_since(payments: list[dict], cutoff: str) -> dict[str, int]:
    """Invoice id -> pence paid against it by payments/receipts dated on or after `cutoff`
    (read from each payment's allocations). Adding this back gives what was open at the cutoff."""
    back: dict[str, int] = {}
    for p in payments:
        if (p.get("date") or "") < cutoff:
            continue
        for a in p.get("allocated_artefacts") or []:
            art = a.get("artefact") or {}
            if art.get("id"):
                back[art["id"]] = back.get(art["id"], 0) + pence(abs(float(a.get("amount") or 0)))
    return back


def _open_at(docs: list[dict], kind: str, side: str, cutoff: str, back: dict[str, int] | None = None) -> list[OpenItem]:
    """Invoices that were still (part) unpaid on `cutoff` (and not raised after the test window)."""
    back = back or {}
    out = []
    for d in docs:
        o, total = pence(d.get("outstanding_amount")), pence(d.get("total_amount"))
        amt = min(total or 10**12, o + back.get(d.get("id", ""), 0))
        if amt > 0:
            refs = [d.get("invoice_number"), d.get("vendor_reference"), d.get("reference")]
            out.append(OpenItem(kind, side, _n(d.get("contact")), d.get("date") or "",
                                " / ".join(r for r in refs if r), amt, d.get("id", "")))
    return out


def _entries(other: list[dict], contact_pay: list[dict], bank_hint: str) -> list[dict]:
    """Payments/receipts already in Sage against this bank account, with when they were created."""
    out = []
    for p in other + contact_pay:
        if bank_hint.lower() not in _n(p.get("bank_account")).lower():
            continue
        kind = ((p.get("transaction_type") or {}).get("id") or "").upper()
        amt = abs(float(p.get("total_amount") or 0))
        money_in = "RECEIPT" in kind or kind == "VENDOR_REFUND" or kind == "SUPPLIER_REFUND"
        sign = 1 if money_in else -1
        out.append({"date": p.get("date"), "amount": sign * amt, "contact": _n(p.get("contact")),
                    "description": p.get("reference") or "", "created": (p.get("created_at") or "")[:10],
                    "reconciled": False})
    return out


def run(client_key: str, capture: Path) -> Path:
    rows = capture_report.parse(capture)
    done = [(l, a) for l, a in rows if a.how]
    if not done:
        raise SystemExit("No processed lines found in that capture file.")
    first = min(l.date for l, _ in done)
    cutoff = (date.fromisoformat(first) - timedelta(days=1)).isoformat()
    last = max(a.processed_on for _, a in done)

    rules = config.load_rules(client_key)
    api = SageClient()
    api.business_id = resolve_business(api, rules)
    notes: list[str] = []
    hist_from = (date.fromisoformat(cutoff) - timedelta(days=365)).isoformat()
    print(f"Testing {len(done)} processed lines; the bot only knows Sage as it was on {cutoff}.")

    lines = []
    for label, fetch, conv in [("purchase invoices", api.purchase_invoices, history.lines_from_purchase_invoice),
                               ("sales invoices", api.sales_invoices, history.lines_from_sales_invoice),
                               ("bank payments", api.other_payments, history.lines_from_other_payment)]:
        for doc in _safe(label, notes, lambda f=fetch: f(hist_from, cutoff), []):
            lines += conv(doc)
    memory = history.build_coding_memory(lines)
    pays_hist = _safe("supplier payments / customer receipts", notes, lambda: api.contact_payments(hist_from, cutoff), [])
    aliases = fs.bank_aliases(pays_hist)
    transfers = fs.transfer_memory(_safe("bank transfers", notes, lambda: api.bank_transfers(hist_from, cutoff), []))


    win_from = (date.fromisoformat(cutoff) - timedelta(days=10)).isoformat()
    other_now = _safe("bank payments (recent)", notes, lambda: api.other_payments(win_from, last), [])
    contact_now = _safe("contact payments (recent)", notes, lambda: api.contact_payments(win_from, last), [])
    back = paid_since(contact_now, cutoff)
    if not back:
        notes.append("Sage gave no payment allocations, so invoices paid since the cutoff may be missing - "
                     "Match results will look worse than they really are.")
    inv_from = (date.fromisoformat(cutoff) - timedelta(days=365 * 2)).isoformat()
    invoices = _open_at(_safe("purchase invoices (open)", notes, lambda: api.purchase_invoices(inv_from, last), []),
                        "Purchase invoice", "supplier", cutoff, back) + \
               _open_at(_safe("sales invoices (open)", notes, lambda: api.sales_invoices(inv_from, last), []),
                        "Sales invoice", "customer", cutoff, back)
    print(f"Invoices open on {cutoff} (rebuilt): {len(invoices)}; reopened from {len(back)} allocation(s)")
    entries = {acc: _entries(other_now, contact_now, hint) for acc, hint in (("9771", "9771"), ("COT", "Capital on Tap"))}

    n_entries = sum(len(v) for v in entries.values())
    n_created = sum(1 for v in entries.values() for e in v if e["created"])
    notes.append(f"Sage entries on 9771 / Capital on Tap in the window: {n_entries} ({n_created} with a created date). "
                 f"Payment allocations used to rebuild open invoices: {len(back)}. Open invoices rebuilt: {len(invoices)}.")
    print(notes[-1])
    results = []
    for line, act in done:
        before = [e for e in entries.get(line.account, []) if e["created"] and e["created"] < act.processed_on]
        s = fs.suggest_line(line, rules=rules, memory=memory, transfers=transfers, invoices=invoices,
                            entered=before, aliases=aliases)
        v, note = verdict(s, act)
        amt = pence(abs(line.amount))
        d0 = date.fromisoformat(line.date)
        inv_same = [i for i in invoices if i.outstanding == amt]
        ent_same = [e for e in entries.get(line.account, []) if pence(abs(e["amount"])) == amt
                    and abs((date.fromisoformat(e["date"]) - d0).days) <= 7]
        diag = ("Invoices open for this amount: " + ("; ".join(f"{i.contact} {i.ref} {i.date}" for i in inv_same[:3]) or "none")
                + " | Sage entries this amount ±7d: "
                + ("; ".join(f"{e['contact'] or e['description'][:20]} {e['date']} created {e['created'] or '?'}" for e in ent_same[:3]) or "none"))
        results.append((line, act, s, v, note, diag))

    out = config.OUTPUT_DIR / f"{rules['short_name']} feed test {date.today().isoformat()}.xlsx"
    _write(out, results, notes, cutoff)
    return out


def _write(path: Path, results, notes, cutoff) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    counts = Counter(r[3] for r in results)
    by_action = Counter((expected_action(r[1]), r[3]) for r in results)
    ws.append(["Bank feed shadow test - bot's suggestion vs what was actually posted"])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([f"Lines tested: {len(results)}. The bot only knew Sage as it stood on {cutoff}."])
    ws.append([])
    ws.append(["Result", "Lines", "Share"])
    for k in ("Agree", "Right action", "Different", "Bot asked you"):
        ws.append([k, counts.get(k, 0), counts.get(k, 0) / len(results)])
        ws.cell(ws.max_row, 3).number_format = "0%"
    ws.append([])
    ws.append(["What was actually done", "Agree", "Right action", "Different", "Bot asked you"])
    for want in ("Match", "Transfer", "Create"):
        ws.append([want] + [by_action.get((want, k), 0) for k in ("Agree", "Right action", "Different", "Bot asked you")])
    if notes:
        ws.append([])
        ws.append(["Notes"])
        for n in notes:
            ws.append([n])
    ws.column_dimensions["A"].width = 28
    for c in "BCDE":
        ws.column_dimensions[c].width = 14

    d = wb.create_sheet("Lines")
    cols = ["Feed", "Date", "Bank description", "Amount", "Actually: how", "Actually: type", "Actually: contact / accounts",
            "Actually: nominal", "Actually: VAT", "Bot: action", "Bot: confidence", "Bot: contact", "Bot: nominal",
            "Bot: VAT", "Bot: transfer account", "Bot: why", "Result", "Note", "What Sage held (diagnostic)"]
    widths = [8, 11, 44, 11, 11, 16, 30, 24, 14, 10, 10, 28, 28, 14, 28, 50, 13, 36, 70]
    _header(d, cols, widths)
    fills = {"Agree": GREEN, "Right action": AMBER, "Different": RED, "Bot asked you": GREY}
    for line, a, s, v, note, diag in results:
        d.append([ACCOUNT_NAMES.get(line.account, line.account), line.date, line.description, line.amount,
                  a.how, a.type, a.contact, a.ledger, a.vat, s.action, s.confidence, s.contact, s.nominal, s.vat,
                  s.transfer_account, s.reason, v, note, diag])
        r = d.max_row
        d.cell(r, 4).number_format = '#,##0.00;[Red]-#,##0.00'
        d.cell(r, 17).fill = PatternFill("solid", fgColor=fills[v])
        for c in (3, 16, 18, 19):
            d.cell(r, c).alignment = Alignment(wrap_text=True, vertical="top")
    d.freeze_panes = "D2"
    d.auto_filter.ref = d.dimensions
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
