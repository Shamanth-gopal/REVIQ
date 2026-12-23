"""Blank input template for users' own data.

The template has exactly the sheets and headers the loader reads, with dropdowns for coded
values, date and number checks, and a Guide sheet that explains every column with an
example. Build it with ``build_template()`` (returns bytes) or run
``python -m reviq.io.template`` to write ``templates/REVIQ_Input_Template.xlsx``.
"""
from __future__ import annotations

import io
from pathlib import Path

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from reviq.io.schemas import OTR, PIT, REC, USG

ROWS = 3000  # rows covered by formats and checks on each data sheet
FONT = "Arial"
F_N = Font(name=FONT, size=10)
F_B = Font(name=FONT, size=10, bold=True)
F_T = Font(name=FONT, size=14, bold=True, color="1F3864")
F_S = Font(name=FONT, size=10, italic=True, color="595959")
F_H = Font(name=FONT, size=10, bold=True, color="FFFFFF")
F_IN = Font(name=FONT, size=10, color="0000FF")
FILL_REQ = PatternFill("solid", fgColor="1F3864")      # column must be present / filled
FILL_OPT = PatternFill("solid", fgColor="5B7DB1")      # optional column
FILL_IN = PatternFill("solid", fgColor="FFF2CC")
FILL_SEC = PatternFill("solid", fgColor="D9E1F2")

LISTS = {
    "Revenue pattern": [REC, OTR, PIT, USG],
    "Contract type": ["New", "Renewal", "Expansion"],
    "Billing frequency": ["Monthly", "Quarterly", "Annual"],
    "Billing timing": ["In advance"],
    "Allocation basis": ["Line price", "Relative SSP"],
    "Contract status": ["Active", "Expired – renewed", "Expired – not renewed", "Terminated"],
    "Document type": ["Tax invoice", "Credit note"],
    "Tax type": ["CGST+SGST", "IGST", "Export – LUT (nil)"],
    "Segment": ["SMB", "Mid-market", "Enterprise"],
    "Indian state / UT": [
        "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
        "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana",
        "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep",
        "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry",
        "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
        "West Bengal"],
}

