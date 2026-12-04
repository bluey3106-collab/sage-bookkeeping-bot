"""Suggest how unallocated payments / credit notes should be allocated to invoices.

Only suggests - nothing is allocated in Sage until you approve it on the
review sheet (and the bot is switched out of read-only mode).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import combinations

DAYS_AFTER = 14   # an invoice may be raised up to this many days after the payment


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


def _d(s: str) -> date | None:
    try:
        return date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


def _in_window(credit: OpenItem, inv: OpenItem) -> bool:
    """Invoice dated before the payment, or at most DAYS_AFTER days after it."""
    cd, idt = _d(credit.date), _d(inv.date)
    if not cd or not idt:
        return True
    return idt <= cd + timedelta(days=DAYS_AFTER)


def _closeness(credit: OpenItem, inv: OpenItem) -> int:
    cd, idt = _d(credit.date), _d(inv.date)
    return abs((cd - idt).days) if cd and idt else 9999


def suggest(credits: list[OpenItem], invoices: list[OpenItem], max_combo: int = 4,
            catch_all: list[str] | tuple = ()) -> list[Suggestion]:
    """credits = payments on account + credit notes; invoices = outstanding invoices.

    catch_all: contacts like RETAIL COUNTER that collect lots of unrelated sales -
    for these only a reference match counts, never amount alone.
    """
    catch = {c.strip().lower() for c in catch_all}
    used: set[int] = set()
    results = []
    for c in sorted(credits, key=lambda x: x.date):
        same_contact = [i for i in invoices if id(i) not in used and i.side == c.side and i.contact == c.contact]
        pool = [i for i in same_contact if _in_window(c, i)]
        pool.sort(key=lambda i: _closeness(c, i))      # nearest date first
        s = Suggestion(c)

        ref = [i for i in pool if _ref_hit(c, i)]
        if c.contact.strip().lower() in catch:
            if ref and sum(i.outstanding for i in ref) <= c.outstanding:
                s.invoices, s.confidence = ref, "High"
                s.reason = "Payment reference quotes the invoice number"
            else:
                s.reason = "Catch-all contact (e.g. walk-in sales) - only matched on a reference, needs you"
            used.update(id(i) for i in s.invoices)
            results.append(s)
            continue

        exact = [i for i in pool if i.outstanding == c.outstanding]
        if ref and sum(i.outstanding for i in ref) <= c.outstanding:
            s.invoices, s.confidence = ref, "High"
            s.reason = "Payment reference quotes the invoice number"
        elif len(exact) == 1:
            s.invoices, s.confidence = exact, "High"
            s.reason = "Only open invoice for this contact with exactly this amount"
        elif len(exact) > 1:
            s.invoices, s.confidence = [exact[0]], "Medium"
            s.reason = f"{len(exact)} invoices share this amount - picked the closest date, please check"
        else:
            combo = _find_combo(pool, c.outstanding, max_combo)
            if combo:
                s.invoices, s.confidence = combo, "Medium"
                s.reason = f"{len(combo)} invoices add up exactly to the payment"
            elif not same_contact:
                s.reason = "No open invoices for this contact - invoice missing from Sage? Query with client"
            elif not pool:
                s.reason = "Only invoices dated well after this payment - needs you"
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
