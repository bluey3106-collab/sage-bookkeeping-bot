"""Coding memory: how has this client coded each payee before?

Reads the last N months of purchase invoices and bank payments/receipts and,
for every payee, records which nominal code and VAT rate it usually goes to.
This is what the bot leans on when it suggests coding for a new bank-feed line.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass


def normalise_payee(name: str | None) -> str:
    """'SCREWFIX DIRECT LTD*1234' and 'Screwfix Direct Ltd' -> 'screwfix direct'."""
    if not name:
        return ""
    s = name.lower()
    s = re.sub(r"[*#].*$", "", s)                     # card terminal suffixes
    s = re.sub(r"\b(ltd|limited|plc|llp|uk|co)\b\.?", " ", s)
    s = re.sub(r"[^a-z0-9& ]+", " ", s)
    s = re.sub(r"\b\d{3,}\b", " ", s)                 # long reference numbers
    return re.sub(r"\s+", " ", s).strip()


def _name(obj) -> str | None:
    return obj.get("displayed_as") if isinstance(obj, dict) else None


def lines_from_purchase_invoice(inv: dict) -> list[dict]:
    payee = _name(inv.get("contact"))
    return [{
        "source": "Purchase invoice", "date": inv.get("date"), "payee": payee,
        "ledger": _name(ln.get("ledger_account")), "tax": _name(ln.get("tax_rate")),
        "amount": float(ln.get("total_amount") or ln.get("net_amount") or 0),
    } for ln in inv.get("invoice_lines") or []]


def lines_from_sales_invoice(inv: dict) -> list[dict]:
    payee = _name(inv.get("contact"))
    return [{
        "source": "Sales invoice", "date": inv.get("date"), "payee": payee,
        "ledger": _name(ln.get("ledger_account")), "tax": _name(ln.get("tax_rate")),
        "amount": float(ln.get("total_amount") or ln.get("net_amount") or 0),
    } for ln in inv.get("invoice_lines") or []]


def lines_from_other_payment(p: dict) -> list[dict]:
    kind = (p.get("transaction_type") or {}).get("id", "")
    source = "Bank receipt" if "RECEIPT" in kind else "Bank payment"
    payee = _name(p.get("contact")) or p.get("reference")
    return [{
        "source": source, "date": p.get("date"),
        "payee": payee or ln.get("details"),
        "ledger": _name(ln.get("ledger_account")), "tax": _name(ln.get("tax_rate")),
        "amount": float(ln.get("total_amount") or ln.get("net_amount") or 0),
    } for ln in p.get("payment_lines") or []]


@dataclass
class PayeeHabit:
    payee: str
    usual_ledger: str
    usual_tax: str
    times_seen: int
    share: float          # how often the usual coding was used (0-1)
    other_codings: str
    last_date: str
    typical_amount: float

    @property
    def confidence(self) -> str:
        if self.times_seen >= 3 and self.share >= 0.9:
            return "High"
        if self.times_seen >= 2 and self.share >= 0.7:
            return "Medium"
        return "Low"


def build_coding_memory(lines: list[dict]) -> list[PayeeHabit]:
    by_payee: dict[str, list[dict]] = defaultdict(list)
    display: dict[str, str] = {}
    for ln in lines:
        key = normalise_payee(ln.get("payee"))
        if not key or not ln.get("ledger"):
            continue
        by_payee[key].append(ln)
        display.setdefault(key, ln["payee"])

    habits = []
    for key, rows in by_payee.items():
        counts = Counter((r["ledger"], r.get("tax") or "") for r in rows)
        (ledger, tax), n = counts.most_common(1)[0]
        others = "; ".join(f"{l} / {t} (x{c})" for (l, t), c in counts.most_common()[1:4])
        amounts = sorted(abs(r["amount"]) for r in rows)
        habits.append(PayeeHabit(
            payee=display[key], usual_ledger=ledger, usual_tax=tax,
            times_seen=len(rows), share=n / len(rows), other_codings=others,
            last_date=max((r.get("date") or "") for r in rows),
            typical_amount=amounts[len(amounts) // 2],
        ))
    habits.sort(key=lambda h: (-h.times_seen, h.payee.lower()))
    return habits


def suggest_coding(memory: list[PayeeHabit], payee_text: str) -> PayeeHabit | None:
    """Best-known coding for a bank-feed description (exact, then partial name match)."""
    key = normalise_payee(payee_text)
    if not key:
        return None
    index = {normalise_payee(h.payee): h for h in memory}
    if key in index:
        return index[key]
    hits = [h for k, h in index.items() if k and (k in key or key in k) and len(min(k, key, key=len)) >= 4]
    return max(hits, key=lambda h: h.times_seen) if hits else None


def coding_checks(lines: list[dict], min_seen: int = 5) -> list[dict]:
    """Inconsistencies in how the same payee has been coded - for you to decide the right way."""
    by_payee: dict[str, list[dict]] = defaultdict(list)
    display: dict[str, str] = {}
    for ln in lines:
        key = normalise_payee(ln.get("payee"))
        if key and ln.get("ledger"):
            by_payee[key].append(ln)
            display.setdefault(key, ln["payee"])
    out = []
    for key, rows in by_payee.items():
        if len(rows) < min_seen:
            continue
        name = display[key]
        ledgers = Counter(r["ledger"] for r in rows)
        top, n = ledgers.most_common(1)[0]
        if n / len(rows) < 0.8:
            out.append({"payee": name, "issue": "Coded to different nominals",
                        "detail": "; ".join(f"{l} x{c}" for l, c in ledgers.most_common(4)), "lines": len(rows)})
        if any("(1000)" in l for l in ledgers) and any("(5000)" in l for l in ledgers):
            out.append({"payee": name, "issue": "Split between Stock 1000 (balance sheet) and Cost of Sales 5000",
                        "detail": f"1000 x{sum(c for l, c in ledgers.items() if '(1000)' in l)}, "
                                  f"5000 x{sum(c for l, c in ledgers.items() if '(5000)' in l)}", "lines": len(rows)})
        for ledger in ledgers:
            taxes = Counter(r.get("tax") or "" for r in rows if r["ledger"] == ledger)
            if len([t for t, c in taxes.items() if c >= 2]) >= 2:
                out.append({"payee": name, "issue": f"Different VAT rates on {ledger}",
                            "detail": "; ".join(f"{t} x{c}" for t, c in taxes.most_common(4)), "lines": sum(taxes.values())})
    out.sort(key=lambda r: -r["lines"])
    return out
