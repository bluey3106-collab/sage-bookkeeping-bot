from datetime import date

from bot.checks import missing_monthly_journals

EXP = [{"name": "Depreciation", "match": "Depn"}, {"name": "Wages", "match": "Month"}]


def j(d, ref):
    return {"date": d, "reference": ref}


def test_flags_months_after_journals_stopped():
    js = [j(f"2026-{m:02d}-28", "Depn") for m in range(1, 10)] + \
         [j(f"2026-{m:02d}-30", "Month end wages") for m in range(1, 12)]
    notes = missing_monthly_journals(js, EXP, date(2026, 12, 9))
    assert len(notes) == 1
    assert "Depreciation" in notes[0] and "Oct 2026, Nov 2026" in notes[0]


def test_current_month_not_flagged_and_case_ignored():
    js = [j("2026-10-31", "DEPN oct"), j("2026-11-30", "depn nov")]
    assert missing_monthly_journals(js, EXP[:1], date(2026, 12, 9)) == []


def test_never_seen_is_flagged():
    notes = missing_monthly_journals([], EXP[:1], date(2026, 12, 9))
    assert "none found" in notes[0]


def test_year_boundary():
    js = [j("2026-11-30", "Depn")]
    notes = missing_monthly_journals(js, EXP[:1], date(2027, 1, 5))
    assert "Dec 2026" in notes[0]
