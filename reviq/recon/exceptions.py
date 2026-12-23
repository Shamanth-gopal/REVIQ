"""Exception model shared by every reconciliation."""
from __future__ import annotations

import datetime as dt
from dataclasses import asdict, dataclass, field

import pandas as pd

RULES = {
    "OPEN_BALANCE": ("Opening balance", "GL opening balance differs from the balance recomputed from the contract"),
    "BILL_MISSING": ("Billing", "Expected invoice not raised"),
    "BILL_DUPLICATE": ("Billing", "Duplicate invoice for the same line and service period"),
    "BILL_PRICE": ("Billing", "Invoice amount differs from contract price"),
    "BILL_LATE": ("Billing", "Invoice raised after the start of its billing period"),
    "BILL_PERIOD_MISMATCH": ("Billing data", "Service period on invoice does not match the contract billing period"),
    "BILL_AFTER_TERMINATION": ("Billing", "Invoice raised for a period after termination"),
    "BILL_UNEXPECTED": ("Billing", "Invoice does not match any expected billing event"),
    "BILL_CREDIT_NOTE": ("Billing", "Credit note not linked to a duplicate or termination"),
    "GST_TYPE": ("GST", "Wrong GST type for the place of supply"),
    "GST_AMOUNT": ("GST", "GST amount differs from taxable value × rate"),
    "REV_INVOICE_BASIS": ("Revenue", "Revenue recognised on invoice date instead of over the service period"),
    "REV_UPFRONT_ONE_TIME": ("Revenue", "Non-distinct one-time fee recognised upfront"),
    "REV_AFTER_TERMINATION": ("Revenue", "Termination not reflected in revenue"),
    "REV_MISSED_PERIOD": ("Revenue", "Revenue for a month missed and caught up later"),
    "REV_PRORATION": ("Revenue", "Partial month not prorated by days"),
    "REV_ALLOCATION": ("Revenue", "Transaction price not allocated on relative SSP"),
    "REV_MISPOSTING": ("Revenue", "Revenue posted to the wrong customer / contract line"),
    "REV_CUTOFF_USAGE": ("Revenue", "Usage revenue booked in the invoicing month, not the usage month"),
    "REV_UNMAPPED": ("Revenue", "GL revenue line not mapped to any contract line"),
    "REV_OTHER": ("Revenue", "Unclassified difference between GL and expected revenue"),
    "DEF_DIFFERENCE": ("Deferred revenue", "GL deferred revenue differs from the schedule (explained)"),
    "DEF_UNEXPLAINED": ("Deferred revenue", "Unexplained deferred revenue difference"),
    "USAGE_UNBILLED": ("Information", "Usage recognised but not yet invoiced at period end"),
}

TIMING_RULES = {"BILL_LATE", "BILL_DUPLICATE", "REV_MISSED_PERIOD", "REV_CUTOFF_USAGE", "REV_MISPOSTING"}


@dataclass
class Finding:
    rule: str
    customer_id: str | None
    contract_id: str | None
    line_id: str | None
    months: str
    detail: str
    correction: str
    fy_impact: float = 0.0
    max_monthly_impact: float = 0.0
    status: str = "Open"
    severity: str = ""
    evidence: list[dict] = field(default_factory=list)
    entries: list[dict] = field(default_factory=list)
    id: str = ""

    @property
    def area(self) -> str:
        return RULES[self.rule][0]

    @property
    def title(self) -> str:
        return RULES[self.rule][1]


def grade(f: Finding, diff_threshold: float, high_threshold: float) -> str:
    if f.rule == "USAGE_UNBILLED":
        return "Info"
    if f.rule.startswith("GST") or f.rule == "DEF_UNEXPLAINED":
        return "High"
    if abs(f.fy_impact) >= high_threshold:
        return "High"
    if f.rule not in TIMING_RULES and f.max_monthly_impact >= high_threshold:
        return "High"
    if f.rule in TIMING_RULES and abs(f.fy_impact) < diff_threshold:
        return "Low" if f.max_monthly_impact < high_threshold else "Medium"
    return "Medium"


def finalise(findings: list[Finding], diff_threshold: float, high_threshold: float) -> list[Finding]:
    order = list(RULES)
    findings.sort(key=lambda f: (order.index(f.rule), f.contract_id or "", f.line_id or ""))
    n = 0
    for f in findings:
        f.severity = grade(f, diff_threshold, high_threshold)
        if f.severity == "Info":
            f.id = f"I{sum(1 for g in findings if g.id.startswith('I')) + 1:02d}"
        else:
            n += 1
            f.id = f"X{n:03d}"
    return findings


def to_frame(findings: list[Finding]) -> pd.DataFrame:
    rows = []
    for f in findings:
        rows.append({
            "ID": f.id, "Severity": f.severity, "Area": f.area, "Rule": f.rule, "Title": f.title,
            "Customer": f.customer_id, "Contract": f.contract_id, "Line": f.line_id, "Month(s)": f.months,
            "Detail": f.detail, "Suggested correction": f.correction, "FY impact (INR)": round(f.fy_impact, 2),
            "Largest monthly impact (INR)": round(f.max_monthly_impact, 2), "Status": f.status,
        })
    return pd.DataFrame(rows)


def entries_frame(findings: list[Finding]) -> pd.DataFrame:
    rows = []
    for f in findings:
        for e in f.entries:
            rows.append({"Exception": f.id, "Rule": f.rule, "Line": f.line_id, **e})
    return pd.DataFrame(rows, columns=["Exception", "Rule", "Line", "Account", "Debit", "Credit", "Narration"])


def mon(d: dt.date) -> str:
    return d.strftime("%b-%y")


def entry(account: str, debit: float = 0.0, credit: float = 0.0, narration: str = "") -> dict:
    return {"Account": account, "Debit": round(debit, 2), "Credit": round(credit, 2), "Narration": narration}


__all__ = ["Finding", "RULES", "finalise", "to_frame", "entries_frame", "mon", "entry", "asdict"]
