"""Billing reconciliation: invoices raised vs contract billing events, plus GST checks."""
from __future__ import annotations

import datetime as dt

import pandas as pd

from reviq.engine.dates import eom
from reviq.recon.exceptions import Finding, entry, mon


def line_month_table(schedules, invoices: pd.DataFrame) -> pd.DataFrame:
    """Expected vs invoiced (net of GST) by line and invoice month."""
    exp = schedules.billing.copy()
    inv = invoices.copy()
    inv["month_end"] = inv.invoice_date.map(eom)
    act = inv.pivot_table(index="line_id", columns="month_end", values="taxable_value", aggfunc="sum")
    act = act.reindex(index=exp.index, columns=exp.columns).fillna(0.0)
    return exp, act, act - exp


def _actual_tax_type(r) -> str:
    if (r.cgst or 0) != 0 or (r.sgst or 0) != 0:
        return "CGST+SGST"
    if (r.igst or 0) != 0:
        return "IGST"
    return "Nil"


def gst_check(invoices: pd.DataFrame, customers: pd.DataFrame, settings: dict, cfg: dict) -> pd.DataFrame:
    cust = customers.set_index("customer_id")
    rate = cfg["gst"]["rate"]
    out = invoices.copy()

    def expected_type(cid):
        if cid not in cust.index:
            return "Unknown customer"
        c = cust.loc[cid]
        if str(c.country).strip().lower() != "india":
            return cfg["gst"]["export_tax_type"]
        return "CGST+SGST" if str(c.state).strip().lower() == str(settings.get("state", "")).strip().lower() else "IGST"

    out["expected_tax_type"] = out.customer_id.map(expected_type)
    out["expected_gst"] = [0.0 if t == cfg["gst"]["export_tax_type"] else round(v * rate, 2)
                           for t, v in zip(out.expected_tax_type, out.taxable_value)]
    out["gst_charged"] = out.cgst.fillna(0) + out.sgst.fillna(0) + out.igst.fillna(0)
    out["gst_difference"] = out.gst_charged - out.expected_gst
    out["charged_type"] = out.apply(_actual_tax_type, axis=1)
    exp_basic = out.expected_tax_type.replace({cfg["gst"]["export_tax_type"]: "Nil"})
    out["gst_status"] = "OK"
    out.loc[out.charged_type != exp_basic, "gst_status"] = "Wrong tax type"
    out.loc[(out.gst_status == "OK") & (out.gst_difference.abs() >= 1), "gst_status"] = "Wrong GST amount"
    label_mismatch = out.tax_type.fillna("") != out.expected_tax_type
    out.loc[(out.gst_status == "OK") & label_mismatch & (out.charged_type != "Nil"), "gst_status"] = "Tax type label mismatch"
    return out


