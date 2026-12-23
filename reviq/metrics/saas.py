"""SaaS metrics: MRR/ARR bridge, customers, bookings, retention, unit economics, RPO."""
from __future__ import annotations

import pandas as pd

from reviq.engine.dates import eom
from reviq.io.schemas import REC, USG


def mrr_tables(lines: pd.DataFrame, ends: list) -> tuple[pd.DataFrame, pd.DataFrame]:
    """MRR = contractual monthly fee of recurring lines active on the month-end date."""
    rec = lines[lines.pattern == REC]
    by_line = pd.DataFrame({d: [(r.monthly_fee if r.start <= d <= r.eff_end else 0.0) for r in rec.itertuples()]
                            for d in ends}, index=rec.line_id)
    by_cust = by_line.groupby(rec.set_index("line_id").customer_id).sum()
    return by_line, by_cust


def mrr_bridge(by_cust: pd.DataFrame) -> pd.DataFrame:
    cols = list(by_cust.columns)
    rows = []
    for p, q in zip(cols[:-1], cols[1:]):
        P, Q = by_cust[p], by_cust[q]
        new = Q[(P == 0) & (Q > 0)].sum()
        exp = (Q - P)[(P > 0) & (Q > P)].sum()
        con = -(P - Q)[(P > 0) & (Q > 0) & (Q < P)].sum()
        chu = -P[(P > 0) & (Q == 0)].sum()
        rows.append({"month_end": q, "Opening MRR": P.sum(), "New MRR": new, "Expansion MRR": exp,
                     "Contraction MRR": con, "Churned MRR": chu, "Closing MRR": Q.sum(), "ARR": Q.sum() * 12,
                     "Active customers": int((Q > 0).sum()), "New customers": int(((P == 0) & (Q > 0)).sum()),
                     "Churned customers": int(((P > 0) & (Q == 0)).sum()),
                     "Gross MRR churn %": (-(con + chu) / P.sum()) if P.sum() else 0.0})
    return pd.DataFrame(rows).set_index("month_end")


def bookings(lines: pd.DataFrame, ends: list) -> pd.DataFrame:
    nu = lines[lines.pattern != USG].copy()
    nu["m"] = nu.signed_date.map(eom)
    out = []
    for d in ends[1:]:
        s = nu[nu.m == d]
        out.append({"month_end": d,
                    "New & expansion bookings (TCV)": s[s.contract_type != "Renewal"].invoiced_orig.sum(),
                    "Renewal bookings (TCV)": s[s.contract_type == "Renewal"].invoiced_orig.sum()})
    df = pd.DataFrame(out).set_index("month_end")
    df["Total bookings (TCV)"] = df.sum(axis=1)
    return df


def compute_metrics(lines, schedules, billing_tables, opex: pd.DataFrame, rpo_df: pd.DataFrame) -> dict:
    ends = schedules.month_ends
    by_line, by_cust = mrr_tables(lines, ends)
    bridge = mrr_bridge(by_cust)
    book = bookings(lines, ends)
    monthly = bridge.join(book)
    monthly["Revenue (expected)"] = schedules.revenue.sum().values
    monthly["Billings – expected"] = billing_tables["expected"].sum().values
    monthly["Billings – invoiced"] = billing_tables["invoiced"].sum().values
    monthly["Deferred revenue – expected (net)"] = schedules.deferred.sum().values[1:]
    ox = opex.copy()
    if not ox.empty:
        ox["m"] = ox.month.map(eom)
        ox = ox.set_index("m")
        monthly["Cost of revenue"] = [float(ox.cost_of_revenue.get(d, 0.0)) for d in monthly.index]
        monthly["Sales & marketing spend"] = [float(ox.sm_spend.get(d, 0.0)) for d in monthly.index]
    else:
        monthly["Cost of revenue"] = 0.0
        monthly["Sales & marketing spend"] = 0.0
    monthly["Gross margin %"] = [1 - c / r if r else 0.0 for c, r in zip(monthly["Cost of revenue"], monthly["Revenue (expected)"])]

    o, c = by_cust.iloc[:, 0], by_cust.iloc[:, -1]
    cohort = o > 0
    open_mrr, close_mrr = o.sum(), c.sum()
    new_c = monthly["New customers"].sum()
    rev = monthly["Revenue (expected)"].sum()
    gm = 1 - monthly["Cost of revenue"].sum() / rev if rev else 0.0
    sm = monthly["Sales & marketing spend"].sum()
    cac = sm / new_c if new_c else 0.0
    avg_new = monthly["New MRR"].sum() / new_c if new_c else 0.0
    arpa = monthly["Closing MRR"].sum() / monthly["Active customers"].sum() if monthly["Active customers"].sum() else 0.0
    churn = -(monthly["Contraction MRR"].sum() + monthly["Churned MRR"].sum()) / monthly["Opening MRR"].sum() \
        if monthly["Opening MRR"].sum() else 0.0
    ltv = arpa * gm / churn if churn else 0.0
    kpis = {
        "Opening ARR": open_mrr * 12, "Closing ARR": close_mrr * 12,
        "ARR growth": close_mrr / open_mrr - 1 if open_mrr else 0.0,
        "Gross revenue retention (GRR)": (o[cohort].combine(c[cohort], min).sum() / open_mrr) if open_mrr else 0.0,
        "Net revenue retention (NRR)": (c[cohort].sum() / open_mrr) if open_mrr else 0.0,
        "Logo churn – opening cohort": (1 - ((c > 0) & cohort).sum() / cohort.sum()) if cohort.sum() else 0.0,
        "New customers (FY)": int(new_c), "CAC": cac, "Average starting MRR per new customer": avg_new,
        "ARPA": arpa, "Average monthly gross MRR churn": churn, "Gross margin % (FY)": gm, "LTV": ltv,
        "LTV : CAC": ltv / cac if cac else 0.0,
        "CAC payback (months)": cac / (avg_new * gm) if avg_new * gm else 0.0,
        "RPO at FY end": float(rpo_df.rpo_total.sum()), "RPO within 12 months": float(rpo_df.rpo_within_12m.sum()),
        "RPO beyond 12 months": float(rpo_df.rpo_beyond_12m.sum()),
        "Revenue (FY, expected)": rev, "Billings (FY, expected)": monthly["Billings – expected"].sum(),
        "Billings (FY, invoiced)": monthly["Billings – invoiced"].sum(),
    }
    return {"monthly": monthly, "mrr_by_line": by_line, "mrr_by_customer": by_cust, "kpis": kpis}
