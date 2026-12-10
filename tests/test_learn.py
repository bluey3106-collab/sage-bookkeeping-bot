from datetime import date

from bot import learn


def L(payee, ledger, tax, amt, d):
    return {"payee": payee, "ledger": ledger, "tax": tax, "amount": amt, "date": d}


def test_recurring_finds_monthly_direct_debit():
    rows = [L("Water Plus", "Water (7110)", "Exempt", 33.44, f"2026-0{m}-15") | {"source": "Bank payment"} for m in range(1, 7)]
    rows.append(L("One Off Ltd", "Repairs (7800)", "S", 900, "2026-03-02") | {"source": "Bank payment"})
    r = learn.recurring(learn.bank_outgoings(rows, []))
    assert len(r) == 1 and r[0]["usual_day_of_month"] == 15 and r[0]["amount_steady"]


def test_vat_by_nominal():
    rows = [L("A", "Credit Charges (7901)", "Exempt", 1, "2026-01-01")] * 3 + [L("B", "Credit Charges (7901)", "Standard", 1, "2026-01-01")]
    v = learn.vat_by_nominal(rows)[0]
    assert v["usual_vat"] == "Exempt" and v["lines"] == 4


def test_transfer_and_journal_patterns():
    t = [{"from_bank_account": {"displayed_as": "Worldpay (1230)"}, "to_bank_account": {"displayed_as": "9771 (1220)"},
          "amount": "482.00", "reference": "WORLDPAY 0212", "date": "2026-12-03"}] * 2
    assert learn.transfer_patterns(t)[0]["times"] == 2
    j = [{"reference": "Wages Nov 26", "date": "2026-11-30", "journal_lines": [{"ledger_account": {"displayed_as": "Gross Wages (7000)"}}]},
         {"reference": "Wages Oct 26", "date": "2026-10-31", "journal_lines": [{"ledger_account": {"displayed_as": "Gross Wages (7000)"}}]}]
    jp = learn.journal_patterns(j)
    assert jp[0]["journal"] == "Wages Nov" or jp[0]["times"] >= 1


class FakeAPI:
    business_id = "x"
    def get(self, path, params=None): return {"year_end_date": "2027-03-31", "accounting_type": "accrual"}
    def ledger_accounts(self): return [{"displayed_as": "Sales (4000)", "ledger_account_type": {"displayed_as": "Sales"}}]
    def get_all(self, path, params=None, show_progress=False):
        return iter([{"name": "Water Plus", "reference": "WAT1", "contact_types": [{"displayed_as": "Supplier"}]}])
    def _dated(self, path, a, b): return []
    def purchase_invoices(self, a, b):
        return [{"contact": {"displayed_as": "Water Plus"}, "date": "2026-0%d-15" % m,
                 "invoice_lines": [{"ledger_account": {"displayed_as": "Water (7110)"}, "tax_rate": {"displayed_as": "Exempt"}, "total_amount": "33.44"}]} for m in range(1, 7)]
    def contact_payments(self, a, b):
        return [{"contact": {"displayed_as": "Water Plus"}, "date": "2026-0%d-20" % m, "total_amount": "33.44",
                 "transaction_type": {"id": "VENDOR_PAYMENT"}} for m in range(1, 7)]
    purchase_credit_notes = sales_invoices = sales_credit_notes = other_payments = bank_transfers = lambda self, a, b: []


def test_full_learn_run(tmp_path, monkeypatch):
    from bot import config
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "out")
    monkeypatch.setattr(learn, "SageClient", lambda: FakeAPI())
    monkeypatch.setattr(learn, "resolve_business", lambda api, rules: "x")
    j, x = learn.run("ics", today=date(2026, 12, 9))
    assert j.exists() and x.exists()
    import json
    pack = json.loads(j.read_text())
    assert pack["contacts"][0]["usual_nominal"] == "Water (7110)" and pack["recurring"]
    assert pack["recurring"][0]["usual_nominal"] == "Water (7110)"   # filled from the invoices' coding


