"""Builds the morning review workbook."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from .allocations import Suggestion
from .history import PayeeHabit

ACCOUNTING = '_-£* #,##0.00_-;-£* #,##0.00_-;_-£* "-"??_-;_-@_-'
FONT = Font(name="Calibri", size=11)
BOLD = Font(name="Calibri", size=11, bold=True)
THIN_BOTTOM = Border(bottom=Side(style="thin"))
CONF_FILL = {"High": "E2EFDA", "Medium": "FFF2CC", "Low": "FCE4D6"}


def _header(ws, headers: list[str], widths: list[int]) -> None:
    ws.append(headers)
    for i, w in enumerate(widths, 1):
        c = ws.cell(row=1, column=i)
        c.font, c.border = BOLD, THIN_BOTTOM
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"


def _style_rows(ws, money_cols: tuple[int, ...] = (), conf_col: int | None = None) -> None:
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = FONT
            c.alignment = Alignment(vertical="top", wrap_text=True)
            if c.column in money_cols:
                c.number_format = ACCOUNTING
        if conf_col:
            fill = CONF_FILL.get(row[conf_col - 1].value)
            if fill:
                row[conf_col - 1].fill = PatternFill("solid", fgColor=fill)


def _decision_column(ws, col: int, n_rows: int) -> None:
    if n_rows == 0:
        return
    dv = DataValidation(type="list", formula1='"Approve,Change,Skip"', allow_blank=True)
    letter = get_column_letter(col)
    dv.add(f"{letter}2:{letter}{n_rows + 1}")
    ws.add_data_validation(dv)


def build(path: Path, client_name: str, run_date: str, *, suggestions: list[Suggestion],
          memory: list[PayeeHabit], unpaid: list, bank_accounts: list[dict], notes: list[str],
          checks: list[dict] = (), recent_days: int = 30) -> Path:
    wb = Workbook()
    cutoff = (date.fromisoformat(run_date) - timedelta(days=recent_days)).isoformat()
    recent = [s for s in suggestions if (s.item.date or "") >= cutoff]
    backlog = [s for s in suggestions if (s.item.date or "") < cutoff]

    # Summary ---------------------------------------------------------------
    ws = wb.active
    ws.title = "Summary"
    ws["A1"], ws["A1"].font = f"{client_name} - bookkeeping review {run_date}", Font(name="Calibri", size=14, bold=True)
    ws["A2"] = "READ-ONLY RUN: nothing has been posted to Sage."
    ws["A2"].font = Font(name="Calibri", size=11, bold=True, color="C00000")
    counts = {k: sum(1 for s in suggestions if s.confidence == k) for k in ("High", "Medium", "Low")}
    rows = [
        (f"Allocations - last {recent_days} days", len(recent)),
        ("Allocations - older backlog", len(backlog)),
        ("  - High confidence (all)", counts["High"]),
        ("  - Medium confidence (all)", counts["Medium"]),
        ("  - Needs you (all)", counts["Low"]),
        ("Coding checks to decide", len(checks)),
        ("Unpaid invoices / credits", len(unpaid)),
        ("Payees in coding memory", len(memory)),
    ]
    for i, (k, v) in enumerate(rows, start=4):
        ws.cell(row=i, column=1, value=k).font = FONT
        ws.cell(row=i, column=2, value=v).font = FONT
    r = 4 + len(rows) + 1
    ws.cell(row=r, column=1, value="Bank accounts in Sage").font = BOLD
    for acc in bank_accounts:
        r += 1
        bal = acc.get("balance")
        ws.cell(row=r, column=1, value=acc.get("displayed_as") or acc.get("name")).font = FONT
        ws.cell(row=r, column=2, value=(acc.get("bank_account_type") or {}).get("displayed_as", "")).font = FONT
        c = ws.cell(row=r, column=3, value=float(bal) if bal not in (None, "") else None)
        c.font, c.number_format = FONT, ACCOUNTING
    if notes:
        r += 2
        ws.cell(row=r, column=1, value="Notes").font = BOLD
        for n in notes:
            r += 1
            ws.cell(row=r, column=1, value=n).font = FONT
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width, ws.column_dimensions["C"].width = 48, 18, 16

    # Allocations: recent, then backlog --------------------------------------
    for title, items in ((f"Allocations", recent), ("Backlog", backlog)):
        ws = wb.create_sheet(title)
        _header(ws, ["Contact", "Type", "Date", "Reference", "Amount", "Allocate to", "Leftover",
                     "Confidence", "Reason", "Decision", "Change to"],
                [28, 18, 11, 18, 13, 40, 13, 11, 45, 11, 30])
        for s in items:
            ws.append([s.item.contact, s.item.kind, s.item.date, s.item.ref, s.item.outstanding / 100,
                       "\n".join(f"{i.ref or '(no ref)'} {i.date} £{i.outstanding / 100:,.2f}" for i in s.invoices) or "-",
                       s.leftover / 100 if s.invoices else None, s.confidence, s.reason, None, None])
        _style_rows(ws, money_cols=(5, 7), conf_col=8)
        _decision_column(ws, 10, len(items))

    # Coding checks -------------------------------------------------------------
    ws = wb.create_sheet("Coding checks")
    _header(ws, ["Payee", "What's inconsistent", "How it's been coded", "Lines", "Correct way (you decide)"],
            [32, 45, 60, 8, 40])
    for c in checks:
        ws.append([c["payee"], c["issue"], c["detail"], c["lines"], None])
    _style_rows(ws)

    # Placeholders for the next build steps -----------------------------------
    for name, text in [("Bank feed", "Coming next: suggestions for each line waiting on the bank feed screens."),
                       ("AutoEntry", "Coming next: checks on each AutoEntry item ready to publish."),
                       ("Emails", "Coming next: client queries with drafted replies.")]:
        w = wb.create_sheet(name)
        w["A1"], w["A1"].font = text, FONT
        w.column_dimensions["A"].width = 90

    # Coding memory -------------------------------------------------------------
    ws = wb.create_sheet("Coding memory")
    _header(ws, ["Payee", "Usual nominal", "Usual VAT", "Times seen", "Same coding %", "Confidence",
                 "Other codings used", "Last seen", "Typical amount"],
            [32, 30, 18, 11, 13, 11, 45, 11, 14])
    for h in memory:
        ws.append([h.payee, h.usual_ledger, h.usual_tax, h.times_seen, h.share, h.confidence,
                   h.other_codings, h.last_date, h.typical_amount])
    _style_rows(ws, money_cols=(9,), conf_col=6)
    for row in ws.iter_rows(min_row=2, min_col=5, max_col=5):
        row[0].number_format = "0%"

    # Unpaid ---------------------------------------------------------------------
    ws = wb.create_sheet("Unpaid & credits")
    _header(ws, ["Side", "Type", "Contact", "Date", "Reference", "Outstanding"], [10, 22, 30, 11, 30, 14])
    for i in sorted(unpaid, key=lambda x: (x.side, x.contact, x.date)):
        ws.append([i.side.title(), i.kind, i.contact, i.date, i.ref, i.outstanding / 100])
    _style_rows(ws, money_cols=(6,))

    for w in wb.worksheets:
        w.page_setup.orientation = "landscape"
        w.page_setup.fitToWidth, w.page_setup.fitToHeight = 1, 0
        w.sheet_properties.pageSetUpPr.fitToPage = True

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path
