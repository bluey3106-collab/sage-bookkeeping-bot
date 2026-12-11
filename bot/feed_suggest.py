"""First pass on each bank feed line: fixed ICS rules + Sage history, no AI yet.

Every line gets one of:
  Match     - pay/receive an open invoice already in Sage (e.g. an AutoEntry invoice)
  Transfer  - money moving between ICS's own accounts (Worldpay, Stripe, Capital on Tap, 1200/1240)
  Create    - a new bank payment/receipt, coded the way that payee has been coded before
  Flag      - the bot won't guess; Yashveer decides (and it says why)

The AI (next stage) only looks again at the Low-confidence lines and Flags, with the
full knowledge pack; it can never override a Flag raised by a hard rule below.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from . import history
from .allocations import OpenItem, pence

WORLDPAY_1230 = "Credit Card Control Worldpay (1230)"
STRIPE_10000 = "Stripe (10000)"
COT_1260 = "Capital on Tap (1260)"
MAIN_9771 = "In Car Services 9771 (1220)"


@dataclass
class FeedLine:
    account: str            # "9771" or "COT"
    date: str               # YYYY-MM-DD
    description: str        # bank text, word for word
    amount: float           # + money in, - money out


@dataclass
class LineSuggestion:
    line: FeedLine
    action: str             # Match / Transfer / Create / Flag
    confidence: str         # High / Medium / Low
    reason: str
    contact: str = ""
    nominal: str = ""
    vat: str = ""
    transfer_account: str = ""
    match_refs: list[str] = field(default_factory=list)
    hard_flag: bool = False  # raised by a fixed rule - the AI may not override


def transfer_memory(transfers: list[dict], main_account: str = MAIN_9771) -> dict[str, Counter]:
    """Which own-account each bank text has been transferred to/from before, keyed by normalised text."""
    mem: dict[str, Counter] = defaultdict(Counter)
    for t in transfers:
        frm = (t.get("from_bank_account") or {}).get("displayed_as", "")
        to = (t.get("to_bank_account") or {}).get("displayed_as", "")
        other = to if frm == main_account else frm if to == main_account else ""
        key = history.normalise_payee(t.get("reference") or t.get("description") or "")
        if other and key:
            mem[key][other] += 1
    return mem


def bank_aliases(payments: list[dict]) -> dict[str, str]:
    """Bank text -> contact, learned from past supplier payments / customer receipts
    ('CELTRADE ICS GROUP FT' was paid to 'CEL TRADE Car Electronics LTD')."""
    seen: dict[str, Counter] = defaultdict(Counter)
    for p in payments:
        c = (p.get("contact") or {}).get("displayed_as")
        key = history.normalise_payee(p.get("reference") or "")
        if c and key:
            seen[key][c] += 1
    return {k: c.most_common(1)[0][0] for k, c in seen.items() if c.most_common(1)[0][1] / sum(c.values()) >= 0.8}


def _alias_hit(aliases: dict[str, str], text: str) -> str:
    key = history.normalise_payee(text)
    if key in aliases:
        return aliases[key]
    hits = Counter(c for k, c in aliases.items() if len(k) >= 6 and (k in key or key in k))
    return hits.most_common(1)[0][0] if len(hits) == 1 else ""


def _transfer_hit(mem: dict[str, Counter], text: str) -> Counter | None:
    key = history.normalise_payee(text)
    if not key:
        return None
    if key in mem:
        return mem[key]
    hits = Counter()
    for k, c in mem.items():
        if len(k) >= 6 and (k in key or key in k):
            hits.update(c)
    return hits or None


def _ref_tokens(text: str) -> set[str]:
    """Invoice-number-looking tokens in bank text: 'INV 86498', 'SI-5003'."""
    return {t.upper().lstrip("0") for t in re.findall(r"[A-Za-z]{0,4}-?\d{3,}", text)} | \
           {t for t in re.findall(r"\d{4,}", text)}


def _invoice_refs(item: OpenItem) -> set[str]:
    out = set()
    for r in re.split(r"\s*/\s*", item.ref or ""):
        r = r.strip().upper()
        if r:
            out.add(r.lstrip("0"))
            out.update(re.findall(r"\d{4,}", r))
    return out


def _match_invoice(line: FeedLine, invoices: list[OpenItem], catch_all: set[str],
                   alias: str = "") -> LineSuggestion | None:
    side = "customer" if line.amount > 0 else "supplier"
    amt = pence(abs(line.amount))
    from datetime import date, timedelta
    latest = (date.fromisoformat(line.date) + timedelta(days=14)).isoformat()   # invoices are often raised after the money arrives
    cands = [i for i in invoices if i.side == side and i.kind.lower().endswith("invoice") and i.date <= latest]
    toks = _ref_tokens(line.description)
    by_ref = [i for i in cands if toks & _invoice_refs(i)]
    if by_ref:
        total = sum(i.outstanding for i in by_ref)
        if total == amt:
            c = by_ref[0].contact
            return LineSuggestion(line, "Match", "High", f"Bank text quotes the invoice number(s) and the amount agrees",
                                  contact=c, match_refs=[i.ref for i in by_ref])
    named = []
    key = history.normalise_payee(line.description)
    for i in cands:
        ck = history.normalise_payee(i.contact)
        if i.contact in catch_all or not ck:
            continue
        if (alias and i.contact == alias) or ((ck in key or key in ck or key.startswith(ck[:12])) and len(min(ck, key, key=len)) >= 3):
            named.append(i)
    # catch-all contacts (Amazon, eBay...): one invoice per order - exact amount, dated within a week
    from datetime import date as _d
    d0 = _d.fromisoformat(line.date)
    ca = [i for i in cands if i.contact in catch_all and i.outstanding == amt
          and history.normalise_payee(i.contact).split()[0] in key and abs((_d.fromisoformat(i.date) - d0).days) <= 7]
    if not named and len(ca) == 1:
        return LineSuggestion(line, "Match", "Medium", "Exact amount of one open invoice for this catch-all supplier, within a week",
                              contact=ca[0].contact, match_refs=[ca[0].ref])
    exact = [i for i in named if i.outstanding == amt]
    if len(exact) == 1:
        return LineSuggestion(line, "Match", "High", "Payee name and exact amount match one open invoice",
                              contact=exact[0].contact, match_refs=[exact[0].ref])
    if len(exact) > 1:
        exact.sort(key=lambda i: i.date, reverse=True)
        return LineSuggestion(line, "Match", "Medium", f"{len(exact)} open invoices of this amount - picked the latest",
                              contact=exact[0].contact, match_refs=[exact[0].ref])
    if named and sum(i.outstanding for i in named) == amt:
        return LineSuggestion(line, "Match", "Medium", "Pays all of this payee's open invoices together",
                              contact=named[0].contact, match_refs=[i.ref for i in named])
    return None


def _already_entered(line: FeedLine, entered: list[dict], days: int = 5) -> dict | None:
    """A payment/receipt someone (e.g. a director) already typed into Sage for this line:
    same direction and amount, dated within `days`, not yet reconciled."""
    from datetime import date
    d0 = date.fromisoformat(line.date)
    amt = pence(abs(line.amount))
    for e in entered:
        if e.get("reconciled") or pence(abs(float(e.get("amount") or 0))) != amt:
            continue
        if (float(e.get("amount") or 0) > 0) != (line.amount > 0):
            continue
        if abs((date.fromisoformat(e["date"]) - d0).days) > days:
            continue
        who = history.normalise_payee(f"{e.get('contact') or ''} {e.get('description') or ''}")
        key = history.normalise_payee(line.description)
        overlap = bool(who and key and set(who.split()) & set(key.split()))
        if not overlap and e.get("contact"):
            continue                                   # same amount, but a different named customer/supplier
        return e | {"_sure": overlap}
    return None


def suggest_line(line: FeedLine, *, rules: dict, memory: list, transfers: dict[str, Counter],
                 invoices: list[OpenItem], entered: list[dict] | None = None,
                 aliases: dict[str, str] | None = None) -> LineSuggestion:
    text = line.description.upper()
    money_in = line.amount > 0
    lock = rules.get("locked_up_to") or ""

    if lock and line.date <= lock:
        return LineSuggestion(line, "Flag", "High", f"Dated in a filed VAT period (on or before {lock}) - don't post", hard_flag=True)

    # ---- Worldpay
    if "WORLDPAY" in text and "BF2019" in text:
        return LineSuggestion(line, "Flag", "High",
                              "Worldpay direct debit: the monthly charges (split Exempt / Standard on Credit Charges 7901 "
                              "using the invoice's VAT breakdown) or a chargeback - needs the Worldpay invoice/case",
                              contact="Worldpay", nominal="Credit Charges (7901)", hard_flag=True)
    if "WORLDPAY" in text and money_in:
        m = re.search(r"WORLDPAY\s+(\d{2})(\d{2})", text)
        when = f" - takings of {m.group(1)}/{m.group(2)}" if m else ""
        return LineSuggestion(line, "Transfer", "High", f"Worldpay payout{when}: transfer from 1230. "
                              "Check the 1230 card receipts for that day add up to it",
                              transfer_account=WORLDPAY_1230)
    # ---- Stripe
    if "STRIPE" in text and money_in:
        return LineSuggestion(line, "Transfer", "High", "Stripe payout: transfer from Stripe (10000) - match the existing "
                              "transfer if Sage's Stripe connection already made one", transfer_account=STRIPE_10000)
    # ---- Capital on Tap
    if "CAPITAL ON TAP" in text and line.account == "9771" and not money_in:
        return LineSuggestion(line, "Transfer", "High", "Card repayment: transfer 9771 -> Capital on Tap (1260)",
                              transfer_account=COT_1260)
    if line.account == "COT" and money_in and ("PAYMENT MADE" in text or "DIRECTDEBIT" in text.replace(" ", "")):
        return LineSuggestion(line, "Transfer", "High", "Card repayment: MATCH the transfer already made from the 9771 side "
                              "(9771 -> Capital on Tap) - don't create a second one", transfer_account=MAIN_9771)

    # ---- fixed bank-text rules from the rules file (wages, pension, eBay fees ...)
    for r in rules.get("bank_text_rules", []) or []:
        words = [w.upper() for w in (r["contains"] if isinstance(r["contains"], list) else [r["contains"]])]
        way = r.get("direction", "any")
        if any(w in text for w in words) and (way == "any" or (way == "in") == money_in):
            if r.get("action", "Create") == "Flag":
                return LineSuggestion(line, "Flag", "High", r.get("why", "ICS rule: needs you"), hard_flag=True)
            return LineSuggestion(line, "Create", "High", r.get("why", "ICS bank-text rule"), contact=r.get("contact", ""),
                                  nominal=r.get("nominal", ""), vat=r.get("vat", ""))

    # ---- open invoices (AutoEntry purchase invoices, sales invoices)
    alias = _alias_hit(aliases or {}, line.description)
    hit = _match_invoice(line, invoices, set(rules.get("catch_all_contacts", [])), alias)
    if hit:
        return hit

    # ---- transfers seen before (personal spending to 1200 / 1240, cash, etc.)
    side = "sales" if money_in else "purchases"
    seen = _transfer_hit(transfers, line.description)
    coded = (history.suggest_coding(memory, alias, side) if alias else None) or history.suggest_coding(memory, line.description, side)
    if seen and coded:
        t_n = sum(seen.values())
        if coded.times_seen >= 3 * t_n:
            seen = None                                  # mostly a normal purchase (e.g. Amazon), now and then personal
        elif t_n < 3 * coded.times_seen:
            return LineSuggestion(line, "Flag", "High",
                                  f"Sometimes a transfer ({', '.join(f'{a} x{c}' for a, c in seen.most_common())}), sometimes "
                                  f"a {coded.usual_ledger} cost (x{coded.times_seen}) - which is this one?", hard_flag=True)
    if seen:
        (acc, n), *rest = seen.most_common()
        if rest and rest[0][1] / n >= 0.25:
            return LineSuggestion(line, "Flag", "High", "This bank text has gone to different accounts before: "
                                  + ", ".join(f"{a} x{c}" for a, c in seen.most_common()) + " - which one?", hard_flag=True)
        return LineSuggestion(line, "Transfer", "High" if n >= 2 else "Medium",
                              f"Same bank text posted as a transfer to {acc} {n} time(s) before", transfer_account=acc)

    # ---- already typed into Sage by hand (e.g. by a director) -> match it, never create a second one
    e = _already_entered(line, entered or [])
    if e:
        return LineSuggestion(line, "Match", "Medium" if e["_sure"] else "Low",
                              f"Already entered in Sage on {e['date']} ({e.get('description') or e.get('contact') or 'no details'}) "
                              "- match it, don't create a duplicate", contact=e.get("contact", ""))

    # ---- coding memory
    h = coded
    if h:
        nominal, reason = h.usual_ledger, f"Coded this way {h.times_seen} time(s) ({h.share:.0%} of the time)"
        if nominal.startswith("Stock - Raw Materials (1000)"):
            nominal, reason = "Cost of Sales - Goods (5000)", reason + "; history said Stock 1000, ICS rule says 5000"
        override = _rule_override(rules, h.payee)
        if override:
            nominal, reason = override, f"ICS rule for {h.payee}"
        conf = h.confidence if not h.payee in rules.get("catch_all_contacts", []) else "Low"
        return LineSuggestion(line, "Create", conf, reason, contact=h.payee, nominal=nominal, vat=h.usual_tax)

    return LineSuggestion(line, "Flag", "Low", "Never seen this payee before - the AI will take a look, or you decide")


def _rule_override(rules: dict, payee: str) -> str:
    """Nominal fixed by a rule in the rules file, e.g. Jivaji -> Computer & Software (7550)."""
    for o in rules.get("nominal_overrides", []) or []:
        if history.normalise_payee(o["payee"]) == history.normalise_payee(payee):
            return o["nominal"]
    return ""


def suggest_all(lines: list[FeedLine], **ctx) -> list[LineSuggestion]:
    return [suggest_line(ln, **ctx) for ln in lines]
