from datetime import date

import pytest
from openpyxl import load_workbook

from bot import allocations as al
from bot import history, review_sheet
from bot.sage_api import ReadOnlyError, SageClient


def test_payee_names_normalise():
    assert history.normalise_payee("SCREWFIX DIRECT LTD*1234") == "screwfix direct"
    assert history.normalise_payee("Screwfix Direct Ltd") == "screwfix direct"


def test_coding_memory_picks_usual_code():
    lines = [{"payee": "Screwfix Direct Ltd", "ledger": "7300 Repairs", "tax": "Standard 20%", "amount": 40, "date": f"2026-0{m}-01"} for m in range(1, 5)]
    lines.append({"payee": "SCREWFIX DIRECT LTD", "ledger": "5000 Purchases", "tax": "Standard 20%", "amount": 90, "date": "2026-06-01"})
    mem = history.build_coding_memory(lines)
    assert len(mem) == 1
    h = mem[0]
    assert h.usual_ledger == "7300 Repairs" and h.times_seen == 5 and h.share == 0.8
    assert h.confidence == "Medium"
    assert history.suggest_coding(mem, "SCREWFIX DIRECT*9981 LEICESTER").payee == "Screwfix Direct Ltd"


def inv(contact, ref, amt, d="2026-10-01", side="supplier"):
    return al.OpenItem("Purchase invoice", side, contact, d, ref, al.pence(amt))


def poa(contact, ref, amt, side="supplier"):
    return al.OpenItem("Payment on account", side, contact, "2026-11-01", ref, al.pence(amt))


def test_exact_amount_match_is_high():
    s = al.suggest([poa("Euro Car Parts", "", 120.50)], [inv("Euro Car Parts", "INV1", 120.50), inv("Euro Car Parts", "INV2", 80)])
    assert s[0].confidence == "High" and s[0].invoices[0].ref == "INV1" and s[0].leftover == 0


def test_reference_match_beats_amount():
    s = al.suggest([poa("GSF", "PAY INV2 THANKS", 80)], [inv("GSF", "INV1", 80), inv("GSF", "INV2", 80)])
    assert s[0].invoices[0].ref == "INV2" and s[0].confidence == "High"


def test_combination_match():
    s = al.suggest([poa("GSF", "", 150)], [inv("GSF", "A", 100), inv("GSF", "B", 50), inv("GSF", "C", 70)])
    assert {i.ref for i in s[0].invoices} == {"A", "B"} and s[0].confidence == "Medium"


def test_wrong_contact_is_not_matched():
    s = al.suggest([poa("GSF", "", 80)], [inv("Halfords", "X", 80)])
    assert s[0].invoices == [] and s[0].confidence == "Low"


def test_same_invoice_not_used_twice():
    s = al.suggest([poa("GSF", "", 80), poa("GSF", "", 80)], [inv("GSF", "A", 80)])
    assert len(s[0].invoices) == 1 and s[1].invoices == []


def test_payments_on_account_parsed_from_sage_json():
    raw = [{"id": "p1", "date": "2026-11-02", "reference": "SJK0425", "contact": {"displayed_as": "GSF"},
            "transaction_type": {"id": "VENDOR_PAYMENT"}, "payment_on_account": {"outstanding_amount": "25.00"}},
           {"id": "p2", "contact": {"displayed_as": "GSF"}, "transaction_type": {"id": "VENDOR_PAYMENT"}, "payment_on_account": None}]
    items = al.payments_on_account(raw)
    assert len(items) == 1 and items[0].outstanding == 2500 and items[0].side == "supplier"


def test_read_only_blocks_posting():
    api = SageClient(token_provider=lambda: "x")
    with pytest.raises(ReadOnlyError):
        api._request("POST", "contact_allocations", json={})


def test_review_sheet_builds(tmp_path):
    s = al.suggest([poa("GSF", "", 80)], [inv("GSF", "A", 80)])
    mem = history.build_coding_memory([{"payee": "GSF", "ledger": "5000", "tax": "20%", "amount": 1, "date": "2026-01-01"}])
    out = review_sheet.build(tmp_path / "r.xlsx", "In Car Services", "2026-12-04", suggestions=s, memory=mem,
                             unpaid=[inv("GSF", "A", 80)], bank_accounts=[{"displayed_as": "HSBC", "balance": "1000.00"}], notes=["test"])
    wb = load_workbook(out)
    assert wb.sheetnames == ["Summary", "Allocations", "Backlog", "Coding checks", "Bank feed", "AutoEntry", "Emails", "Coding memory", "Unpaid & credits"]
    assert wb["Backlog"]["H2"].value == "High"  # Nov 1 payment is >30 days before run date
    assert wb["Backlog"].data_validations.dataValidation


def test_ignores_invoices_long_after_payment():
    # RETAIL-style bug from the first ICS run: June payment matched to a November invoice
    s = al.suggest([poa("Lesta", "", 250)], [inv("Lesta", "SI-5445", 250, d="2027-03-06")])
    assert s[0].invoices == [] and "after" in s[0].reason


def test_invoice_shortly_after_payment_is_ok():
    s = al.suggest([poa("Lesta", "", 60)], [inv("Lesta", "SI-1", 60, d="2026-11-10")])
    assert s[0].invoices and s[0].confidence == "High"


def test_closest_date_wins_when_amounts_tie():
    s = al.suggest([poa("GSF", "", 80)], [inv("GSF", "OLD", 80, d="2026-01-01"), inv("GSF", "NEAR", 80, d="2026-10-28")])
    assert s[0].invoices[0].ref == "NEAR"


def test_catch_all_contact_needs_reference():
    items = [inv("RETAIL COUNTER", "SI-9", 50, d="2026-10-30")]
    assert al.suggest([poa("RETAIL COUNTER", "", 50)], items, catch_all=["Retail Counter"])[0].invoices == []
    assert al.suggest([poa("RETAIL COUNTER", "SI-9", 50)], items, catch_all=["Retail Counter"])[0].confidence == "High"


def test_coding_checks_spot_stock_split_and_vat():
    rows = [{"payee": "Ebay Purchases", "ledger": "Cost of Sales - Goods (5000)", "tax": "Standard 20.00%", "amount": 1}] * 6
    rows += [{"payee": "Ebay Purchases", "ledger": "Stock - Raw Materials (1000)", "tax": "Standard 20.00%", "amount": 1}] * 4
    rows += [{"payee": "Worldpay", "ledger": "Credit Charges (7901)", "tax": t, "amount": 1} for t in ["Exempt 0.00%"] * 3 + ["Standard 20.00%"] * 3]
    issues = {(c["payee"], c["issue"][:20]) for c in history.coding_checks(rows)}
    assert ("Ebay Purchases", "Split between Stock ") in issues
    assert ("Ebay Purchases", "Coded to different n") in issues
    assert ("Worldpay", "Different VAT rates ") in issues