# (header, kind, column required, dropdown list, what to enter, example)
# kind: text | date | month | int | num | pct
SPEC: dict[str, list[tuple]] = {
    "Customers": [
        ("Customer ID", "text", True, None, "Unique code for the customer. Used to link every other sheet.", "CU001"),
        ("Customer name", "text", True, None, "Legal or trading name.", "Aaranya Builders Pvt Ltd"),
        ("Country", "text", True, None, "Country of the customer. 'India' means GST applies; any other country is treated as an export.", "India"),
        ("State (India only)", "text", False, "Indian state / UT", "State of the customer's GST registration. Leave blank for foreign customers. Compared with your registered state to decide CGST+SGST vs IGST.", "Maharashtra"),
        ("Segment", "text", False, "Segment", "Optional grouping for analysis.", "Mid-market"),
        ("Acquisition channel", "text", False, None, "Optional – how the customer was won.", "Outbound sales"),
        ("Customer since", "date", False, None, "Optional – first signing date.", "20-Jun-2025"),
    ],
    "Contracts": [
        ("Contract ID", "text", True, None, "Unique code for each contract, renewal or expansion order.", "K-101"),
        ("Customer ID", "text", True, None, "Must exist on the Customers sheet.", "CU001"),
        ("Contract type", "text", True, "Contract type", "New for a first contract, Renewal or Expansion for later orders. Renewals are reported separately in bookings.", "New"),
        ("Parent contract ID", "text", False, None, "For renewals and expansions – the contract they follow on from.", ""),
        ("Order signed date", "date", True, None, "Date the order was signed. Drives bookings.", "20-Jun-2025"),
        ("Contract start", "date", True, None, "First day of service. Use a day between 1 and 28.", "01-Jul-2025"),
        ("Contract end", "date", True, None, "Last day of service (inclusive), e.g. start + 12 months − 1 day.", "30-Jun-2026"),
        ("Term (months)", "int", True, None, "Whole months. Should be a multiple of the billing interval.", "12"),
        ("Billing frequency", "text", True, "Billing frequency", "How often subscription fees are invoiced.", "Annual"),
        ("Billing timing", "text", False, "Billing timing", "REVIQ assumes billing in advance at the start of each period.", "In advance"),
        ("Allocation basis", "text", True, "Allocation basis", "'Line price' normally. Use 'Relative SSP' for bundles where some items are free or priced below their standalone price – REVIQ then re-allocates the contract price.", "Line price"),
        ("Contract status", "text", False, "Contract status", "Informational.", "Active"),
        ("Termination effective date", "date", False, None, "Only for early termination – last day of service. Revenue stops here and is trued up to the fees due.", ""),
        ("Termination terms", "text", False, None, "Optional description of termination terms.", ""),
        ("Notes", "text", False, None, "Optional.", ""),
    ],
    "Contract_Lines": [
        ("Line ID", "text", True, None, "Unique code for each product or service on a contract (one performance obligation).", "K-101-01"),
        ("Contract ID", "text", True, None, "Must exist on the Contracts sheet.", "K-101"),
        ("Customer ID", "text", True, None, "Same customer as the contract.", "CU001"),
        ("SKU", "text", True, None, "Your product code.", "FP-CORE"),
        ("Product / service", "text", False, None, "Description.", "Core subscription (per user / month)"),
        ("Revenue pattern", "text", True, "Revenue pattern", "Ratable – recurring: subscriptions and support, recognised daily. Ratable – one-time fee: implementation/onboarding not distinct from the subscription. Point in time: distinct services such as training, recognised on delivery. Usage – as incurred: overage fees.", REC),
        ("Quantity", "num", True, None, "Seats or units for recurring lines; 1 for one-time and usage lines.", "50"),
        ("List price per unit per month", "num", True, None, "Recurring lines only – price per unit per month before discount. Leave blank for other lines.", "1200"),
        ("Discount %", "pct", True, None, "Recurring lines only – enter as a percentage (10%) or fraction (0.10). Leave 0 if none.", "10%"),
        ("One-time fee (invoiced)", "num", True, None, "One-time and point-in-time lines – the amount invoiced. Enter 0 if waived in a bundle. Blank for recurring and usage lines.", ""),
        ("Standalone selling price (total)", "num", True, None, "Needed for 'Relative SSP' contracts: the line's standalone price for the whole term. Recurring lines default to list price × quantity × months if blank.", "720000"),
        ("Service start", "date", True, None, "Usually the contract start.", "01-Jul-2025"),
        ("Service end", "date", True, None, "Usually the contract end. One-time fees are spread over this period.", "30-Jun-2026"),
        ("Delivery date", "date", False, None, "Point-in-time lines only – date the service was delivered.", ""),
        ("Included units per month", "num", False, None, "Usage lines only – monthly quota included in the subscription.", ""),
        ("Overage rate per 1,000 units", "num", False, None, "Usage lines only – price per 1,000 units above the quota.", ""),
    ],
    "Usage": [
        ("Usage month", "month", True, None, "First day of the month of usage.", "01-Apr-2026"),
        ("Line ID", "text", True, None, "A 'Usage – as incurred' line on Contract_Lines.", "K-102-03"),
        ("Customer ID", "text", False, None, "Optional.", "CU002"),
        ("Included units", "num", True, None, "Monthly quota.", "500000"),
        ("Actual units", "num", True, None, "Metered usage for the month.", "610000"),
        ("Overage rate per 1,000 units", "num", True, None, "Rate charged per 1,000 units above quota. Overage is invoiced on the 5th of the next month.", "400"),
    ],
    "Invoices": [
        ("Invoice no.", "text", True, None, "Invoice or credit note number. One row per invoice line.", "INV/26-27/0001"),
        ("Invoice date", "date", True, None, "Document date.", "01-Jul-2026"),
        ("Document type", "text", True, "Document type", "Tax invoice or Credit note.", "Tax invoice"),
        ("Customer ID", "text", True, None, "Billed customer.", "CU001"),
        ("Contract ID", "text", True, None, "Contract billed.", "K-101R"),
        ("Line ID", "text", True, None, "Contract line billed – REVIQ matches invoices to lines.", "K-101R-01"),
        ("SKU", "text", False, None, "Optional.", "FP-CORE"),
        ("Service period from", "date", True, None, "First day of the service period on the invoice.", "01-Jul-2026"),
        ("Service period to", "date", True, None, "Last day of the service period on the invoice.", "30-Jun-2027"),
        ("Taxable value", "num", True, None, "Net of GST. Credit notes as negative amounts.", "684000"),
        ("Tax type", "text", True, "Tax type", "Tax type shown on the invoice.", "CGST+SGST"),
        ("CGST", "num", True, None, "0 if not charged.", "61560"),
        ("SGST", "num", True, None, "0 if not charged.", "61560"),
        ("IGST", "num", True, None, "0 if not charged.", "0"),
        ("Invoice total", "num", False, None, "Taxable value + GST. Checked for arithmetic.", "807120"),
    ],
    "GL_Revenue": [
        ("Posting period", "date", True, None, "Month-end date of the revenue posting.", "31-Jul-2026"),
        ("JE reference", "text", False, None, "Journal reference.", "RV/202607/001"),
        ("Customer ID", "text", False, None, "Optional.", "CU001"),
        ("Contract ID", "text", False, None, "Optional.", "K-101R"),
        ("Line ID", "text", True, None, "Contract line the revenue relates to. Unknown lines are reported as unmapped.", "K-101R-01"),
        ("GL code", "text", False, None, "Optional.", "4101"),
        ("GL account", "text", False, None, "Used in proposed adjusting entries.", "Subscription revenue"),
        ("Amount (INR, credit)", "num", True, None, "Revenue credited, as a positive number. Reversals negative.", "57000"),
        ("Narration", "text", False, None, "Optional.", ""),
    ],
    "Opening_Balances": [
        ("Line ID", "text", True, None, "Lines with a balance at the opening date. Omit lines with nil balance.", "K-101-01"),
        ("Contract ID", "text", False, None, "Optional.", "K-101"),
        ("Customer ID", "text", False, None, "Optional.", "CU001"),
        ("Deferred revenue / (unbilled revenue) per GL at opening date", "num", True, None,
         "Positive = deferred revenue (contract liability); negative = unbilled revenue (contract asset), per your subledger.", "162000"),
    ],
    "GL_Trial_Balance": [
        ("Month-end", "date", True, None, "Each month-end of the financial year.", "30-Apr-2026"),
        ("Revenue per GL (month)", "num", False, None, "Total revenue for the month per the trial balance.", "735000"),
        ("Deferred revenue net of unbilled – closing per GL", "num", True, None,
         "Deferred revenue less unbilled revenue at month-end, per the trial balance.", "1184986"),
    ],
    "Opex": [
        ("Month", "month", True, None, "First day of each month.", "01-Apr-2026"),
        ("Sales & marketing spend", "num", True, None, "Fully loaded S&M cost – used for CAC.", "520000"),
        ("Cost of revenue", "num", True, None, "Hosting, support and third-party costs – used for gross margin.", "185000"),
    ],
}

