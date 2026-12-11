from collections import Counter

from bot import feed_suggest as fs
from bot.allocations import OpenItem
from bot.history import PayeeHabit

RULES = {"locked_up_to": "2026-09-30", "catch_all_contacts": ["RETAIL COUNTER", "Amazon"],
         "nominal_overrides": [{"payee": "Jivaji Auto Factors Ltd", "nominal": "Computer & Software (7550)"}]}


def habit(payee, ledger, side="purchases", n=10, share=1.0, tax="Standard 20.00%"):
    return PayeeHabit(payee=payee, usual_ledger=ledger, usual_tax=tax, times_seen=n, share=share,
                      other_codings="", last_date="2026-11-01", typical_amount=0, side=side)


MEM = [habit("PENINSULA Business", "HR Fees (7621)"),
       habit("Jivaji Auto Factors Ltd", "Consultancy & Professional Fees (7620)"),
       habit("CEL TRADE Car Electronics LTD", "Stock - Raw Materials (1000)"),
       habit("Amazon", "Cost of Sales - Goods (5000)", share=0.8)]
TRANSFERS = fs.transfer_memory([
    {"from_bank_account": {"displayed_as": fs.MAIN_9771}, "to_bank_account": {"displayed_as": "Shane's Personal Account 8719 (1200)"},
     "reference": "201996 63828719 ROAD TAX"}] * 3 + [
    {"from_bank_account": {"displayed_as": fs.MAIN_9771}, "to_bank_account": {"displayed_as": "Shane - Directors Loan Account (1240)"},
     "reference": "www.fiverr.com CYPRUS ON"}] * 2 + [
    {"from_bank_account": {"displayed_as": fs.MAIN_9771}, "to_bank_account": {"displayed_as": "Shane's Personal Account 8719 (1200)"},
     "reference": "MOBILE-CH"}, {"from_bank_account": {"displayed_as": fs.MAIN_9771},
     "to_bank_account": {"displayed_as": "Shane - Directors Loan Account (1240)"}, "reference": "MOBILE-CH"}])
INV = [OpenItem("Purchase invoice", "supplier", "Jivaji Auto Factors Ltd", "2026-11-02", "86701", 14400),
       OpenItem("Sales invoice", "customer", "Sandicliffe Motors Leicester", "2026-11-20", "SI-5003", 24000),
       OpenItem("Purchase invoice", "supplier", "HINCKLEY MOTOR SPARES", "2026-11-20", "HMS-1", 670194)]


ALIASES = fs.bank_aliases([{"contact": {"displayed_as": "CEL TRADE Car Electronics LTD"},
                            "reference": "CELTRADE ICS GROUP FT"}] * 3)


def go(desc, amount, d="2026-12-08", account="9771", entered=None):
    return fs.suggest_line(fs.FeedLine(account, d, desc, amount), rules=RULES, memory=MEM,
                           transfers=TRANSFERS, invoices=INV, entered=entered, aliases=ALIASES)


def test_worldpay_payout_is_transfer_with_sale_date():
    s = go("WORLDPAY 0212 WORLDPAY", 482.00)
    assert s.action == "Transfer" and s.transfer_account == fs.WORLDPAY_1230 and "02/12" in s.reason


def test_worldpay_charges_always_flagged():
    s = go("WORLDPAY BF2019 467331587 FIRST DDR PAYMENT", -573.42)
    assert s.action == "Flag" and s.hard_flag


def test_stripe_and_capital_on_tap():
    assert go("Stripe Payments UK STRIPE", 786.92).transfer_account == fs.STRIPE_10000
    assert go("CAPITAL ON TAP CBBWXET DD", -2500).transfer_account == fs.COT_1260


def test_locked_period():
    s = go("PENINSULA Business", -176.41, d="2026-09-15")
    assert s.action == "Flag" and s.hard_flag


