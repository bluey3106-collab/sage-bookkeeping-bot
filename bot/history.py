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
    s = re.sub(r"\s-\s.*card ending.*$", "", s)        # Capital on Tap: 'PF JONES LTD - +44.. - Card Ending: 0890'
    s = re.sub(r"\bon \d{1,2} (jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\b.*$", "", s)  # 'TESCO ON 02 DEC CLP ...'
    s = re.sub(r"\bon \d{1,2}\s*$", "", s)              # same, cut short: 'UKVI ON 25'
    s = re.sub(r"[*#].*$", "", s)                     # card terminal suffixes
    s = re.sub(r"\b(ltd|limited|plc|llp|uk|co)\b\.?", " ", s)
    s = re.sub(r"[^a-z0-9& ]+", " ", s)
    s = re.sub(r"\b\d{3,}\b", " ", s)                 # long reference numbers
    s = " ".join(w for w in s.split() if sum(ch.isdigit() for ch in w) < 3)  # bank refs like vp04919470
    s = re.sub(r"(\s(ddr|dd|bgc|fpi|fpo|ft|so))+$", " ", " " + s)           # bank type codes at the end
    s = re.sub(r"\b([a-z]) (?=[a-z]\b)", r"\1", s)                            # 'p f jones' -> 'pf jones'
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
        "has_contact": bool(_name(p.get("contact"))),
    } for ln in p.get("payment_lines") or []]


SALES_SOURCES = {"Sales invoice", "Bank receipt"}


def side_of(line: dict) -> str:
    """'sales' for money coming in (sales invoices, credit notes, bank receipts), else 'purchases'."""
    return "sales" if line.get("source") in SALES_SOURCES else "purchases"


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
    side: str = "purchases"   # a business can be both a supplier and a customer - kept apart

    @property
    def confidence(self) -> str:
        if self.times_seen >= 3 and self.share >= 0.9:
            return "High"
        if self.times_seen >= 2 and self.share >= 0.7:
            return "Medium"
        return "Low"


def build_coding_memory(lines: list[dict]) -> list[PayeeHabit]:
    by_payee: dict[tuple, list[dict]] = defaultdict(list)
    display: dict[tuple, str] = {}
    for ln in lines:
        name = normalise_payee(ln.get("payee"))
        if not name or not ln.get("ledger"):
            continue
        key = (side_of(ln), name)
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
            typical_amount=amounts[len(amounts) // 2], side=key[0],
        ))
    habits.sort(key=lambda h: (-h.times_seen, h.payee.lower()))
    return habits


def suggest_coding(memory: list[PayeeHabit], payee_text: str, side: str | None = None) -> PayeeHabit | None:
    """Best-known coding for a bank-feed description (exact, then partial name match).
    side: 'purchases' for money going out, 'sales' for money coming in."""
    key = normalise_payee(payee_text)
    if not key:
        return None
    index = {normalise_payee(h.payee): h for h in sorted(memory, key=lambda h: h.times_seen)
             if side is None or h.side == side}
    if key in index:
        return index[key]
    def close(k: str) -> bool:
        if not k:
            return False
        if (k in key or key in k) and len(min(k, key, key=len)) >= 4:
            return True
        # bank statements cut names at ~18 characters: 'HINCKLEY MOTOR SPA' vs 'HINCKLEY MOTOR SPARES'
        shared = len(__import__("os").path.commonprefix([k, key]))
        return shared >= 12
    hits = [h for k, h in index.items() if close(k)]
    return max(hits, key=lambda h: h.times_seen) if hits else None


def coding_checks(lines: list[dict], min_seen: int = 5) -> list[dict]:
    """Inconsistencies in how the same payee has been coded - for you to decide the right way.

    Sales are only checked for VAT: a customer buying products one day and a service the next
    is normal, so different sales nominals for one customer are not an error."""
    by_payee: dict[tuple, list[dict]] = defaultdict(list)
    display: dict[tuple, str] = {}
    for ln in lines:
        name = normalise_payee(ln.get("payee"))
        if name and ln.get("ledger"):
            key = (side_of(ln), name)
            by_payee[key].append(ln)
            display.setdefault(key, ln["payee"])
    out = []
    for key, rows in by_payee.items():
        if len(rows) < min_seen:
            continue
        name = display[key]
        is_sales = key[0] == "sales"
        ledgers = Counter(r["ledger"] for r in rows)
        top, n = ledgers.most_common(1)[0]
        if not is_sales and n / len(rows) < 0.8:
            out.append({"payee": name, "issue": "Coded to different nominals",
                        "detail": "; ".join(f"{l} x{c}" for l, c in ledgers.most_common(4)), "lines": len(rows)})
        if not is_sales and any("(1000)" in l for l in ledgers) and any("(5000)" in l for l in ledgers):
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
