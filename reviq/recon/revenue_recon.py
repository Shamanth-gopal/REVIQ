"""Revenue reconciliation: GL revenue vs contract-based expected revenue, with root-cause rules."""
from __future__ import annotations

import pandas as pd

from reviq.engine.dates import eom
from reviq.io.schemas import OTR, REC, USG
from reviq.recon.exceptions import Finding, entry, mon


def gl_by_line(gl: pd.DataFrame, columns) -> tuple[pd.DataFrame, pd.DataFrame]:
    g = gl.copy()
    g["month_end"] = g.period.map(eom)
    piv = g.pivot_table(index="line_id", columns="month_end", values="amount", aggfunc="sum")
    piv = piv.reindex(columns=columns).fillna(0.0)
    return piv, g


def _close(a: float, b: float, thr: float) -> bool:
    return abs(a - b) < thr


def reconcile_revenue(lines: pd.DataFrame, schedules, gl: pd.DataFrame, invoices: pd.DataFrame,
                      cfg: dict) -> tuple[list[Finding], dict]:
    thr = cfg["thresholds"]["difference"]
    acc = cfg["gl_accounts"]
    expected = schedules.revenue
    cols = list(expected.columns)
    gl_piv, g = gl_by_line(gl, cols)
    known = set(expected.index)
    booked = gl_piv.reindex(index=expected.index).fillna(0.0)
    diff = booked - expected
    L = lines.set_index("line_id")
    gl_acc = g.dropna(subset=["gl_account"]).groupby("line_id").gl_account.first().to_dict()
    inv = invoices.copy()
    inv["month_end"] = inv.invoice_date.map(eom)
    inv_piv = inv.pivot_table(index="line_id", columns="month_end", values="taxable_value", aggfunc="sum") \
        .reindex(index=expected.index, columns=cols).fillna(0.0)

    findings: list[Finding] = []
    work = diff.copy()

    def rev_account(lid):
        return gl_acc.get(lid, "Revenue")

    # 1. mis-postings: equal and opposite differences on lines of different contracts in the same month
    for m in cols:
        pos = [l for l in work.index if work.at[l, m] >= thr]
        neg = [l for l in work.index if work.at[l, m] <= -thr and abs(booked.at[l, m]) < thr]
        for p in pos:
            for n in neg:
                if L.at[p, "contract_id"] == L.at[n, "contract_id"]:
                    continue
                if abs(work.at[p, m] + work.at[n, m]) < thr and abs(work.at[n, m]) >= thr:
                    amt = -work.at[n, m]
                    findings.append(Finding(
                        "REV_MISPOSTING", f"{L.at[p, 'customer_id']} / {L.at[n, 'customer_id']}",
                        f"{L.at[p, 'contract_id']} / {L.at[n, 'contract_id']}", f"{p} / {n}", mon(m),
                        f"{mon(m)} revenue of {n} ({amt:,.0f}) appears to be posted to {p}.",
                        "Reclassify between the two customers; no total P&L impact.",
                        fy_impact=0.0, max_monthly_impact=amt,
                        evidence=[{"line": p, "month": str(m), "gl": booked.at[p, m], "expected": expected.at[p, m]},
                                  {"line": n, "month": str(m), "gl": booked.at[n, m], "expected": expected.at[n, m]}],
                        entries=[entry(rev_account(p) + f" – {L.at[p, 'customer_id']}", debit=amt, narration=f"Reclass to {n}"),
                                 entry(rev_account(n) + f" – {L.at[n, 'customer_id']}", credit=amt, narration=f"Reclass from {p}")]))
                    work.at[p, m] = 0.0
                    work.at[n, m] = 0.0
                    break

    # 2. per-line classification of remaining differences
    for lid in work.index:
        row = work.loc[lid]
        flagged = [m for m in cols if abs(row[m]) >= thr]
        if not flagged:
            continue
        ln = L.loc[lid]
        fy = float(row.sum())
        mx = float(row.abs().max())
        gl_row, ex_row, iv_row = booked.loc[lid], expected.loc[lid], inv_piv.loc[lid]
        months = f"{mon(flagged[0])}" + (f" to {mon(flagged[-1])}" if len(flagged) > 1 else "")
        rule, detail, fix = None, "", ""

        if ln.allocation_basis == "Relative SSP" and ln.pattern != USG:
            rule = "REV_ALLOCATION"
            detail = (f"Booked {gl_row.sum():,.0f} vs allocated-basis {ex_row.sum():,.0f} in the FY. Allocated price "
                      f"{ln.alloc_eff:,.2f} (SSP {ln.ssp:,.0f} of contract SSP {ln.contract_ssp:,.0f}).")
            fix = ("Allocate the contract price on relative SSP; recognise "
                   + ("on delivery." if ln.pattern == "Point in time" else "over the service period."))
        elif ln.termination_date and any(m >= eom(ln.termination_date) for m in flagged):
            rule = "REV_AFTER_TERMINATION"
            after = gl_row[[m for m in cols if m > eom(ln.termination_date)]].sum()
            detail = (f"Terminated {ln.termination_date:%d-%b-%y}. GL booked {after:,.0f} after the termination month"
                      + ("; remaining one-time fee not released at termination." if ln.pattern == OTR else "."))
            fix = ("Release the unrecognised non-refundable fee on the termination date." if ln.pattern == OTR
                   else "Stop revenue at the termination date and true-up to the fees due to that date.")
        elif ln.pattern == OTR and any(_close(gl_row[m], ln.invoiced_eff, thr) and ln.invoiced_eff >= thr for m in flagged):
            m0 = next(m for m in flagged if _close(gl_row[m], ln.invoiced_eff, thr))
            rule = "REV_UPFRONT_ONE_TIME"
            detail = f"Full fee {ln.invoiced_eff:,.0f} recognised in {mon(m0)}."
            fix = "Implementation is not distinct – recognise over the subscription service period."
        elif ln.pattern == REC and any(row[m] >= thr and iv_row[m] >= thr and _close(gl_row[m], iv_row[m], thr) for m in flagged):
            m0 = next(m for m in flagged if row[m] >= thr and _close(gl_row[m], iv_row[m], thr))
            rule = "REV_INVOICE_BASIS"
            detail = f"Invoice of {iv_row[m0]:,.0f} recognised in full in {mon(m0)}."
            fix = f"Recognise daily over {ln.start:%d-%b-%y} to {ln.end:%d-%b-%y}."
        elif ln.pattern == USG and any(
                abs(gl_row[m]) < thr and ex_row[m] >= thr and i + 1 < len(cols)
                and _close(gl_row[cols[i + 1]], ex_row[m] + ex_row[cols[i + 1]], thr) for i, m in enumerate(cols)):
            m0 = next(m for i, m in enumerate(cols) if abs(gl_row[m]) < thr and ex_row[m] >= thr and i + 1 < len(cols)
                      and _close(gl_row[cols[i + 1]], ex_row[m] + ex_row[cols[i + 1]], thr))
            rule = "REV_CUTOFF_USAGE"
            detail = f"{mon(m0)} usage of {ex_row[m0]:,.0f} booked in the following month."
            fix = "Recognise usage in the month it occurs; accrue as unbilled revenue."
        elif abs(fy) < thr and any(abs(gl_row[m]) < thr and ex_row[m] >= thr for m in flagged):
            m0 = next(m for m in flagged if abs(gl_row[m]) < thr and ex_row[m] >= thr)
            rule = "REV_MISSED_PERIOD"
            detail = f"No revenue booked for {mon(m0)} ({ex_row[m0]:,.0f}); caught up later. FY net {fy:,.0f}."
            fix = "Timing only – book revenue in the month of service."
        elif ln.pattern == REC and any(_close(gl_row[m], ln.monthly_fee, thr) and not _close(ex_row[m], ln.monthly_fee, thr)
                                       and (m == eom(ln.start) or m == eom(ln.end)) for m in flagged):
            m0 = next(m for m in flagged if _close(gl_row[m], ln.monthly_fee, thr))
            rule = "REV_PRORATION"
            detail = f"{mon(m0)} booked as a full month ({gl_row[m0]:,.0f}) vs {ex_row[m0]:,.0f} for the days in service."
            fix = "Prorate partial months by days in service."
        else:
            rule = "REV_OTHER"
            detail = f"GL vs expected differs in {len(flagged)} month(s); FY net {fy:,.0f}."
            fix = "Investigate the postings for this line."

        ents = []
        if abs(fy) >= thr:
            bs = acc["deferred_revenue"]
            if fy > 0:
                ents = [entry(rev_account(lid), debit=fy, narration="Reverse over-recognised revenue"),
                        entry(bs, credit=fy, narration="Restore contract liability / reduce unbilled revenue")]
            else:
                bs = acc["unbilled_revenue"] if schedules.deferred.loc[lid].iloc[-1] < 0 else acc["deferred_revenue"]
                ents = [entry(bs, debit=-fy, narration="Recognise under-recognised revenue"),
                        entry(rev_account(lid), credit=-fy, narration="Revenue per contract schedule")]
        findings.append(Finding(rule, ln.customer_id, ln.contract_id, lid, months, detail, fix,
                                fy_impact=fy, max_monthly_impact=mx, status="Open",
                                evidence=[{"month": str(m), "gl": round(gl_row[m], 2), "expected": round(ex_row[m], 2),
                                           "difference": round(row[m], 2)} for m in flagged],
                                entries=ents))

    # 3. GL rows that do not map to any contract line
    un = g[~g.line_id.isin(known)]
    for lid, grp in un.groupby("line_id", dropna=False):
        amt = float(grp.amount.sum())
        findings.append(Finding("REV_UNMAPPED", grp.customer_id.iloc[0], grp.contract_id.iloc[0], str(lid),
                                ", ".join(sorted({mon(m) for m in grp.month_end})),
                                f"{len(grp)} GL posting(s) totalling {amt:,.0f} for an unknown line.",
                                "Map the posting to a contract line or reverse it.", fy_impact=amt,
                                max_monthly_impact=abs(amt)))

    unmapped_by_month = un.groupby("month_end").amount.sum().reindex(cols).fillna(0.0) if not un.empty \
        else pd.Series(0.0, index=cols)
    status = pd.Series("OK", index=diff.index)
    status[(diff.abs() >= thr).any(axis=1)] = "Investigate"
    return findings, {"expected": expected, "gl": booked, "difference": diff, "status": status,
                      "unmapped_total": float(un.amount.sum()) if not un.empty else 0.0,
                      "unmapped_by_month": unmapped_by_month}
