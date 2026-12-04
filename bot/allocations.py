"""Suggest how unallocated payments / credit notes should be allocated to invoices.

Only suggests - nothing is allocated in Sage until you approve it on the
review sheet (and the bot is switched out of read-only mode).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations


def pence(x) -> int:
    return int(round(float(x or 0) * 100))


@dataclass
class OpenItem:
    kind: str            # "Purchase invoice", "Payment on account", ...
    side: str            # "supplier" or "customer"
    contact: str
    date: str
    ref: str
    outstanding: int     # pence, always positive
    sage_id: str = ""


@dataclass
class Suggestion:
    item: OpenItem
    invoices: list[OpenItem] = field(default_factory=list)
    confidence: str = "Low"
    reason: str = ""

    @property
    def leftover(self) -> int:
        return self.item.outstanding - sum(i.outstanding for i in self.invoices)


def _contact(doc) -> str:
    return (doc.get("contact") or {}).get("displayed_as", "") or ""


def open_invoices(docs: list[dict], kind: str, side: str) -> list[OpenItem]:
    out = []
    for d in docs:
        o = pence(d.get("outstanding_amount"))
        if o > 0:
            refs = [d.get("invoice_number"), d.get("vendor_reference"), d.get("reference"), d.get("credit_note_number")]
            out.append(OpenItem(kind, side, _contact(d), d.get("date") or "",
                                " / ".join(r for r in refs if r), o, d.get("id", "")))
    return out


def payments_on_account(payments: list[dict]) -> list[OpenItem]:
    out = []
    for p in payments:
        poa = p.get("payment_on_account") or {}
        o = pence(poa.get("outstanding_amount"))
        if o <= 0:
            continue
        tt = (p.get("transaction_type") or {}).get("id", "")
        side = "customer" if "CUSTOMER" in tt else "supplier"
        out.append(OpenItem("Payment on account", side, _contact(p), p.get("date") or "",
                            p.get("reference") or "", o, p.get("id", "")))
    return out


def _ref_hit(item: OpenItem, inv: OpenItem) -> bool:
    if not item.ref:
        return False
    a = item.ref.lower().replace(" ", "")
    return any(r and len(r) >= 3 and r.lower().replace(" ", "") in a for r in inv.ref.split(" / "))


def suggest(credits: list[OpenItem], invoices: list[OpenItem], max_combo: int = 4) -> list[Suggestion]:
    """credits = payments on account + credit notes; invoices = outstanding invoices."""
    used: set[int] = set()
    results = []
    for c in sorted(credits, key=lambda x: x.date):
        pool = [i for i in invoices if id(i) not in used and i.side == c.side and i.contact == c.contact]
        pool.sort(key=lambda i: i.date)
        s = Suggestion(c)

        ref = [i for i in pool if _ref_hit(c, i)]
        exact = [i for i in pool if i.outstanding == c.outstanding]
        if ref and sum(i.outstanding for i in ref) <= c.outstanding:
            s.invoices, s.confidence = ref, "High"
            s.reason = "Payment reference quotes the invoice number"
        elif len(exact) == 1:
            s.invoices, s.confidence = exact, "High"
            s.reason = "Only open invoice for this contact with exactly this amount"
        elif len(exact) > 1:
            s.invoices, s.confidence = [exact[0]], "Medium"
            s.reason = f"{len(exact)} invoices share this amount - picked the oldest, please check"
        else:
            combo = _find_combo(pool, c.outstanding, max_combo)
            if combo:
                s.invoices, s.confidence = combo, "Medium"
                s.reason = f"{len(combo)} invoices add up exactly to the payment"
            elif not pool:
                s.reason = "No open invoices for this contact - query with client?"
            else:
                s.reason = "Nothing adds up to this amount - needs you (part payment or wrong contact?)"
        used.update(id(i) for i in s.invoices)
        results.append(s)
    return results


def _find_combo(pool: list[OpenItem], target: int, max_n: int) -> list[OpenItem] | None:
    pool = [i for i in pool if i.outstanding <= target][:15]   # keep the search small
    for n in range(2, max_n + 1):
        for combo in combinations(pool, n):
            if sum(i.outstanding for i in combo) == target:
                return list(combo)
    return None
