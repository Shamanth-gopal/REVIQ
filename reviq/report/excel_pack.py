"""Formatted Excel reconciliation pack."""
from __future__ import annotations

import datetime as dt
import io

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from reviq.report.formatting import excel_inr_format

FONT = "Arial"
F_N = Font(name=FONT, size=10)
F_B = Font(name=FONT, size=10, bold=True)
F_T = Font(name=FONT, size=14, bold=True, color="1F3864")
F_S = Font(name=FONT, size=10, italic=True, color="595959")
F_H = Font(name=FONT, size=10, bold=True, color="FFFFFF")
FILL_H = PatternFill("solid", fgColor="1F3864")
FILL_T = PatternFill("solid", fgColor="D9E1F2")
SEV_FILL = {"High": "F8CBAD", "Medium": "FFE699", "Low": "E2EFDA", "Info": "DDEBF7"}


def _label(c):
    if isinstance(c, (dt.date, pd.Timestamp)):
        return pd.Timestamp(c).strftime("%b-%y")
    return str(c)


def _write_df(ws, df: pd.DataFrame, r0: int, c0: int = 1, index: bool = True, total: bool = False,
              pct_cols: tuple = (), wrap_cols: tuple = ()) -> int:
    data = df.reset_index() if index else df.copy()
    for j, col in enumerate(data.columns):
        cell = ws.cell(row=r0, column=c0 + j, value=_label(col))
        cell.font, cell.fill = F_H, FILL_H
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[r0].height = 30
    for i, row in enumerate(data.itertuples(index=False), start=1):
        for j, v in enumerate(row):
            if isinstance(v, float) and pd.isna(v):
                v = None
            if isinstance(v, pd.Timestamp):
                v = v.date()
            if hasattr(v, "item") and not isinstance(v, (str, bytes)):
                v = v.item()
            cell = ws.cell(row=r0 + i, column=c0 + j, value=v)
            cell.font = F_N
            name = str(data.columns[j])
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                cell.number_format = "0.0%" if name in pct_cols else excel_inr_format(v)
            elif isinstance(v, dt.date):
                cell.number_format = "dd-mmm-yy"
            if name in wrap_cols:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
    last = r0 + len(data)
    if total and len(data):
        last += 1
        ws.cell(row=last, column=c0, value="Total").font = F_B
        for j, col in enumerate(data.columns):
            if j == 0:
                continue
            if pd.api.types.is_numeric_dtype(data[col]):
                v = float(data[col].sum())
                cell = ws.cell(row=last, column=c0 + j, value=v)
                cell.font, cell.number_format = F_B, excel_inr_format(v)
        for j in range(len(data.columns)):
            ws.cell(row=last, column=c0 + j).fill = FILL_T
    return last


def _sheet(wb, name, title, subtitle=""):
    ws = wb.create_sheet(name)
    ws.sheet_view.showGridLines = False
    ws["A1"], ws["A1"].font = title, F_T
    if subtitle:
        ws["A2"], ws["A2"].font = subtitle, F_S
    return ws


def _widths(ws, first=14, rest=12, special: dict | None = None):
    for j in range(1, ws.max_column + 1):
        ws.column_dimensions[get_column_letter(j)].width = first if j == 1 else rest
    for k, v in (special or {}).items():
        ws.column_dimensions[k].width = v