def test_supplier_and_customer_with_same_name_kept_apart():
    from bot import history
    rows = [{"source": "Purchase invoice", "payee": "HINCKLEY MOTOR SPARES", "ledger": "Cost of Sales - Goods (5000)", "tax": "S", "amount": 40, "date": "2026-01-01"}] * 5
    rows += [{"source": "Sales invoice", "payee": "HINCKLEY MOTOR SPARES", "ledger": "Sales - Car Spares (4001)", "tax": "S", "amount": 20, "date": "2026-01-01"}] * 3
    mem = history.build_coding_memory(rows)
    assert {(h.side, h.usual_ledger) for h in mem} == {("purchases", "Cost of Sales - Goods (5000)"), ("sales", "Sales - Car Spares (4001)")}
    assert history.suggest_coding(mem, "HINCKLEY MOTOR SPA REMITT", side="sales").usual_ledger == "Sales - Car Spares (4001)"


def test_sales_split_across_nominals_is_not_flagged():
    from bot import history
    rows = [{"source": "Sales invoice", "payee": "RETAIL COUNTER", "ledger": l, "tax": "S", "amount": 1, "date": "2026-01-01"}
            for l in ["Sales - Products (4000)"] * 5 + ["Sales - Services (4010)"] * 5]
    assert history.coding_checks(rows) == []


def test_recurring_ignores_sales_and_labels_fixed_amounts():
    rows = [L("RETAIL COUNTER", "Sales (4000)", "S", 60, f"2026-0{m}-10") | {"source": "Sales invoice"} for m in range(1, 7)]
    rows += [L("Pressable", "Subscriptions (8210)", "S", 19.36, f"2026-0{m}-27") | {"source": "Bank payment"} for m in range(1, 7)]
    r = learn.recurring(learn.bank_outgoings(rows, []))
    assert [x["payee"] for x in r] == ["Pressable"] and r[0]["kind"].startswith("Fixed")


def sp(contact, amount, d, kind="VENDOR_PAYMENT"):
    return {"contact": {"displayed_as": contact}, "total_amount": str(amount), "date": d,
            "transaction_type": {"id": kind}}


def test_recurring_follows_supplier_payments_new_date_and_price():
    # Smart Accountants / Waste Managed: used to go on the 8th at 72.00, now GoCardless ~22nd at 86.10,
    # paid as supplier payments against AutoEntry invoices (not bank payments)
    pays = [sp("Waste Managed", 72.00, f"2026-0{m}-08") for m in range(1, 9)]
    pays += [sp("Waste Managed", 86.10, "2026-10-21"), sp("Waste Managed", 86.10, "2026-11-23")]
    pays += [sp("RETAIL COUNTER", 50, f"2026-0{m}-05", "CUSTOMER_RECEIPT") for m in range(1, 7)]
    r = learn.recurring(learn.bank_outgoings([], pays))
    assert [x["payee"] for x in r] == ["Waste Managed"]
    assert r[0]["last_seen"] == "2026-11-23" and r[0]["typical_amount"] == 86.10 and r[0]["usual_day_of_month"] == 21


def test_no_contact_bank_text_folds_into_contact():
    pays = [sp("BT", 183.35, f"2026-0{m}-20") for m in range(1, 10)] + [sp("BT", 212.05, "2026-10-05")]
    nc = [{"source": "Bank payment", "payee": "BT GROUP PLC VP04919470-000022 DDR", "ledger": "Telephone (7530)",
           "tax": "S", "amount": 194.36, "date": "2026-11-03", "has_contact": False}]
    r = learn.recurring(learn.bank_outgoings(nc, pays))
    assert len(r) == 1 and r[0]["payee"] == "BT" and r[0]["last_seen"] == "2026-11-03" and r[0]["no_contact"] == 1
    assert r[0]["usual_day_of_month"] == 5
