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
    assert wb.sheetnames == ["Summary", "Allocations", "Bank feed", "AutoEntry", "Emails", "Coding memory", "Unpaid & credits"]
    assert wb["Allocations"]["H2"].value == "High"
    assert wb["Allocations"].data_validations.dataValidation
