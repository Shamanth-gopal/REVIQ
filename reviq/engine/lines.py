"""Line-level calculation base: effective dates, prices and allocation of the transaction price."""
from __future__ import annotations

import pandas as pd

from reviq.engine.dates import days_incl, months_between
from reviq.io.schemas import BILLING_INTERVAL, OTR, PIT, REC, USG

LINE_COLUMNS = [
    "line_id", "contract_id", "customer_id", "sku", "product", "pattern", "start", "end", "termination_date",
    "eff_end", "interval", "monthly_fee", "months_orig", "months_eff", "invoiced_orig", "invoiced_eff", "ssp",
    "allocation_basis", "contract_invoiced", "contract_ssp", "alloc_orig", "alloc_eff", "delivery_date",
    "billing_periods", "period_amount", "included_units", "overage_rate", "signed_date", "contract_type",
    "contract_status",
]


def _num(v, default=0.0) -> float:
    return default if v is None or pd.isna(v) else float(v)


def build_lines(lines: pd.DataFrame, contracts: pd.DataFrame) -> pd.DataFrame:
    """Return one row per contract line with every parameter the schedules need.

    Rules (README §Accounting policy):
    * monthly fee = quantity × list price × (1 − discount) for recurring lines;
    * billable months follow Excel ``DATEDIF(start, end + 1, "m")``;
    * 'Line price' contracts keep invoiced prices; 'Relative SSP' contracts allocate the
      contract's total invoiced price (non-usage lines) on relative SSP (Ind AS 115.76).
    """
    con = contracts.set_index("contract_id")
    rows = []
    for _, ln in lines.iterrows():
        c = con.loc[ln.contract_id]
        pattern = ln.pattern
        start, end = ln.service_start, ln.service_end
        term = c.termination_date if c.termination_date else None
        eff_end = min(end, term) if term else end
        interval = BILLING_INTERVAL.get(c.billing_frequency, 1)
        if pattern == REC:
            fee = round(_num(ln.quantity, 1) * _num(ln.list_price) * (1 - _num(ln.discount)), 2)
            m_orig = months_between(start, end + pd.Timedelta(days=1).to_pytimedelta())
            m_eff = months_between(start, eff_end + pd.Timedelta(days=1).to_pytimedelta())
            inv_orig, inv_eff = fee * m_orig, fee * m_eff
        else:
            fee, m_orig, m_eff = 0.0, 0, 0
            inv_orig = 0.0 if pattern == USG else _num(ln.one_time_fee)
            inv_eff = inv_orig
        rows.append(dict(
            line_id=ln.line_id, contract_id=ln.contract_id, customer_id=ln.customer_id or c.customer_id,
            sku=ln.sku, product=ln["product"], pattern=pattern, start=start, end=end, termination_date=term,
            eff_end=eff_end, interval=interval, monthly_fee=fee, months_orig=m_orig, months_eff=m_eff,
            invoiced_orig=inv_orig, invoiced_eff=inv_eff, ssp=_num(ln.ssp) if pattern != USG else 0.0,
            allocation_basis=c.allocation_basis, delivery_date=ln.delivery_date or None,
            billing_periods=(m_eff // interval) if pattern == REC else 0, period_amount=fee * interval,
            included_units=_num(ln.included_units), overage_rate=_num(ln.overage_rate),
            signed_date=c.signed_date, contract_type=c.contract_type, contract_status=c.status,
        ))
    df = pd.DataFrame(rows)
    non_usage = df.pattern != USG
    df["contract_invoiced"] = df.contract_id.map(df[non_usage].groupby("contract_id").invoiced_orig.sum()).fillna(0.0)
    df["contract_ssp"] = df.contract_id.map(df[non_usage].groupby("contract_id").ssp.sum()).fillna(0.0)

    def alloc(r):
        if r.pattern == USG:
            return 0.0, 0.0
        if r.allocation_basis == "Relative SSP":
            a = r.contract_invoiced * r.ssp / r.contract_ssp if r.contract_ssp else 0.0
            return a, a
        return r.invoiced_orig, r.invoiced_eff

    df[["alloc_orig", "alloc_eff"]] = df.apply(lambda r: pd.Series(alloc(r)), axis=1)
    return df[LINE_COLUMNS]


def usage_amounts(usage: pd.DataFrame) -> pd.DataFrame:
    """Overage units and amount per usage row."""
    u = usage.copy()
    if u.empty:
        for col in ("overage_units", "overage_amount"):
            u[col] = pd.Series(dtype=float)
        return u
    u["overage_units"] = (u.actual_units - u.included_units).clip(lower=0)
    u["overage_amount"] = u.overage_units / 1000 * u.overage_rate
    return u


__all__ = ["build_lines", "usage_amounts", "days_incl", "REC", "OTR", "PIT", "USG"]