SHEET_PURPOSE = {
    "Customers": ("Required", "Customer master – country and state decide the GST treatment."),
    "Contracts": ("Required", "One row per contract, renewal or expansion order."),
    "Contract_Lines": ("Required", "One row per product or service on each contract."),
    "Usage": ("If you bill usage", "Monthly metered usage for usage-based lines."),
    "Invoices": ("Required", "Billing system export – tax invoices and credit notes, one row per invoice line."),
    "GL_Revenue": ("Required", "Revenue postings from your ERP by contract line and month."),
    "Opening_Balances": ("Recommended", "Deferred / unbilled revenue per line at the opening date."),
    "GL_Trial_Balance": ("Recommended", "Monthly deferred revenue balance per the TB – needed for the deferred revenue walk."),
    "Opex": ("Optional", "Monthly S&M and cost of revenue – needed for CAC, LTV, payback and gross margin."),
}

SETTINGS = [
    ("Company name", "text", "Shown on reports."),
    ("Product", "text", "Optional."),
    ("Registered state (GST)", "state", "State of your GST registration – decides CGST+SGST vs IGST."),
    ("FY start", "date", "First day of the period to reconcile, e.g. 01-Apr-2026."),
    ("FY end", "date", "Last day of the period, e.g. 31-Mar-2027."),
    ("Opening balance date", "date", "Normally the day before FY start."),
    ("Functional currency", "text", "INR (REVIQ currently works in one currency)."),
]


def _fmt(kind):
    return {"date": "dd-mmm-yyyy", "month": "mmm-yyyy", "int": "0", "num": "#,##0.00", "pct": "0.0%"}.get(kind, "@")


