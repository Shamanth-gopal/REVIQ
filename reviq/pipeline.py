"""One call that runs the whole reconciliation."""
from __future__ import annotations

from dataclasses import dataclass
from typing import IO

import pandas as pd

from reviq.config import load_config
from reviq.engine.lines import build_lines, usage_amounts
from reviq.engine.schedules import Schedules, build_schedules, rpo
from reviq.io.loader import Dataset, load_workbook
from reviq.metrics.saas import compute_metrics
from reviq.recon.billing_recon import reconcile_billing
from reviq.recon.deferred_recon import deferred_walk, opening_check
from reviq.recon.exceptions import Finding, entries_frame, finalise, to_frame
from reviq.recon.revenue_recon import reconcile_revenue


@dataclass
class Results:
    config: dict
    data: Dataset
    lines: pd.DataFrame
    usage: pd.DataFrame
    schedules: Schedules
    billing: dict
    gst: pd.DataFrame
    revenue: dict
    opening: pd.DataFrame
    walk: pd.DataFrame
    rpo: pd.DataFrame
    metrics: dict
    findings: list[Finding]

    @property
    def exceptions(self) -> pd.DataFrame:
        return to_frame(self.findings)

    @property
    def entries(self) -> pd.DataFrame:
        return entries_frame(self.findings)

    @property
    def data_quality(self) -> pd.DataFrame:
        return pd.DataFrame([i.as_dict() for i in self.data.issues],
                            columns=["Severity", "Sheet", "Row", "Message"])

    def summary(self) -> dict:
        ex = self.exceptions
        k = self.metrics["kpis"]
        s = self.data.settings
        return {
            "company": s.get("company_name"), "fy_start": s["fy_start"], "fy_end": s["fy_end"],
            "revenue_expected": float(self.schedules.revenue.values.sum()),
            "revenue_gl": float(self.revenue["gl"].values.sum()) + self.revenue["unmapped_total"],
            "billing_expected": float(self.billing["expected"].values.sum()),
            "billing_invoiced": float(self.billing["invoiced"].values.sum()),
            "deferred_expected_close": float(self.walk.iloc[0, -1]),
            "deferred_gl_close": float(self.walk.iloc[1, -1]),
            "unexplained_close": float(self.walk.loc["Unexplained difference"].iloc[-1]),
            "exceptions": int((ex.Severity != "Info").sum()) if not ex.empty else 0,
            "high": int((ex.Severity == "High").sum()) if not ex.empty else 0,
            "opening_arr": k["Opening ARR"], "closing_arr": k["Closing ARR"], "nrr": k["Net revenue retention (NRR)"],
            "grr": k["Gross revenue retention (GRR)"], "rpo": k["RPO at FY end"],
        }


def run(source: str | IO[bytes], config: dict | None = None, config_path: str | None = None) -> Results:
    cfg = config or load_config(config_path)
    ds = load_workbook(source)
    if ds.errors:
        raise ValueError("Data quality errors – fix before reconciling:\n" +
                         "\n".join(f"{i.sheet} row {i.row}: {i.message}" for i in ds.errors[:25]))
    s = ds.settings
    lines = build_lines(ds.lines, ds.contracts)
    usage = usage_amounts(ds.usage)
    day = int(cfg["billing"]["usage_invoice_day"])
    sched = build_schedules(lines, usage, s["opening_date"], s["fy_end"], day)

    f_open, open_tbl = opening_check(lines, sched, ds.opening, s, cfg)
    f_bill, gst, bill_tbl = reconcile_billing(lines, sched, ds.invoices, ds.customers, s, cfg)
    f_rev, rev_tbl = reconcile_revenue(lines, sched, ds.gl, ds.invoices, cfg)
    f_def, walk = deferred_walk(sched, bill_tbl, rev_tbl, open_tbl, ds.tb, lines, cfg)
    rpo_df = rpo(lines, usage, s["fy_end"])
    metrics = compute_metrics(lines, sched, bill_tbl, ds.opex, rpo_df)
    findings = finalise(f_open + f_bill + f_rev + f_def, cfg["thresholds"]["difference"],
                        cfg["thresholds"]["high_severity"])
    return Results(cfg, ds, lines, usage, sched, bill_tbl, gst, rev_tbl, open_tbl, walk, rpo_df, metrics, findings)
