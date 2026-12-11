from pathlib import Path

from bot import capture_report, feed_test
from bot.feed_suggest import LineSuggestion, FeedLine

SAMPLE = """# capture

## 9771 - 1 line waiting

| # | Date | Bank description (word for word) | Money out | Money in | What Sage shows | Buttons |
|---|---|---|---|---|---|---|
| 1 | Wed 2 Dec 2026 | JAMAL J JAV FT | | £300.00 | Match found | Match |

### 9771 - processed

| # | Bank date | Bank description (word for word) | Out | In | How (processed on) | Type | Contact / accounts | Ledger | VAT | Reference on card |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 2026-11-30 | GBP FASTER PAYMENT WORLDPAY 2811 WORL BGC | | £682.97 | Transferred 1 Dec | Bank Transfer | Credit Card Control Worldpay → In Car Services 9771 | | | x |
| 2 | 2026-11-30 | GLEN LAING-GEDDES ICS WAGES FT | £1,418.77 | | Created 1 Dec | Other Payment | | 2250 - Net Wages | No VAT | x |
| 3 | 2026-11-26 | `V12 SPORTS &amp; CLASS 5535 BGC` | | £360.00 | Matched 1 Dec | Customer Receipt | V12 Sports & Classics | | | x |
| 4 | 2026-11-20 | LEENA x \\| y | | £1.00 | Matched 4 Dec | Sales Invoice | LP15 SKY \\| LEENA | | | x |
| 5 | 2026-12-02 | BERKLEY ESTA Berkley SI-5202 BGC | | £360.00 | Matched 4 Dec | Sales Invoice | Berkley Estates | | | x |

### Capital on Tap - processed

| # | Bank date | Bank description (word for word) | Out | In | How (processed on) | Type | Contact / accounts | Ledger | VAT | Reference on card |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 2026-12-07 | Payment made (DirectDebit) | | £21,797.82 | Matched 11 Dec | Bank Transfer | In Car Services 9771 → Capital on Tap | | | x |
"""


def test_parse(tmp_path):
    p = tmp_path / "c.md"
    p.write_text(SAMPLE, encoding="utf-8")
    rows = capture_report.parse(p)
    assert len(rows) == 7
    waiting, wp, wages, v12, leena, _berkley, cot = rows
    assert waiting[0].date == "2026-12-02" and waiting[0].amount == 300 and not waiting[1].how
    assert wp[1].how == "Transferred" and wp[1].processed_on == "2026-12-01"
    assert wages[0].amount == -1418.77 and wages[1].ledger.startswith("2250")
    assert v12[0].description == "V12 SPORTS & CLASS 5535 BGC"
    assert leena[1].contact == "LP15 SKY | LEENA"
    assert cot[0].account == "COT" and cot[1].type == "Bank Transfer"


def S(action, **kw):
    return LineSuggestion(FeedLine("9771", "2026-12-01", "x", 1), action, "High", "", **kw)


def test_verdicts():
    A = capture_report.Actual
    assert feed_test.verdict(S("Transfer", transfer_account="Credit Card Control Worldpay (1230)"),
                             A("Transferred", "", "Bank Transfer", "Credit Card Control Worldpay → In Car Services 9771"))[0] == "Agree"
    assert feed_test.verdict(S("Create", nominal="Net Wages (2250)"), A("Created", "", "Other Payment", "", "2250 - Net Wages"))[0] == "Agree"
    assert feed_test.verdict(S("Create", nominal="Telephone (7530)"), A("Created", "", "Other Payment", "", "2250 - Net Wages"))[0] == "Right action"
    assert feed_test.verdict(S("Match", contact="V12 Sports & Classics"), A("Matched", "", "Customer Receipt", "V12 Sports & Classics"))[0] == "Agree"
    assert feed_test.verdict(S("Create"), A("Matched", "", "Supplier Payment", "Amazon"))[0] == "Different"
    assert feed_test.verdict(S("Flag"), A("Matched", "", "Supplier Payment", "Amazon"))[0] == "Bot asked you"


class FakeSage:
    business_id = None
    def __init__(self, *a, **k): pass
    def businesses(self): return []
    def purchase_invoices(self, a, b):
        return [{"contact": {"displayed_as": "Ebay Purchases"}, "date": "2026-06-01", "outstanding_amount": "0",
                 "total_amount": "10", "invoice_lines": [{"ledger_account": {"displayed_as": "Cost of Sales - Goods (5000)"},
                 "tax_rate": {"displayed_as": "Standard 20.00%"}, "total_amount": "10"}]}]
    def sales_invoices(self, a, b):
        return [{"id": "inv1", "contact": {"displayed_as": "LP15 SKY | LEENA"}, "date": "2026-11-18", "invoice_number": "SI-1",
                 "outstanding_amount": "0", "total_amount": "1.00", "invoice_lines": []},
                {"id": "inv2", "contact": {"displayed_as": "Berkley Estates"}, "date": "2026-10-01", "invoice_number": "SI-5202",
                 "outstanding_amount": "0", "total_amount": "360.00", "invoice_lines": []}]
    def other_payments(self, a, b):
        return [{"transaction_type": {"id": "OTHER_PAYMENT"}, "date": "2026-10-31", "reference": "GLEN LAING-GEDDES ICS WAGES FT",
                 "bank_account": {"displayed_as": "In Car Services 9771 (1220)"}, "total_amount": "1418.77", "created_at": "2026-11-01T09:00:00Z",
                 "payment_lines": [{"ledger_account": {"displayed_as": "Net Wages (2250)"}, "tax_rate": {"displayed_as": "No VAT"},
                                    "total_amount": "1418.77"}]}]
    def contact_payments(self, a, b):
        return [{"transaction_type": {"id": "CUSTOMER_RECEIPT"}, "date": "2026-11-26", "contact": {"displayed_as": "V12 Sports & Classics"},
                 "reference": "V12 SPORTS & CLASS 5535", "bank_account": {"displayed_as": "In Car Services 9771 (1220)"},
                 "total_amount": "360.00", "created_at": "2026-11-27T10:00:00Z"},
                {"transaction_type": {"id": "CUSTOMER_RECEIPT"}, "date": "2026-12-02", "contact": {"displayed_as": "Berkley Estates"},
                 "reference": "BERKLEY ESTA Berkley SI-5", "bank_account": {"displayed_as": "In Car Services 9771 (1220)"},
                 "total_amount": "360.00", "created_at": "2026-12-04T10:00:00Z",
                 "allocated_artefacts": [{"artefact": {"id": "inv2"}, "amount": "360.00"}]}]
    def bank_transfers(self, a, b): return []


def test_full_feed_test_run(tmp_path, monkeypatch):
    from bot import config
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "out")
    monkeypatch.setattr(feed_test, "SageClient", FakeSage)
    p = tmp_path / "c.md"
    p.write_text(SAMPLE, encoding="utf-8")
    out = feed_test.run("ics", p)
    import openpyxl
    wb = openpyxl.load_workbook(out)
    res = {r[2]: r[16] for r in wb["Lines"].iter_rows(min_row=2, values_only=True)}
    assert res["GBP FASTER PAYMENT WORLDPAY 2811 WORL BGC"] == "Agree"
    assert res["GLEN LAING-GEDDES ICS WAGES FT"] == "Agree"
    assert res["V12 SPORTS & CLASS 5535 BGC"] == "Agree"          # receipt already in Sage before processing
    assert res["Payment made (DirectDebit)"] == "Agree"
    assert res["BERKLEY ESTA Berkley SI-5202 BGC"] == "Agree"       # invoice paid since -> rebuilt as open
    assert len(res) == 6
