"""Read and validate the input workbook into canonical DataFrames."""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import IO, Any

import pandas as pd

from reviq.engine.dates import edate, to_date
from reviq.io.schemas import (BILLING_INTERVAL, PATTERNS, SETTINGS_KEYS, SETTINGS_SHEET, SHEETS, USG, Sheet)


class LoadError(Exception):
    """Raised when the workbook cannot be used at all (missing required sheet or column)."""


@dataclass
class Issue:
    severity: str      # Error | Warning
    sheet: str
    row: int | None    # Excel row number
    message: str

    def as_dict(self):
        return {"Severity": self.severity, "Sheet": self.sheet, "Row": self.row, "Message": self.message}


@dataclass
class Dataset:
    settings: dict
    customers: pd.DataFrame
    contracts: pd.DataFrame
    lines: pd.DataFrame
    usage: pd.DataFrame
    invoices: pd.DataFrame
    gl: pd.DataFrame
    opening: pd.DataFrame
    tb: pd.DataFrame
    opex: pd.DataFrame
    issues: list[Issue] = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "Error"]


def _norm(s: Any) -> str:
    s = str(s or "").strip().lower().replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", s)


def _match(header: str, aliases: tuple[str, ...]) -> bool:
    h = _norm(header)
    for a in aliases:
        a2 = _norm(a)
        if a2.endswith("*"):
            if h.startswith(a2[:-1]):
                return True
        elif h == a2:
            return True
    return False


def _coerce(series: pd.Series, kind: str) -> pd.Series:
    if kind == "date":
        return series.map(to_date)
    if kind in ("num", "int"):
        out = pd.to_numeric(series, errors="coerce")
        return out
    return series.map(lambda v: None if v is None or (isinstance(v, float) and pd.isna(v)) else str(v).strip())


def _read_sheet(xls: pd.ExcelFile, spec: Sheet, issues: list[Issue]) -> pd.DataFrame:
    names = {_norm(n): n for n in xls.sheet_names}
    real = names.get(_norm(spec.name)) or next((names[_norm(a)] for a in spec.aliases if _norm(a) in names), None)
    if real is None:
        if spec.required:
            raise LoadError(f"Required sheet '{spec.name}' is missing.")
        issues.append(Issue("Warning", spec.name, None, "Sheet not found – treated as empty."))
        return pd.DataFrame({col.name: pd.Series(dtype=object) for col in spec.cols})
    raw = pd.read_excel(xls, sheet_name=real, header=0)
    raw = raw.dropna(how="all")
    out = pd.DataFrame(index=raw.index)
    for col in spec.cols:
        src = next((h for h in raw.columns if _match(h, (col.aliases))), None)
        if src is None:
            if col.required:
                raise LoadError(f"Sheet '{spec.name}' is missing required column '{col.aliases[0]}'.")
            out[col.name] = None
            continue
        out[col.name] = _coerce(raw[src], col.kind)
    out["_row"] = raw.index + 2  # Excel row number
    return out.reset_index(drop=True)


def _settings(xls: pd.ExcelFile, issues: list[Issue]) -> dict:
    names = {_norm(n): n for n in xls.sheet_names}
    if _norm(SETTINGS_SHEET) not in names:
        raise LoadError("Required sheet 'Company_Settings' is missing.")
    df = pd.read_excel(xls, sheet_name=names[_norm(SETTINGS_SHEET)], header=0)
    out: dict[str, Any] = {}
    for _, r in df.iterrows():
        key = SETTINGS_KEYS.get(_norm(r.iloc[0]))
        if key:
            out[key] = r.iloc[1]
    for k in ("fy_start", "fy_end", "opening_date"):
        out[k] = to_date(out.get(k))
    if not out.get("fy_start") or not out.get("fy_end"):
        raise LoadError("Company_Settings must contain 'FY start' and 'FY end'.")
    if not out.get("opening_date"):
        out["opening_date"] = out["fy_start"] - dt.timedelta(days=1)
        issues.append(Issue("Warning", SETTINGS_SHEET, None, "Opening balance date missing – using the day before FY start."))
    if not out.get("state"):
        issues.append(Issue("Error", SETTINGS_SHEET, None, "Registered state (GST) missing – GST checks cannot run."))
    out.setdefault("company_name", "Company")
    out.setdefault("currency", "INR")
    return out