def test_match_by_invoice_number_in_bank_text():
    s = go("JIVAJI AUTO FACTOR INV 86701 FT", -144.00)
    assert s.action == "Match" and s.confidence == "High" and s.match_refs == ["86701"]


def test_match_sales_invoice_reference():
    s = go("SANDICLIFFE INV SI-5003 B", 240.00)
    assert s.action == "Match" and s.contact.startswith("Sandicliffe")


def test_match_by_truncated_name_and_amount():
    s = go("HINCKLEY MOTOR SPA REMITT", -6701.94)
    assert s.action == "Match" and s.contact == "HINCKLEY MOTOR SPARES"


def test_personal_spending_follows_history_and_flags_when_split():
    s = go("201996 63828719 ROAD TAX", -45)
    assert s.action == "Transfer" and "1200" in s.transfer_account
    assert "1240" in go("www.fiverr.com CYPRUS ON", -20).transfer_account
    assert go("MOBILE-CH", -30).action == "Flag"


def test_coding_memory_with_stock_rule_and_override():
    assert go("PENINSULA Business", -176.41).nominal == "HR Fees (7621)"
    assert go("CELTRADE ICS GROUP FT", -99).nominal == "Cost of Sales - Goods (5000)"
    s = go("JIVAJI AUTO FACTOR", -50)          # no invoice of 50 -> create, but rule says 7550
    assert s.action == "Create" and s.nominal == "Computer & Software (7550)"


def test_catch_all_is_low_confidence():
    assert go("AMAZON.CO.UK - 3528008547", -23.99).confidence == "Low"


def test_director_already_entered_it():
    e = [{"date": "2026-12-06", "amount": -199.99, "description": "laptop bag - Shane", "reconciled": False}]
    s = go("SOME SHOP LONDON", -199.99, entered=e)
    assert s.action == "Match" and "duplicate" in s.reason and s.confidence == "Low"
    other = [{"date": "2026-12-06", "amount": -199.99, "contact": "Berkley Estates", "description": "SI-5202", "reconciled": False}]
    assert go("SOME SHOP LONDON", -199.99, entered=other).action != "Match"


def test_unknown_payee_flagged_low():
    s = go("BRAND NEW PLACE LTD", -12.00)
    assert s.action == "Flag" and not s.hard_flag


def test_amazon_mostly_purchase_not_transfer():
    tr = fs.transfer_memory([{"from_bank_account": {"displayed_as": fs.MAIN_9771},
                              "to_bank_account": {"displayed_as": "Shane's Personal Account 8719 (1200)"}, "reference": "AMAZON.CO.UK"}])
    s = fs.suggest_line(fs.FeedLine("9771", "2026-12-08", "AMAZON UK* TN8WK9P ON 19 NOV BDC AMAZON.UK", -42.99), rules=RULES,
                        memory=[habit("Amazon", "Cost of Sales - Goods (5000)", n=200)], transfers=tr, invoices=[])
    assert s.action == "Create" and s.contact == "Amazon"


def test_bank_text_rules_wages():
    rules = RULES | {"bank_text_rules": [{"contains": ["ICS WAGES", "SALARY"], "direction": "out",
                                          "nominal": "Net Wages (2250)", "vat": "No VAT"}]}
    s = fs.suggest_line(fs.FeedLine("9771", "2026-12-08", "KIN SUN TAO ICS WAGES FT", -1848.35), rules=rules,
                        memory=[], transfers={}, invoices=[])
    assert s.action == "Create" and s.nominal == "Net Wages (2250)"


def test_cot_card_text_matches_contact_invoice():
    inv = [OpenItem("Purchase invoice", "supplier", "P.F. Jones (Diesel Services) Ltd", "2026-11-18", "PF1", 441200)]
    s = fs.suggest_line(fs.FeedLine("COT", "2026-11-19", "PF JONES LTD - +441618724755 - Card Ending: 0890", -4412.00),
                        rules=RULES, memory=[], transfers={}, invoices=inv)
    assert s.action == "Match" and s.contact.startswith("P.F. Jones")