def _with_fy(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["FY total"] = out.sum(axis=1)
    return out


def build_pack(res) -> bytes:
    s = res.data.settings
    sm = res.summary()
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.sheet_view.showGridLines = False
    ws["A1"], ws["A1"].font = f"REVIQ reconciliation pack – {s.get('company_name')}", F_T
    ws["A2"], ws["A2"].font = f"FY {s['fy_start']:%d-%b-%Y} to {s['fy_end']:%d-%b-%Y} · generated {dt.date.today():%d-%b-%Y}", F_S
    rows = [
        ("Revenue – expected per contracts", sm["revenue_expected"]), ("Revenue – booked in GL", sm["revenue_gl"]),
        ("Difference (GL − expected)", sm["revenue_gl"] - sm["revenue_expected"]),
        ("Billing – expected", sm["billing_expected"]), ("Billing – invoiced", sm["billing_invoiced"]),
        ("Deferred revenue (net) – schedule, FY end", sm["deferred_expected_close"]),
        ("Deferred revenue (net) – GL, FY end", sm["deferred_gl_close"]),
        ("Unexplained deferred revenue difference", sm["unexplained_close"]),
        ("Exceptions (excluding information items)", sm["exceptions"]), ("of which High severity", sm["high"]),
        ("Opening ARR", sm["opening_arr"]), ("Closing ARR", sm["closing_arr"]),
        ("Net revenue retention", sm["nrr"]), ("Gross revenue retention", sm["grr"]), ("RPO at FY end", sm["rpo"]),
    ]
    for i, (k, v) in enumerate(rows, start=4):
        ws.cell(row=i, column=1, value=k).font = F_N
        c = ws.cell(row=i, column=2, value=float(v) if not isinstance(v, int) else v)
        c.font = F_B
        c.number_format = "0.0%" if "retention" in k else excel_inr_format(v)
    ws.column_dimensions["A"].width = 46
    ws.column_dimensions["B"].width = 18
    ws.cell(row=21, column=1, value="All amounts in INR. Every figure is computed in Python from the input workbook; "
                                    "AI commentary, if any, is presented separately in the app.").font = F_S

    # Exceptions
    ex = res.exceptions
    w = _sheet(wb, "Exceptions", "Exception register", "Sorted by area. Status 'Resolved – timing' needs no correcting entry.")
    _write_df(w, ex, 4, index=False, wrap_cols=("Detail", "Suggested correction"))
    for i, sev in enumerate(ex.get("Severity", []), start=5):
        w.cell(row=i, column=2).fill = PatternFill("solid", fgColor=SEV_FILL.get(sev, "FFFFFF"))
    _widths(w, 7, 12, {"C": 14, "D": 20, "E": 34, "H": 16, "I": 16, "J": 60, "K": 48, "L": 14, "M": 14, "N": 16})
    w.freeze_panes = "A5"

    w = _sheet(wb, "Adjusting_Entries", "Proposed adjusting entries",
               "Draft entries for review. Year-end entries correct the FY-end cumulative position; timing items need no year-end entry.")
    _write_df(w, res.entries, 4, index=False)
    _widths(w, 10, 14, {"D": 46, "G": 50})

    L = res.lines.set_index("line_id")
    def labelled(df):
        out = df.copy()
        out.insert(0, "Customer", L.customer_id.reindex(out.index))
        out.insert(1, "Pattern", L.pattern.reindex(out.index))
        return out

    w = _sheet(wb, "Revenue_Schedule", "Expected revenue by line and month",
               "Recognised daily over the service period; monthly = change in cumulative revenue.")
    _write_df(w, labelled(_with_fy(res.schedules.revenue)), 4, total=True)
    _widths(w, 12, 12, {"C": 20}); w.freeze_panes = "D5"

    w = _sheet(wb, "Revenue_Recon", "Revenue reconciliation: GL − expected",
               "Positive = GL over-recognised. Lines with any monthly difference at or above the threshold are marked Investigate.")
    d = labelled(_with_fy(res.revenue["difference"]))
    d["Status"] = res.revenue["status"]
    last = _write_df(w, d, 4, total=True)
    w.cell(row=last + 2, column=1, value="Booked per GL").font = F_B
    last = _write_df(w, labelled(_with_fy(res.revenue["gl"])), last + 3, total=True)
    _widths(w, 12, 12, {"C": 20}); w.freeze_panes = "D5"

    w = _sheet(wb, "Billing_Recon", "Billing reconciliation: invoiced − expected (net of GST)",
               "By invoice month. Expected billing follows contract billing terms (in advance).")
    last = _write_df(w, labelled(_with_fy(res.billing["difference"])), 4, total=True)
    w.cell(row=last + 2, column=1, value="Expected billing").font = F_B
    last = _write_df(w, labelled(_with_fy(res.billing["expected"])), last + 3, total=True)
    w.cell(row=last + 2, column=1, value="Invoiced per billing system").font = F_B
    _write_df(w, labelled(_with_fy(res.billing["invoiced"])), last + 3, total=True)
    _widths(w, 12, 12, {"C": 20}); w.freeze_panes = "D5"

    w = _sheet(wb, "Deferred_Revenue", "Deferred revenue / (unbilled revenue) by line at month-end",
               "Cumulative expected billing − cumulative revenue. Positive = contract liability, negative = contract asset.")
    last = _write_df(w, labelled(res.schedules.deferred), 4, total=True)
    _widths(w, 12, 12, {"C": 20}); w.freeze_panes = "D5"

    w = _sheet(wb, "Deferred_Walk", "Deferred revenue reconciliation walk",
               "GL − expected = opening difference + cumulative billing difference − cumulative revenue difference.")
    _write_df(w, res.walk.rename_axis("Item"), 4)
    _widths(w, 44, 13)

    w = _sheet(wb, "GST_Check", "GST check by invoice line", "Expected tax type from place of supply; exports zero-rated under LUT.")
    g = res.gst[["invoice_no", "invoice_date", "doc_type", "customer_id", "line_id", "taxable_value", "tax_type",
                 "cgst", "sgst", "igst", "expected_tax_type", "expected_gst", "gst_charged", "gst_difference", "gst_status"]]
    _write_df(w, g, 4, index=False)
    _widths(w, 18, 13, {"G": 18, "K": 18, "O": 20}); w.freeze_panes = "A5"

    w = _sheet(wb, "SaaS_Metrics", "SaaS metrics", "MRR = contractual monthly fee of recurring lines active at month-end.")
    m = res.metrics["monthly"].T
    last = _write_df(w, m.rename_axis("Metric"), 4,
                     pct_cols=())
    for r in range(5, last + 1):
        if "%" in str(w.cell(row=r, column=1).value):
            for cidx in range(2, w.max_column + 1):
                w.cell(row=r, column=cidx).number_format = "0.0%"
    k = pd.DataFrame({"Value": res.metrics["kpis"]}).rename_axis("KPI")
    start = last + 3
    w.cell(row=start - 1, column=1, value="FY KPIs").font = F_B
    _write_df(w, k, start)
    for r in range(start + 1, start + 1 + len(k)):
        name = str(w.cell(row=r, column=1).value)
        if any(t in name for t in ("retention", "churn", "growth", "margin")):
            w.cell(row=r, column=2).number_format = "0.0%"
        elif "LTV :" in name or "payback" in name:
            w.cell(row=r, column=2).number_format = "0.0"
    _widths(w, 38, 12)

    w = _sheet(wb, "MRR_by_Customer", "MRR by customer at month-end")
    _write_df(w, res.metrics["mrr_by_customer"], 4, total=True)
    _widths(w, 12, 12)

    w = _sheet(wb, "RPO", "Remaining performance obligations at FY end (Ind AS 115.120)", "Excludes usage-based consideration.")
    _write_df(w, res.rpo, 4, index=False, total=True)
    _widths(w, 12, 16)

    w = _sheet(wb, "Line_Calc", "Line calculation base", "Effective dates, fees, SSP allocation and billing parameters.")
    _write_df(w, res.lines, 4, index=False)
    _widths(w, 11, 13, {"E": 30, "F": 20})

    w = _sheet(wb, "Data_Quality", "Data quality issues found on load")
    dq = res.data_quality
    if dq.empty:
        w["A4"], w["A4"].font = "No data quality issues found.", F_N
    else:
        _write_df(w, dq, 4, index=False)
    _widths(w, 10, 14, {"D": 80})

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