def reconcile_billing(lines: pd.DataFrame, schedules, invoices: pd.DataFrame, customers: pd.DataFrame,
                      settings: dict, cfg: dict) -> tuple[list[Finding], pd.DataFrame, dict]:
    thr = cfg["thresholds"]["difference"]
    grace = cfg["thresholds"]["late_invoice_grace_days"]
    acc = cfg["gl_accounts"]
    fy_start, fy_end = settings["fy_start"], settings["fy_end"]
    L = lines.set_index("line_id")
    findings: list[Finding] = []

    gst = gst_check(invoices, customers, settings, cfg)
    gst_rate_of = gst.set_index(gst.index).apply(lambda r: (r.gst_charged / r.taxable_value) if r.taxable_value else 0, axis=1)

    exp = schedules.expected_invoices
    exp = exp[(exp.invoice_date >= fy_start) & (exp.invoice_date <= fy_end)].copy()
    inv = invoices.copy()
    inv["_used"] = False
    tax_inv = inv[inv.doc_type.str.lower().str.contains("invoice")]
    credit = inv[inv.doc_type.str.lower().str.contains("credit")]

    def ev(rows):
        return [{k: (v.isoformat() if isinstance(v, dt.date) else v) for k, v in r.items() if not k.startswith("_")}
                for r in rows.to_dict("records")]

    for _, e in exp.iterrows():
        ln = L.loc[e.line_id]
        m = tax_inv[(tax_inv.line_id == e.line_id) & (tax_inv.period_from == e.period_from)].sort_values("invoice_date")
        if m.empty:
            if e.invoice_date <= fy_end:
                findings.append(Finding(
                    "BILL_MISSING", ln.customer_id, ln.contract_id, e.line_id, mon(e.invoice_date),
                    f"No invoice for service period {e.period_from:%d-%b-%y} to {e.period_to:%d-%b-%y} "
                    f"(expected {e.amount:,.0f} on {e.invoice_date:%d-%b-%y}).",
                    "Raise the invoice; until then the amount is unbilled.",
                    fy_impact=-e.amount, max_monthly_impact=e.amount,
                    evidence=[{"expected_invoice": {k: str(v) for k, v in e.items()}}],
                    entries=[entry(acc["trade_receivables"], debit=e.amount, narration="Raise missing invoice (plus GST)"),
                             entry(acc["deferred_revenue"], credit=e.amount, narration="Billed in advance")]))
            continue
        first = m.iloc[0]
        inv.loc[first.name, "_used"] = True
        diff = float(first.taxable_value - e.amount)
        if abs(diff) >= thr:
            r = gst_rate_of.loc[first.name]
            findings.append(Finding(
                "BILL_PRICE", ln.customer_id, ln.contract_id, e.line_id, mon(first.invoice_date),
                f"Invoice {first.invoice_no} taxable value {first.taxable_value:,.0f} vs contract {e.amount:,.0f}.",
                "Issue a credit/debit note for the difference.", fy_impact=diff, max_monthly_impact=abs(diff),
                evidence=ev(m.head(1)),
                entries=[entry(acc["deferred_revenue"], debit=diff, narration="Reverse over-billing"),
                         entry(acc["output_gst"], debit=diff * r, narration="Reverse GST on over-billing") if r else None,
                         entry(acc["trade_receivables"], credit=diff * (1 + r), narration="Credit note to customer")]))
            findings[-1].entries = [x for x in findings[-1].entries if x]
        if first.period_to != e.period_to:
            months_inv = (first.period_to.year - first.period_from.year) * 12 + first.period_to.month - first.period_from.month
            findings.append(Finding(
                "BILL_PERIOD_MISMATCH", ln.customer_id, ln.contract_id, e.line_id, mon(first.invoice_date),
                f"Invoice {first.invoice_no} shows service period to {first.period_to:%d-%b-%y}; contract period ends "
                f"{e.period_to:%d-%b-%y}.", "Correct the service period on the invoice; revenue follows the contract.",
                evidence=ev(m.head(1))))
        late = (first.invoice_date - e.invoice_date).days
        if late > grace:
            findings.append(Finding(
                "BILL_LATE", ln.customer_id, ln.contract_id, e.line_id,
                f"{mon(e.invoice_date)} → {mon(first.invoice_date)}",
                f"Invoice {first.invoice_no} dated {first.invoice_date:%d-%b-%y}, due {e.invoice_date:%d-%b-%y} ({late} days late).",
                "Timing only – amount was unbilled at the intervening month-end; tighten the billing calendar.",
                max_monthly_impact=e.amount, evidence=ev(m.head(1))))
        for _, d in m.iloc[1:].iterrows():
            inv.loc[d.name, "_used"] = True
            cn = credit[(credit.line_id == d.line_id) & (credit.period_from == d.period_from) &
                        ((credit.taxable_value + d.taxable_value).abs() < 1) & (credit.invoice_date >= d.invoice_date)]
            if not cn.empty:
                inv.loc[cn.index[0], "_used"] = True
                c0 = cn.iloc[0]
                findings.append(Finding(
                    "BILL_DUPLICATE", ln.customer_id, ln.contract_id, d.line_id, f"{mon(d.invoice_date)} → {mon(c0.invoice_date)}",
                    f"Invoice {d.invoice_no} duplicates {first.invoice_no}; reversed by credit note {c0.invoice_no} on "
                    f"{c0.invoice_date:%d-%b-%y}.",
                    "Resolved. Deferred revenue and receivables were overstated until the credit note.",
                    fy_impact=0.0, max_monthly_impact=float(d.taxable_value), status="Resolved – timing",
                    evidence=ev(pd.concat([m, cn.head(1)]))))
            else:
                findings.append(Finding(
                    "BILL_DUPLICATE", ln.customer_id, ln.contract_id, d.line_id, mon(d.invoice_date),
                    f"Invoice {d.invoice_no} duplicates {first.invoice_no}.", "Cancel with a credit note.",
                    fy_impact=float(d.taxable_value), max_monthly_impact=float(d.taxable_value), evidence=ev(m),
                    entries=[entry(acc["deferred_revenue"], debit=float(d.taxable_value), narration="Reverse duplicate"),
                             entry(acc["trade_receivables"], credit=float(d.taxable_value), narration="Credit note (plus GST)")]))

    for _, a in inv[(~inv._used)].iterrows():
        if a.line_id not in L.index:
            continue
        ln = L.loc[a.line_id]
        if "credit" in a.doc_type.lower():
            findings.append(Finding("BILL_CREDIT_NOTE", ln.customer_id, ln.contract_id, a.line_id, mon(a.invoice_date),
                                    f"Credit note {a.invoice_no} for {a.taxable_value:,.0f} has no matching duplicate or termination.",
                                    "Confirm the reason and approval for the credit note.", fy_impact=float(a.taxable_value),
                                    max_monthly_impact=abs(float(a.taxable_value)), evidence=ev(inv.loc[[a.name]])))
            continue
        r = gst_rate_of.loc[a.name]
        if ln.termination_date and a.period_from > ln.eff_end:
            findings.append(Finding(
                "BILL_AFTER_TERMINATION", ln.customer_id, ln.contract_id, a.line_id, mon(a.invoice_date),
                f"Invoice {a.invoice_no} ({a.taxable_value:,.0f}) is for {a.period_from:%d-%b-%y} onwards; contract terminated "
                f"{ln.termination_date:%d-%b-%y}.", "Cancel with a credit note for the taxable value and GST.",
                fy_impact=float(a.taxable_value), max_monthly_impact=float(a.taxable_value), evidence=ev(inv.loc[[a.name]]),
                entries=[entry(acc["deferred_revenue"], debit=float(a.taxable_value), narration="Reverse invoice after termination"),
                         entry(acc["output_gst"], debit=float(a.taxable_value) * r, narration="Reverse GST") if r else None,
                         entry(acc["trade_receivables"], credit=float(a.taxable_value) * (1 + r), narration="Credit note")]))
            findings[-1].entries = [x for x in findings[-1].entries if x]
        else:
            findings.append(Finding(
                "BILL_UNEXPECTED", ln.customer_id, ln.contract_id, a.line_id, mon(a.invoice_date),
                f"Invoice {a.invoice_no} ({a.taxable_value:,.0f}) for {a.period_from:%d-%b-%y} matches no contract billing event.",
                "Check the contract or cancel the invoice.", fy_impact=float(a.taxable_value),
                max_monthly_impact=float(a.taxable_value), evidence=ev(inv.loc[[a.name]])))

    # GST – one finding per invoice
    bad = gst[gst.gst_status != "OK"]
    for no, grp in bad.groupby("invoice_no", sort=False):
        g0 = grp.iloc[0]
        rule = "GST_TYPE" if (grp.gst_status == "Wrong tax type").any() else "GST_AMOUNT"
        if (grp.gst_status == "Tax type label mismatch").all():
            rule = "GST_TYPE"
        impact = float(grp.gst_difference.sum())
        if rule == "GST_TYPE" and g0.expected_tax_type == cfg["gst"]["export_tax_type"]:
            detail = f"Invoice {no}: {g0.charged_type} of {grp.gst_charged.sum():,.2f} charged on an export of services."
            fix = "Issue a credit note / revised invoice without GST (zero-rated under LUT); correct GSTR-1."
            ent = [entry(acc["output_gst"], debit=impact, narration="Reverse GST charged on export"),
                   entry(acc["trade_receivables"], credit=impact, narration="Credit note to customer")]
        elif rule == "GST_TYPE":
            detail = f"Invoice {no}: {g0.charged_type} charged; place of supply requires {g0.expected_tax_type}."
            fix = "Revise the invoice to the correct tax type (same total tax); correct GSTR-1 and the customer's ITC position."
            ent = [entry(acc["output_gst"] + f" – {g0.charged_type}", debit=float(grp.gst_charged.sum()), narration="Reverse wrong tax type"),
                   entry(acc["output_gst"] + f" – {g0.expected_tax_type}", credit=float(grp.expected_gst.sum()), narration="Book correct tax type")]
        else:
            detail = f"Invoice {no}: GST charged {grp.gst_charged.sum():,.2f} vs expected {grp.expected_gst.sum():,.2f}."
            fix = "Issue a GST credit/debit note for the difference."
            ent = []
        findings.append(Finding(rule, g0.customer_id, g0.contract_id, ", ".join(grp.line_id), mon(g0.invoice_date),
                                detail, fix, fy_impact=impact, max_monthly_impact=abs(impact),
                                evidence=ev(grp[["invoice_no", "invoice_date", "line_id", "taxable_value", "tax_type",
                                                 "cgst", "sgst", "igst", "expected_tax_type", "expected_gst"]]),
                                entries=ent))

    exp_t, act_t, dif_t = line_month_table(schedules, invoices)
    return findings, gst, {"expected": exp_t, "invoiced": act_t, "difference": dif_t}
