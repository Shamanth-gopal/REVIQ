"""Opening balance check and deferred revenue reconciliation walk."""
from __future__ import annotations

import pandas as pd

from reviq.engine.dates import eom
from reviq.io.schemas import USG
from reviq.recon.exceptions import Finding, entry, mon


def opening_check(lines: pd.DataFrame, schedules, opening: pd.DataFrame, settings: dict, cfg: dict):
    thr = cfg["thresholds"]["difference"]
    acc = cfg["gl_accounts"]
    exp = schedules.deferred.iloc[:, 0]
    gl_open = opening.groupby("line_id").balance.sum().reindex(exp.index).fillna(0.0) if not opening.empty \
        else pd.Series(0.0, index=exp.index)
    table = pd.DataFrame({"expected": exp, "gl": gl_open, "difference": gl_open - exp})
    L = lines.set_index("line_id")
    findings = []
    for lid, r in table[table.difference.abs() >= thr].iterrows():
        d = float(r.difference)
        findings.append(Finding(
            "OPEN_BALANCE", L.at[lid, "customer_id"], L.at[lid, "contract_id"], lid, f"{settings['opening_date']:%d-%b-%y}",
            f"GL opening {r.gl:,.0f} vs recomputed {r.expected:,.0f}.",
            "Correct the opening balance as a prior-period error (Ind AS 8) after review.",
            fy_impact=d, max_monthly_impact=abs(d),
            entries=[entry(acc["deferred_revenue"], debit=d, narration="Correct opening contract liability"),
                     entry("Retained earnings (prior-period adjustment)", credit=d, narration="Prior-period error")]
            if d > 0 else
            [entry("Retained earnings (prior-period adjustment)", debit=-d, narration="Prior-period error"),
             entry(acc["deferred_revenue"], credit=-d, narration="Correct opening contract liability")]))
    return findings, table


def deferred_walk(schedules, billing_tables: dict, revenue_tables: dict, opening_table: pd.DataFrame,
                  tb: pd.DataFrame, lines: pd.DataFrame, cfg: dict):
    thr = cfg["thresholds"]["difference"]
    ends = schedules.month_ends
    expected = schedules.deferred.sum()
    gl = pd.Series(index=ends, dtype=float)
    gl.iloc[0] = opening_table.gl.sum()
    if not tb.empty:
        tbm = tb.assign(m=tb.month_end.map(eom)).set_index("m").deferred_closing
        for d in ends[1:]:
            gl[d] = tbm.get(d, float("nan"))
    open_diff = float(opening_table.difference.sum())
    bill_diff = billing_tables["difference"].sum().cumsum()
    rev_diff = revenue_tables["difference"].sum().cumsum()
    walk = pd.DataFrame(index=ends)
    walk["Expected closing (net)"] = expected
    walk["GL closing per TB"] = gl
    walk["Difference (GL − expected)"] = gl - expected
    walk["Opening balance difference"] = open_diff
    walk["Cumulative billing difference"] = [0.0] + list(bill_diff.values)
    walk["Less: cumulative revenue difference"] = [0.0] + list(-rev_diff.values)
    unm = revenue_tables.get("unmapped_by_month")
    walk["Less: GL revenue not mapped to contract lines"] = [0.0] + (list(-unm.cumsum().values) if unm is not None
                                                                      else [0.0] * (len(ends) - 1))
    walk["Explained difference"] = walk[["Opening balance difference", "Cumulative billing difference",
                                         "Less: cumulative revenue difference",
                                         "Less: GL revenue not mapped to contract lines"]].sum(axis=1)
    walk["Unexplained difference"] = walk["Difference (GL − expected)"] - walk["Explained difference"]
    walk = walk.T

    findings = []
    unexplained = walk.loc["Unexplained difference"]
    bad = unexplained[unexplained.abs() >= thr]
    final = float(walk.loc["Difference (GL − expected)"].iloc[-1])
    if not bad.empty:
        findings.append(Finding("DEF_UNEXPLAINED", None, None, None, ", ".join(mon(m) for m in bad.index),
                                f"Unexplained difference in {len(bad)} month(s); largest {bad.abs().max():,.0f}.",
                                "Check for manual journals to deferred revenue that are not in the invoice register or revenue GL.",
                                fy_impact=float(unexplained.iloc[-1]), max_monthly_impact=float(bad.abs().max())))
    if abs(final) >= thr:
        findings.append(Finding("DEF_DIFFERENCE", None, None, None, f"{mon(ends[-1])}",
                                f"GL deferred revenue (net) {gl.iloc[-1]:,.0f} vs schedule {expected.iloc[-1]:,.0f}: "
                                f"difference {final:,.0f}, explained by opening {open_diff:,.0f}, billing "
                                f"{walk.loc['Cumulative billing difference'].iloc[-1]:,.0f} and revenue "
                                f"{walk.loc['Less: cumulative revenue difference'].iloc[-1]:,.0f} differences"
                                + (f" and unmapped GL revenue {walk.loc['Less: GL revenue not mapped to contract lines'].iloc[-1]:,.0f}."
                                   if abs(walk.loc['Less: GL revenue not mapped to contract lines'].iloc[-1]) >= thr else "."),
                                "Clears once the opening, billing and revenue exceptions are corrected.",
                                fy_impact=final, max_monthly_impact=float(walk.loc['Difference (GL − expected)'].abs().max())))
    # information: usage recognised but not yet billed at FY end
    L = lines.set_index("line_id")
    for lid in L[L.pattern == USG].index:
        bal = float(schedules.deferred.loc[lid].iloc[-1])
        if bal <= -thr:
            findings.append(Finding("USAGE_UNBILLED", L.at[lid, "customer_id"], L.at[lid, "contract_id"], lid, mon(ends[-1]),
                                    f"{-bal:,.0f} of usage recognised, invoiced after period end.",
                                    "Not an error – presented as unbilled revenue (contract asset).", fy_impact=0.0))
    return findings, walk