def _lists_sheet(wb):
    ws = wb.create_sheet("Lists")
    refs = {}
    for j, (name, values) in enumerate(LISTS.items(), start=1):
        col = get_column_letter(j)
        ws.cell(row=1, column=j, value=name).font = F_B
        for i, v in enumerate(values, start=2):
            ws.cell(row=i, column=j, value=v).font = F_N
        ws.column_dimensions[col].width = max(14, max(len(v) for v in values) + 2)
        refs[name] = f"Lists!${col}$2:${col}${len(values) + 1}"
    ws.sheet_state = "hidden"
    return refs


def _guide(wb):
    ws = wb.active
    ws.title = "Guide"
    ws.sheet_view.showGridLines = False
    ws["A1"], ws["A1"].font = "REVIQ input template", F_T
    ws["A2"], ws["A2"].font = ("Fill in your data, save as .xlsx and upload it in the REVIQ app. "
                               "Do not rename sheets or headers; extra columns are ignored."), F_S
    r = 4
    ws.cell(row=r, column=1, value="Steps").font = F_B
    steps = [
        "1. Company_Settings: enter your company name, GST state and the period to reconcile (yellow cells).",
        "2. Customers → Contracts → Contract_Lines: one row per customer, contract and contract line. IDs must match across sheets.",
        "3. Invoices: paste the billing export for the period (one row per invoice line, credit notes negative).",
        "4. GL_Revenue: paste revenue postings by contract line and month.",
        "5. Opening_Balances and GL_Trial_Balance: deferred / unbilled revenue per your books (recommended).",
        "6. Usage and Opex if relevant. Leave a sheet empty (headers only) if it does not apply.",
        "7. Upload in the app. Data problems are listed on the Data quality tab before anything is reconciled.",
    ]
    for t in steps:
        r += 1
        ws.cell(row=r, column=1, value=t).font = F_N
    r += 2
    ws.cell(row=r, column=1, value="Colour key").font = F_B
    r += 1
    for fill, label in ((FILL_REQ, "Dark header – column must be present"), (FILL_OPT, "Light header – optional column"),
                        (FILL_IN, "Yellow – value to enter")):
        ws.cell(row=r, column=1).fill = fill
        ws.cell(row=r, column=2, value=label).font = F_N
        r += 1
    ws.cell(row=r, column=1, value="Dropdowns are provided for coded values; dates must be real Excel dates (dd-mmm-yyyy).").font = F_S
    r += 2

    ws.cell(row=r, column=1, value="Sheets").font = F_B
    r += 1
    for j, h in enumerate(("Sheet", "Needed", "Purpose"), start=1):
        c = ws.cell(row=r, column=j, value=h)
        c.font, c.fill = F_H, FILL_REQ
    for name, (need, purpose) in SHEET_PURPOSE.items():
        r += 1
        for j, v in enumerate((name, need, purpose), start=1):
            ws.cell(row=r, column=j, value=v).font = F_N
    r += 2

    ws.cell(row=r, column=1, value="Column dictionary (with an example value for each column)").font = F_B
    r += 1
    heads = ("Sheet", "Column", "Required column", "Format / allowed values", "What to enter", "Example")
    for j, h in enumerate(heads, start=1):
        c = ws.cell(row=r, column=j, value=h)
        c.font, c.fill = F_H, FILL_REQ
    for sheet, cols in SPEC.items():
        for header, kind, req, lst, desc, ex in cols:
            r += 1
            fmt = {"date": "Date (dd-mmm-yyyy)", "month": "Date – 1st of month", "int": "Whole number",
                   "num": "Number", "pct": "Percentage", "text": "Text"}[kind]
            if lst:
                fmt = "Dropdown: " + " / ".join(LISTS[lst]) if len(LISTS[lst]) <= 6 else "Dropdown (list of states / UTs)"
            vals = (sheet, header, "Yes" if req else "Optional", fmt, desc, ex)
            for j, v in enumerate(vals, start=1):
                c = ws.cell(row=r, column=j, value=v)
                c.font = F_N
                c.alignment = Alignment(wrap_text=True, vertical="top")
            if r % 2 == 0:
                for j in range(1, 7):
                    ws.cell(row=r, column=j).fill = FILL_SEC
    for col, w in zip("ABCDEF", (18, 34, 11, 36, 70, 28)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A4"


def _settings(wb, refs):
    ws = wb.create_sheet("Company_Settings")
    for j, h in enumerate(("Parameter", "Value", "Notes"), start=1):
        c = ws.cell(row=1, column=j, value=h)
        c.font, c.fill = F_H, FILL_REQ
    dv_state = DataValidation(type="list", formula1=f"={refs['Indian state / UT']}", allow_blank=True)
    dv_date = DataValidation(type="date", operator="greaterThan", formula1="DATE(2000,1,1)", allow_blank=True,
                             error="Enter a date, e.g. 01-Apr-2026", errorTitle="Date required")
    ws.add_data_validation(dv_state)
    ws.add_data_validation(dv_date)
    for i, (name, kind, note) in enumerate(SETTINGS, start=2):
        ws.cell(row=i, column=1, value=name).font = F_N
        v = ws.cell(row=i, column=2)
        v.fill, v.font = FILL_IN, F_IN
        if kind == "date":
            v.number_format = "dd-mmm-yyyy"
            dv_date.add(v.coordinate)
        elif kind == "state":
            dv_state.add(v.coordinate)
        if name == "Functional currency":
            v.value = "INR"
        ws.cell(row=i, column=3, value=note).font = F_S
    ws.cell(row=7, column=2).value = "=IF(B5=\"\",\"\",B5-1)"  # opening date defaults to the day before FY start
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 30
    ws.column_dimensions["C"].width = 64


def _data_sheet(wb, name, cols, refs):
    ws = wb.create_sheet(name)
    ws.freeze_panes = "A2"
    for j, (header, kind, req, lst, desc, ex) in enumerate(cols, start=1):
        col = get_column_letter(j)
        c = ws.cell(row=1, column=j, value=header)
        c.font, c.fill = F_H, (FILL_REQ if req else FILL_OPT)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.comment = Comment(f"{desc}\nExample: {ex}" if ex else desc, "REVIQ", width=320, height=140)
        ws.column_dimensions[col].width = max(12, min(30, len(header) + 2))
        rng = f"{col}2:{col}{ROWS}"
        for r in range(2, 3):  # format first data row; Excel extends formats as users type/paste
            ws.cell(row=r, column=j).number_format = _fmt(kind)
        ws.column_dimensions[col].number_format = _fmt(kind) if kind != "text" else "General"
        if lst:
            dv = DataValidation(type="list", formula1=f"={refs[lst]}", allow_blank=True,
                                error=f"Choose one of the {lst} values from the list.", errorTitle="Invalid value",
                                showErrorMessage=True)
        elif kind in ("date", "month"):
            dv = DataValidation(type="date", operator="greaterThan", formula1="DATE(2000,1,1)", allow_blank=True,
                                error="Enter a real date, e.g. 01-Apr-2026.", errorTitle="Date required", showErrorMessage=True)
        elif kind == "pct":
            dv = DataValidation(type="decimal", operator="between", formula1="0", formula2="0.9999", allow_blank=True,
                                error="Enter a discount between 0% and 99.99%.", errorTitle="Discount", showErrorMessage=True)
        elif kind == "int":
            dv = DataValidation(type="whole", operator="between", formula1="1", formula2="120", allow_blank=True,
                                error="Enter whole months (1–120).", errorTitle="Term", showErrorMessage=True)
        elif kind == "num":
            dv = DataValidation(type="decimal", operator="between", formula1="-1000000000000", formula2="1000000000000",
                                allow_blank=True, error="Enter a number.", errorTitle="Number required", showErrorMessage=True)
        else:
            dv = None
        if dv:
            ws.add_data_validation(dv)
            dv.add(rng)
    ws.row_dimensions[1].height = 42


def build_template() -> bytes:
    wb = Workbook()
    _guide(wb)
    refs = _lists_sheet(wb)
    _settings(wb, refs)
    for name, cols in SPEC.items():
        _data_sheet(wb, name, cols, refs)
    wb.move_sheet("Lists", offset=len(wb.sheetnames))
    for ws in wb.worksheets:
        ws.sheet_properties.tabColor = "1F3864" if ws.title in ("Guide", "Company_Settings") else "2E75B6"
    wb.active = 0
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[2] / "templates" / "REVIQ_Input_Template.xlsx"
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(build_template())
    print(f"Template written to {out}")
