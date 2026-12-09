"""Read-only morning run for one client: pull from Sage, build the review sheet."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from . import allocations, checks, config, history, review_sheet
from .sage_api import SageError
from .sage_api import SageClient


def resolve_business(client: SageClient, rules: dict) -> str:
    if rules.get("sage_business_id"):
        return rules["sage_business_id"]
    needle = (rules.get("sage_business_name_contains") or rules["client_name"]).lower()
    hits = [b for b in client.businesses() if needle in (b.get("displayed_as") or b.get("name") or "").lower()]
    if len(hits) != 1:
        names = ", ".join(b.get("displayed_as", "?") for b in hits) or "none"
        raise SystemExit(f"Couldn't pick one Sage business for '{needle}' (found: {names}). "
                         "Put the ID in the rules file - run:  python -m bot businesses")
    return hits[0]["id"]


def run(client_key: str, today: date | None = None) -> Path:
    today = today or date.today()
    rules = config.load_rules(client_key)
    api = SageClient()                                # read-only
    api.business_id = resolve_business(api, rules)

    to_d = today.isoformat()
    hist_from = (today - timedelta(days=31 * int(rules.get("history_months", 12)))).isoformat()
    open_from = (today - timedelta(days=365 * 3)).isoformat()   # open items can be old
    notes: list[str] = []

    print("Reading bank accounts...")
    banks = api.bank_accounts()

    print("Reading 12 months of coding history...")
    lines = []
    for inv in api.purchase_invoices(hist_from, to_d):
        lines += history.lines_from_purchase_invoice(inv)
    for inv in api.sales_invoices(hist_from, to_d):
        lines += history.lines_from_sales_invoice(inv)
    for p in api.other_payments(hist_from, to_d):
        lines += history.lines_from_other_payment(p)
    memory = history.build_coding_memory(lines)
    checks = history.coding_checks(lines)

    print("Reading open invoices, credit notes and payments on account...")
    p_inv = allocations.open_invoices(api.purchase_invoices(open_from, to_d), "Purchase invoice", "supplier")
    s_inv = allocations.open_invoices(api.sales_invoices(open_from, to_d), "Sales invoice", "customer")
    p_cn = allocations.open_invoices(api.purchase_credit_notes(open_from, to_d), "Purchase credit note", "supplier")
    s_cn = allocations.open_invoices(api.sales_credit_notes(open_from, to_d), "Sales credit note", "customer")
    poa = allocations.payments_on_account(api.contact_payments(open_from, to_d))
    suggestions = allocations.suggest(poa + p_cn + s_cn, p_inv + s_inv,
                                      catch_all=rules.get("catch_all_contacts", []))

    if rules.get("monthly_journals"):
        print("Checking the monthly journals are all there...")
        jfrom = (today - timedelta(days=31 * 13)).isoformat()
        try:
            journals = api._dated("journals", jfrom, to_d)
            notes += checks.missing_monthly_journals(journals, rules["monthly_journals"], today)
        except SageError as e:
            notes.append(f"Couldn't read journals to check the monthly ones: {e}")

    if not rules.get("locked_up_to"):
        notes.append("No VAT lock date set in rules/ics.yaml (locked_up_to) - please fill it in.")

    out = config.OUTPUT_DIR / f"{rules['short_name']} review {to_d}.xlsx"
    review_sheet.build(out, rules["client_name"], to_d, suggestions=suggestions, memory=memory,
                       unpaid=p_inv + s_inv + p_cn + s_cn + poa, bank_accounts=banks, notes=notes,
                       checks=checks)
    return out
