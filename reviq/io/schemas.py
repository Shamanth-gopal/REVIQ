"""Sheet and column specifications.

Each column spec maps a canonical engine name to the Excel header(s) it may appear under.
Headers are matched after normalisation (case, spacing and dash style ignored). An alias
ending in ``*`` matches any header that starts with it.
"""
from __future__ import annotations

from dataclasses import dataclass, field

REC = "Ratable – recurring"
OTR = "Ratable – one-time fee"
PIT = "Point in time"
USG = "Usage – as incurred"
PATTERNS = (REC, OTR, PIT, USG)
BILLING_INTERVAL = {"Annual": 12, "Quarterly": 3, "Monthly": 1}


@dataclass(frozen=True)
class Col:
    name: str
    aliases: tuple[str, ...]
    kind: str = "str"          # str | date | num | int
    required: bool = True


@dataclass(frozen=True)
class Sheet:
    name: str
    cols: tuple[Col, ...]
    key: str | None = None
    required: bool = True
    aliases: tuple[str, ...] = field(default_factory=tuple)


def c(name, *aliases, kind="str", required=True):
    return Col(name, aliases, kind, required)


SHEETS: dict[str, Sheet] = {
    "customers": Sheet("Customers", (
        c("customer_id", "Customer ID"), c("customer_name", "Customer name"), c("country", "Country"),
        c("state", "State (India only)", "State", required=False), c("segment", "Segment", required=False),
        c("channel", "Acquisition channel", required=False), c("customer_since", "Customer since", kind="date", required=False),
    ), key="customer_id"),
    "contracts": Sheet("Contracts", (
        c("contract_id", "Contract ID"), c("customer_id", "Customer ID"), c("contract_type", "Contract type"),
        c("parent_id", "Parent contract ID", required=False), c("signed_date", "Order signed date", kind="date"),
        c("start", "Contract start", kind="date"), c("end", "Contract end", kind="date"),
        c("term_months", "Term (months)", kind="int"), c("billing_frequency", "Billing frequency"),
        c("billing_timing", "Billing timing", required=False), c("allocation_basis", "Allocation basis"),
        c("status", "Contract status", required=False), c("termination_date", "Termination effective date", kind="date", required=False),
        c("termination_terms", "Termination terms", required=False), c("notes", "Notes", required=False),
    ), key="contract_id"),
    "lines": Sheet("Contract_Lines", (
        c("line_id", "Line ID"), c("contract_id", "Contract ID"), c("customer_id", "Customer ID"), c("sku", "SKU"),
        c("product", "Product / service", required=False), c("pattern", "Revenue pattern"),
        c("quantity", "Quantity", kind="num"), c("list_price", "List price per unit per month", kind="num"),
        c("discount", "Discount %", kind="num"), c("one_time_fee", "One-time fee (invoiced)", kind="num"),
        c("ssp", "Standalone selling price (total)", "Standalone selling price*", kind="num"),
        c("service_start", "Service start", kind="date"), c("service_end", "Service end", kind="date"),
        c("delivery_date", "Delivery date", kind="date", required=False),
        c("included_units", "Included units per month", kind="num", required=False),
        c("overage_rate", "Overage rate per 1,000 units", "Overage rate*", kind="num", required=False),
    ), key="line_id"),
    "usage": Sheet("Usage", (
        c("usage_month", "Usage month", kind="date"), c("line_id", "Line ID"), c("customer_id", "Customer ID", required=False),
        c("included_units", "Included units", kind="num"), c("actual_units", "Actual units", kind="num"),
        c("overage_rate", "Overage rate per 1,000 units", "Overage rate*", kind="num"),
    ), required=False),
    "invoices": Sheet("Invoices", (
        c("invoice_no", "Invoice no.", "Invoice no", "Invoice number"), c("invoice_date", "Invoice date", kind="date"),
        c("doc_type", "Document type"), c("customer_id", "Customer ID"), c("contract_id", "Contract ID"),
        c("line_id", "Line ID"), c("sku", "SKU", required=False), c("period_from", "Service period from", kind="date"),
        c("period_to", "Service period to", kind="date"), c("taxable_value", "Taxable value", kind="num"),
        c("tax_type", "Tax type"), c("cgst", "CGST", kind="num"), c("sgst", "SGST", kind="num"),
        c("igst", "IGST", kind="num"), c("invoice_total", "Invoice total", kind="num", required=False),
    )),
    "gl": Sheet("GL_Revenue", (
        c("period", "Posting period", kind="date"), c("je_ref", "JE reference", required=False),
        c("customer_id", "Customer ID", required=False), c("contract_id", "Contract ID", required=False),
        c("line_id", "Line ID"), c("gl_code", "GL code", required=False), c("gl_account", "GL account", required=False),
        c("amount", "Amount (INR, credit)", "Amount*", kind="num"), c("narration", "Narration", required=False),
    )),
    "opening": Sheet("Opening_Balances", (
        c("line_id", "Line ID"), c("contract_id", "Contract ID", required=False), c("customer_id", "Customer ID", required=False),
        c("balance", "Deferred revenue / (unbilled revenue)*", "Opening balance*", kind="num"),
    ), required=False),
    "tb": Sheet("GL_Trial_Balance", (
        c("month_end", "Month-end", "Month end", kind="date"), c("revenue", "Revenue per GL (month)", "Revenue*", kind="num", required=False),
        c("deferred_closing", "Deferred revenue net of unbilled*", "Deferred revenue*", kind="num"),
    ), required=False),
    "opex": Sheet("Opex", (
        c("month", "Month", kind="date"), c("sm_spend", "Sales & marketing spend", "Sales and marketing*", kind="num"),
        c("cost_of_revenue", "Cost of revenue*", kind="num"),
    ), required=False),
}

SETTINGS_SHEET = "Company_Settings"
SETTINGS_KEYS = {
    "company name": "company_name", "product": "product", "registered state (gst)": "state",
    "fy start": "fy_start", "fy end": "fy_end", "opening balance date": "opening_date",
    "functional currency": "currency",
}
