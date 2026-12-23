"""Contract-based revenue, billing and deferred revenue schedules.

Everything is driven by two functions evaluated at any date X:
``cumulative_revenue(line, X)`` and ``cumulative_billing(line, X)``. Monthly amounts are
differences between month-ends, so schedules, opening balances and life-of-contract totals
always tie.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import pandas as pd

from reviq.engine.dates import days_incl, edate, eom, month_ends, months_between
from reviq.io.schemas import PIT, REC, USG


def cumulative_revenue(line, X: dt.date, usage: pd.DataFrame | None = None) -> float:
    """Revenue recognised from contract start up to and including date X (Ind AS 115 policy)."""
    if line.pattern == USG:
        if usage is None or usage.empty:
            return 0.0
        u = usage[(usage.line_id == line.line_id) & (usage.usage_month <= X)]
        return float(u.overage_amount.sum())
    if line.pattern == PIT:
        return float(line.alloc_eff) if line.delivery_date and X >= line.delivery_date else 0.0
    if X < line.start:
        return 0.0
    if X >= line.eff_end:
        # full effective price – includes the true-up / release on termination
        return float(line.alloc_eff)
    return float(line.alloc_orig) * days_incl(line.start, min(X, line.end)) / days_incl(line.start, line.end)


def cumulative_billing(line, X: dt.date, usage: pd.DataFrame | None = None, usage_invoice_day: int = 5) -> float:
    """Amount that should have been invoiced (net of GST) up to and including date X."""
    if line.pattern == USG:
        if usage is None or usage.empty:
            return 0.0
        # usage for month M is invoiced on day N of month M+1
        cutoff = [m for m in usage[usage.line_id == line.line_id].usage_month
                  if edate(m.replace(day=1), 1).replace(day=usage_invoice_day) <= X]
        u = usage[(usage.line_id == line.line_id) & (usage.usage_month.isin(cutoff))]
        return float(u.overage_amount.sum())
    if line.pattern == REC:
        if X < line.start:
            return 0.0
        n = min(int(line.billing_periods), months_between(line.start, min(X, line.eff_end)) // int(line.interval) + 1)
        return n * float(line.period_amount)
    return float(line.invoiced_eff) if X >= line.start else 0.0


def expected_invoices(lines: pd.DataFrame, usage: pd.DataFrame, usage_invoice_day: int = 5) -> pd.DataFrame:
    """Every invoice the contracts call for, over the whole life of each line."""
    out = []
    for _, ln in lines.iterrows():
        if ln.pattern == REC:
            for k in range(int(ln.billing_periods)):
                d = edate(ln.start, k * int(ln.interval))
                to = min(edate(ln.start, (k + 1) * int(ln.interval)) - dt.timedelta(days=1), ln.eff_end)
                out.append(dict(line_id=ln.line_id, contract_id=ln.contract_id, customer_id=ln.customer_id,
                                invoice_date=d, period_from=d, period_to=to, amount=float(ln.period_amount)))
        elif ln.pattern == USG:
            for _, u in usage[usage.line_id == ln.line_id].iterrows():
                if u.overage_amount > 0:
                    m = u.usage_month.replace(day=1)
                    out.append(dict(line_id=ln.line_id, contract_id=ln.contract_id, customer_id=ln.customer_id,
                                    invoice_date=edate(m, 1).replace(day=usage_invoice_day), period_from=m,
                                    period_to=eom(m), amount=float(u.overage_amount)))
        elif ln.invoiced_eff > 0:
            out.append(dict(line_id=ln.line_id, contract_id=ln.contract_id, customer_id=ln.customer_id,
                            invoice_date=ln.start, period_from=ln.start,
                            period_to=ln.delivery_date if ln.pattern == PIT and ln.delivery_date else ln.end,
                            amount=float(ln.invoiced_eff)))
    cols = ["line_id", "contract_id", "customer_id", "invoice_date", "period_from", "period_to", "amount"]
    return pd.DataFrame(out, columns=cols).sort_values(["invoice_date", "line_id"]).reset_index(drop=True)


@dataclass
class Schedules:
    month_ends: list[dt.date]          # opening date + each FY month-end
    cum_revenue: pd.DataFrame          # line × month-end (incl. opening)
    cum_billing: pd.DataFrame
    revenue: pd.DataFrame              # line × FY month-end (monthly)
    billing: pd.DataFrame
    deferred: pd.DataFrame             # line × month-end (incl. opening): + liability / − asset
    expected_invoices: pd.DataFrame


def build_schedules(lines: pd.DataFrame, usage: pd.DataFrame, opening_date: dt.date, fy_end: dt.date,
                    usage_invoice_day: int = 5) -> Schedules:
    n = months_between(opening_date, fy_end) + 1
    ends = [opening_date] + month_ends(eom(opening_date + dt.timedelta(days=1)), n - 1) if opening_date != eom(opening_date) \
        else month_ends(opening_date, n)
    ends = [d for d in ends if d <= fy_end] or [fy_end]
    cr, cb = {}, {}
    for _, ln in lines.iterrows():
        cr[ln.line_id] = [cumulative_revenue(ln, X, usage) for X in ends]
        cb[ln.line_id] = [cumulative_billing(ln, X, usage, usage_invoice_day) for X in ends]
    cum_rev = pd.DataFrame.from_dict(cr, orient="index", columns=ends)
    cum_bill = pd.DataFrame.from_dict(cb, orient="index", columns=ends)
    cum_rev.index.name = cum_bill.index.name = "line_id"
    revenue = cum_rev.diff(axis=1).iloc[:, 1:]
    billing = cum_bill.diff(axis=1).iloc[:, 1:]
    deferred = cum_bill - cum_rev
    return Schedules(ends, cum_rev, cum_bill, revenue, billing, deferred,
                     expected_invoices(lines, usage, usage_invoice_day))


def rpo(lines: pd.DataFrame, usage: pd.DataFrame, fy_end: dt.date) -> pd.DataFrame:
    """Remaining performance obligations at FY end (Ind AS 115.120), excluding usage."""
    rows = []
    nxt = edate(fy_end, 12)
    for _, ln in lines[lines.pattern != USG].iterrows():
        done = cumulative_revenue(ln, fy_end, usage)
        within = cumulative_revenue(ln, nxt, usage) - done
        total = float(ln.alloc_eff) - done
        rows.append(dict(line_id=ln.line_id, contract_id=ln.contract_id, customer_id=ln.customer_id,
                         rpo_total=total, rpo_within_12m=within, rpo_beyond_12m=total - within))
    return pd.DataFrame(rows)
