"""Learn everything Sage holds about a client - the bot's knowledge pack.

`python -m bot learn --client ics` reads the client's Sage books (read-only) and builds:
- data/knowledge/<client>.json   what the bot itself works from (kept on this PC only)
- output/<client> knowledge <date>.xlsx   the same, laid out for you to read and check

What it learns:
- Settings: year end, VAT scheme/frequency, accounting basis, lock dates
- Chart of accounts actually used, and the VAT rates used on each nominal
- Every customer and supplier: their code, default nominals, how often used, usual coding,
  which bank account they pay / are paid through, and example bank-statement wording
- How each payee is normally coded (purchases, sales, bank payments and receipts, credit notes)
- Recurring payments (direct debits, subscriptions) and roughly when they leave the bank
- Bank transfer patterns (e.g. Worldpay 1230 -> 9771, 9771 -> Capital on Tap)
- Journals: what gets journalled, how often, and which nominals
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from . import config, history
from .sage_api import SageClient, SageError
from .snapshot import resolve_business


def _n(obj) -> str:
    return (obj or {}).get("displayed_as", "") if isinstance(obj, dict) else ""


def _safe(label: str, notes: list[str], fn, default):
    """Run one read; if Sage refuses that part, note it and carry on with the rest."""
    try:
        return fn()
    except SageError as e:
        notes.append(f"Couldn't read {label}: {str(e)[:160]}")
        return default


# ---------------------------------------------------------------- pure helpers (tested)

def vat_by_nominal(lines: list[dict]) -> list[dict]:
    by = defaultdict(Counter)
    for ln in lines:
        if ln.get("ledger"):
            by[ln["ledger"]][ln.get("tax") or "(none)"] += 1
    out = []
    for ledger, taxes in by.items():
        total = sum(taxes.values())
        top, n = taxes.most_common(1)[0]
        out.append({"nominal": ledger, "lines": total, "usual_vat": top, "usual_share": n / total,
                    "all_vat_used": "; ".join(f"{t} x{c}" for t, c in taxes.most_common())})
    return sorted(out, key=lambda r: -r["lines"])


def bank_outgoings(lines: list[dict], payments: list[dict]) -> list[dict]:
    """Every time money actually left a bank account to a payee: bank payments
    (other payments) plus supplier payments against invoices. Dated on the bank date,
    so it follows the bank feed, not the invoice date."""
    out = [{"payee": ln["payee"], "date": ln["date"], "amount": abs(ln["amount"]),
            "ledger": ln.get("ledger", ""), "has_contact": ln.get("has_contact", True)}
           for ln in lines if ln.get("source") == "Bank payment" and ln.get("payee") and ln.get("date")]
    for p in payments:
        kind = ((p.get("transaction_type") or {}).get("id") or "").upper()
        if ("VENDOR" in kind or "SUPPLIER" in kind) and "REFUND" not in kind and _n(p.get("contact")) and p.get("date"):
            out.append({"payee": _n(p.get("contact")), "date": p["date"],
                        "amount": abs(float(p.get("total_amount") or 0)), "ledger": "", "has_contact": True})
    return out


def recurring(outgoings: list[dict], min_months: int = 3, recent: int = 3) -> list[dict]:
    """Payees money goes out to in at least `min_months` different months.
    'Fixed amount' ones are direct debits / subscriptions; the rest are regular suppliers.
    Usual day and amount come from the last `recent` payments, so a supplier that moves
    its collection date or puts its price up is followed. Bank text with no contact
    ('BT GROUP PLC VP0491 DDR') is folded into the matching contact ('BT')."""
    by = defaultdict(list)
    for o in outgoings:
        key = history.normalise_payee(o["payee"])
        if key:
            by[key].append(o)
    named = {k for k, rows in by.items() if any(r["has_contact"] for r in rows)}
    for k in list(by):
        if k in named:
            continue
        hosts = [n for n in named if k.startswith(n + " ")]
        if hosts:
            by[max(hosts, key=len)] += by.pop(k)
    out = []
    for key, rows in by.items():
        rows.sort(key=lambda r: r["date"])
        months = {r["date"][:7] for r in rows}
        if len(months) < min_months:
            continue
        last = rows[-recent:]
        amounts = sorted(r["amount"] for r in last)
        mid = amounts[len(amounts) // 2]
        steady = all(mid and abs(a - mid) / mid <= 0.25 for a in amounts)
        days = sorted(int(r["date"][8:10]) for r in last)
        named_rows = [r for r in rows if r["has_contact"]]
        ledgers = Counter(r["ledger"] for r in rows if r.get("ledger"))
        out.append({"payee": (named_rows or rows)[-1]["payee"],
                    "kind": "Fixed amount (DD / subscription)" if steady else "Regular supplier",
                    "months_seen": len(months), "times": len(rows),
                    "typical_amount": mid, "amount_steady": steady,
                    "usual_day_of_month": days[len(days) // 2],
                    "usual_nominal": ledgers.most_common(1)[0][0] if ledgers else "",
                    "no_contact": sum(1 for r in rows if not r["has_contact"]),
                    "last_seen": rows[-1]["date"]})
    return sorted(out, key=lambda r: (r["kind"] != "Fixed amount (DD / subscription)", -r["months_seen"], r["payee"].lower()))


def transfer_patterns(transfers: list[dict]) -> list[dict]:
    by = defaultdict(list)
    for t in transfers:
        by[(_n(t.get("from_bank_account")), _n(t.get("to_bank_account")))].append(t)
    out = []
    for (frm, to), rows in by.items():
        refs = Counter((t.get("reference") or t.get("description") or "").strip() for t in rows)
        out.append({"from": frm, "to": to, "times": len(rows),
                    "total": round(sum(float(t.get("amount") or 0) for t in rows), 2),
                    "example_references": "; ".join(r for r, _ in refs.most_common(4) if r),
                    "last": max((t.get("date") or "") for t in rows)})
    return sorted(out, key=lambda r: -r["times"])


def journal_patterns(journals: list[dict]) -> list[dict]:
    by = defaultdict(list)
    for j in journals:
        key = (j.get("reference") or j.get("description") or "(no reference)").strip()
        key = " ".join(w for w in key.split() if not any(ch.isdigit() for ch in w)) or key  # 'Wages Nov 26' -> 'Wages Nov'
        by[key].append(j)
    out = []
    for key, rows in by.items():
        noms = Counter(_n(l.get("ledger_account")) for j in rows for l in (j.get("journal_lines") or []))
        out.append({"journal": key, "times": len(rows), "last": max((j.get("date") or "") for j in rows),
                    "nominals_used": "; ".join(f"{n} x{c}" for n, c in noms.most_common(6))})
    return sorted(out, key=lambda r: -r["times"])


def money_routes(payments: list[dict]) -> dict[str, dict]:
    """Per contact: which bank account / method they pay or are paid through, plus reference wording."""
    by = defaultdict(list)
    for p in payments:
        by[_n(p.get("contact"))].append(p)
    out = {}
    for contact, rows in by.items():
        banks = Counter(_n(p.get("bank_account")) for p in rows)
        methods = Counter(_n(p.get("payment_method")) for p in rows)
        refs = Counter((p.get("reference") or "").strip() for p in rows)
        out[contact] = {"payments": len(rows),
                        "usual_bank": banks.most_common(1)[0][0],
                        "usual_method": methods.most_common(1)[0][0],
                        "example_references": "; ".join(r for r, _ in refs.most_common(3) if r)}
    return out


# ---------------------------------------------------------------- the run

def run(client_key: str, today: date | None = None) -> tuple[Path, Path]:
    today = today or date.today()
    rules = config.load_rules(client_key)
    api = SageClient()
    api.business_id = resolve_business(api, rules)
    months = int(rules.get("learn_months", 24))
    frm, to = (today - timedelta(days=31 * months)).isoformat(), today.isoformat()
    notes: list[str] = []
    print(f"Learning {rules['client_name']} - {months} months of history (read-only)...")

    settings = _safe("financial settings", notes, lambda: api.get("financial_settings"), {})
    ledgers = _safe("chart of accounts", notes, api.ledger_accounts, [])
    contacts = _safe("contacts", notes, lambda: list(api.get_all("contacts", {"attributes": "all"}, show_progress=True)), [])

    lines: list[dict] = []
    for label, fetch, conv in [
        ("purchase invoices", api.purchase_invoices, history.lines_from_purchase_invoice),
        ("purchase credit notes", api.purchase_credit_notes, history.lines_from_purchase_invoice),
        ("sales invoices", api.sales_invoices, history.lines_from_sales_invoice),
        ("sales credit notes", api.sales_credit_notes, history.lines_from_sales_invoice),
        ("bank payments and receipts", api.other_payments, history.lines_from_other_payment),
    ]:
        for doc in _safe(label, notes, lambda f=fetch: f(frm, to), []):
            lines += conv(doc)
    payments = _safe("customer receipts and supplier payments", notes, lambda: api.contact_payments(frm, to), [])
    transfers = _safe("bank transfers", notes, lambda: api.bank_transfers(frm, to), [])
    journals = _safe("journals", notes, lambda: api._dated("journals", frm, to), [])

    memory = history.build_coding_memory(lines)
    habits = {(h.side, history.normalise_payee(h.payee)): h for h in memory}
    routes = money_routes(payments)
    used_ledgers = Counter(ln["ledger"] for ln in lines if ln.get("ledger"))

    regular = recurring(bank_outgoings(lines, payments))
    for r in regular:                 # supplier payments carry no nominal - take it from the invoices
        h = habits.get(("purchases", history.normalise_payee(r["payee"])))
        if not r["usual_nominal"] and h:
            r["usual_nominal"] = h.usual_ledger

    contact_rows = []
    for c in contacts:
        name = c.get("name") or _n(c)
        types = " ".join(_n(t) for t in c.get("contact_types") or []).lower()
        key = history.normalise_payee(name)
        h_sales, h_purch = habits.get(("sales", key)), habits.get(("purchases", key))
        if "customer" in types and "supplier" not in types:
            h = h_sales
        elif "supplier" in types and "customer" not in types:
            h = h_purch
        else:
            h = max((x for x in (h_sales, h_purch) if x), key=lambda x: x.times_seen, default=None)
        r = routes.get(_n(c) or name, {})
        contact_rows.append({
            "name": name, "code": c.get("reference", ""),
            "type": ", ".join(_n(t) for t in c.get("contact_types") or []),
            "default_purchase_nominal": _n(c.get("purchase_ledger_account")),
            "default_sales_nominal": _n(c.get("sales_ledger_account")),
            "times_coded": h.times_seen if h else 0,
            "usual_nominal": h.usual_ledger if h else "", "usual_vat": h.usual_tax if h else "",
            "coding_confidence": h.confidence if h else "",
            "payments": r.get("payments", 0), "usual_bank": r.get("usual_bank", ""),
            "usual_method": r.get("usual_method", ""), "bank_wording": r.get("example_references", ""),
            "balance": c.get("balance"),
        })
    contact_rows.sort(key=lambda r: -(r["times_coded"] + r["payments"]))

    pack = {
        "client": rules["client_name"], "learned_on": to, "history_from": frm,
        "settings": {k: (_n(v) if isinstance(v, dict) else v) for k, v in (settings or {}).items()
                     if not isinstance(v, list) and k not in ("$path", "links")},
        "chart_used": [{"nominal": l, "lines": c} for l, c in used_ledgers.most_common()],
        "chart_all": [{"nominal": _n(l), "type": _n(l.get("ledger_account_type"))} for l in ledgers],
        "vat_by_nominal": vat_by_nominal(lines),
        "contacts": contact_rows,
        "payee_coding": [h.__dict__ | {"confidence": h.confidence} for h in memory],
        "coding_checks": history.coding_checks(lines),
        "recurring": regular,
        "transfers": transfer_patterns(transfers),
        "journals": journal_patterns(journals),
        "notes": notes,
    }
    kdir = config.DATA_DIR / "knowledge"
    kdir.mkdir(parents=True, exist_ok=True)
    jpath = kdir / f"{client_key.lower()}.json"
    jpath.write_text(json.dumps(pack, indent=1, default=str), encoding="utf-8")
    xpath = config.OUTPUT_DIR / f"{rules['short_name']} knowledge {to}.xlsx"
    _write_workbook(xpath, pack)
    return jpath, xpath


def _write_workbook(path: Path, pack: dict) -> None:
    from openpyxl import Workbook
    from .review_sheet import ACCOUNTING, _header, _style_rows

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append([f"{pack['client']} - what the bot knows (learned {pack['learned_on']}, history from {pack['history_from']})"])
    ws.append([])
    for k, v in [("Customers & suppliers", len(pack["contacts"])), ("Payees with coding habits", len(pack["payee_coding"])),
                 ("Nominals in use", len(pack["chart_used"])), ("Recurring payments found", len(pack["recurring"])),
                 ("Transfer patterns", len(pack["transfers"])), ("Journal types", len(pack["journals"])),
                 ("Coding inconsistencies", len(pack["coding_checks"]))]:
        ws.append([k, v])
    ws.append([])
    ws.append(["Sage settings"])
    for k, v in pack["settings"].items():
        ws.append([k, str(v)])
    if pack["notes"]:
        ws.append([])
        ws.append(["Couldn't read"])
        for n in pack["notes"]:
            ws.append([n])
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 45, 40

    def table(title, rows, cols, widths, money=(), pct=()):
        w = wb.create_sheet(title)
        _header(w, [c[1] for c in cols], widths)
        for r in rows:
            w.append([r.get(c[0]) for c in cols])
        _style_rows(w, money_cols=money)
        for row in w.iter_rows(min_row=2):
            for i in pct:
                row[i - 1].number_format = "0%"

    table("Customers & suppliers", pack["contacts"],
          [("name", "Name"), ("code", "Code"), ("type", "Type"), ("times_coded", "Lines coded"),
           ("usual_nominal", "Usual nominal"), ("usual_vat", "Usual VAT"), ("coding_confidence", "Confidence"),
           ("payments", "Payments"), ("usual_bank", "Paid through"), ("usual_method", "Method"),
           ("bank_wording", "Reference / bank wording"), ("default_purchase_nominal", "Sage default (purchases)"),
           ("default_sales_nominal", "Sage default (sales)"), ("balance", "Balance")],
          [30, 12, 14, 9, 30, 16, 10, 9, 26, 14, 36, 26, 26, 12], money=(14,))
    table("How payees are coded", pack["payee_coding"],
          [("payee", "Payee"), ("side", "Side"), ("usual_ledger", "Usual nominal"), ("usual_tax", "Usual VAT"), ("times_seen", "Times"),
           ("share", "Same coding %"), ("confidence", "Confidence"), ("other_codings", "Other codings"),
           ("last_date", "Last seen"), ("typical_amount", "Typical amount")],
          [32, 10, 30, 16, 8, 12, 10, 50, 11, 13], money=(10,), pct=(6,))
    table("VAT by nominal", pack["vat_by_nominal"],
          [("nominal", "Nominal"), ("lines", "Lines"), ("usual_vat", "Usual VAT"), ("usual_share", "Usual %"),
           ("all_vat_used", "All VAT rates used")], [36, 8, 18, 9, 60], pct=(4,))
    table("Recurring payments", pack["recurring"],
          [("payee", "Payee"), ("kind", "Kind"), ("months_seen", "Months seen"), ("times", "Times"), ("typical_amount", "Typical amount"),
           ("amount_steady", "Steady amount?"), ("usual_day_of_month", "Usual day (last 3)"), ("usual_nominal", "Usual nominal"),
           ("no_contact", "Posted with no contact"), ("last_seen", "Last paid")], [32, 11, 8, 14, 13, 10, 30, 11, 11], money=(4,))
    table("Bank transfers", pack["transfers"],
          [("from", "From"), ("to", "To"), ("times", "Times"), ("total", "Total"), ("example_references", "Example references"),
           ("last", "Last")], [30, 30, 8, 14, 50, 11], money=(4,))
    table("Journals", pack["journals"],
          [("journal", "Journal"), ("times", "Times"), ("last", "Last"), ("nominals_used", "Nominals used")],
          [36, 8, 11, 80])
    table("Coding checks", pack["coding_checks"],
          [("payee", "Payee"), ("issue", "What's inconsistent"), ("detail", "How it's been coded"), ("lines", "Lines")],
          [32, 45, 60, 8])
    table("Nominals in use", pack["chart_used"], [("nominal", "Nominal"), ("lines", "Lines")], [45, 10])
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