def _validate(ds: Dataset) -> None:
    iss = ds.issues
    for attr, spec in (("customers", SHEETS["customers"]), ("contracts", SHEETS["contracts"]), ("lines", SHEETS["lines"])):
        df = getattr(ds, attr)
        dup = df[df[spec.key].duplicated(keep=False)]
        for _, r in dup.iterrows():
            iss.append(Issue("Error", spec.name, int(r["_row"]), f"Duplicate {spec.key}: {r[spec.key]}"))
        for _, r in df[df[spec.key].isna()].iterrows():
            iss.append(Issue("Error", spec.name, int(r["_row"]), f"Blank {spec.key}"))

    cust = set(ds.customers.customer_id.dropna())
    cons = set(ds.contracts.contract_id.dropna())
    lines = set(ds.lines.line_id.dropna())

    for _, r in ds.contracts.iterrows():
        row = int(r["_row"])
        if r.customer_id not in cust:
            iss.append(Issue("Error", "Contracts", row, f"Unknown customer {r.customer_id}"))
        if r.billing_frequency not in BILLING_INTERVAL:
            iss.append(Issue("Error", "Contracts", row, f"Unknown billing frequency '{r.billing_frequency}'"))
        if r.allocation_basis not in ("Line price", "Relative SSP"):
            iss.append(Issue("Error", "Contracts", row, f"Unknown allocation basis '{r.allocation_basis}'"))
        if r.start and r.end and r.end < r.start:
            iss.append(Issue("Error", "Contracts", row, "Contract end before start"))
        if r.start and r.end and pd.notna(r.term_months):
            if edate(r.start, int(r.term_months)) - dt.timedelta(days=1) != r.end:
                iss.append(Issue("Warning", "Contracts", row, "Term (months) does not match start/end dates"))
        if r.billing_frequency in BILLING_INTERVAL and pd.notna(r.term_months):
            if int(r.term_months) % BILLING_INTERVAL[r.billing_frequency]:
                iss.append(Issue("Warning", "Contracts", row, "Term is not a whole number of billing intervals"))
        if r.termination_date and r.start and r.termination_date < r.start:
            iss.append(Issue("Error", "Contracts", row, "Termination date before contract start"))

    for _, r in ds.lines.iterrows():
        row = int(r["_row"])
        if r.contract_id not in cons:
            iss.append(Issue("Error", "Contract_Lines", row, f"Unknown contract {r.contract_id}"))
        if r.pattern not in PATTERNS:
            iss.append(Issue("Error", "Contract_Lines", row, f"Unknown revenue pattern '{r.pattern}'"))
        if not r.service_start or not r.service_end:
            iss.append(Issue("Error", "Contract_Lines", row, "Service start/end missing"))
        elif r.service_end < r.service_start:
            iss.append(Issue("Error", "Contract_Lines", row, "Service end before start"))
        if pd.notna(r.discount) and not 0 <= r.discount < 1:
            iss.append(Issue("Error", "Contract_Lines", row, "Discount % must be a fraction between 0 and 1"))
        if r.pattern == "Point in time" and not r.delivery_date:
            iss.append(Issue("Warning", "Contract_Lines", row, "Point-in-time line has no delivery date – no revenue yet"))
        if r.pattern == USG and (pd.isna(r.included_units) or pd.isna(r.overage_rate)):
            iss.append(Issue("Warning", "Contract_Lines", row, "Usage line without quota or rate"))

    for name, df in (("Usage", ds.usage), ("Invoices", ds.invoices), ("GL_Revenue", ds.gl), ("Opening_Balances", ds.opening)):
        for _, r in df[~df.line_id.isin(lines)].iterrows():
            iss.append(Issue("Warning", name, int(r["_row"]), f"Line ID '{r.line_id}' not found in Contract_Lines"))

    if not ds.invoices.empty:
        tax = ds.invoices.cgst.fillna(0) + ds.invoices.sgst.fillna(0) + ds.invoices.igst.fillna(0)
        bad = ds.invoices[(ds.invoices.invoice_total.notna()) &
                          ((ds.invoices.taxable_value + tax - ds.invoices.invoice_total).abs() > 1)]
        for _, r in bad.iterrows():
            iss.append(Issue("Warning", "Invoices", int(r["_row"]), "Invoice total ≠ taxable value + GST"))


def load_workbook(source: str | IO[bytes]) -> Dataset:
    """Load the workbook. Raises LoadError for unusable files; other problems go to ``Dataset.issues``."""
    issues: list[Issue] = []
    xls = pd.ExcelFile(source)
    settings = _settings(xls, issues)
    frames = {k: _read_sheet(xls, spec, issues) for k, spec in SHEETS.items()}
    if frames["contracts"].empty or frames["lines"].empty:
        raise LoadError("No contracts or contract lines found. Fill in the Contracts and Contract_Lines sheets "
                        "(headers in row 1, data from row 2).")
    ds = Dataset(settings=settings, issues=issues, **frames)
    _validate(ds)
    return ds
