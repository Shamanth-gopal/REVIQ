"""REVIQ – Streamlit front end."""
from __future__ import annotations

import io
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from reviq.ai import commentary as ai  # noqa: E402
from reviq.config import load_config  # noqa: E402
from reviq.io.loader import LoadError  # noqa: E402
from reviq.io.template import build_template  # noqa: E402
from reviq.pipeline import run  # noqa: E402
from reviq.report.excel_pack import build_pack  # noqa: E402
from reviq.report.formatting import inr, lakh  # noqa: E402

SAMPLE = ROOT / "sample_data" / "REVIQ_Sample_Input_FY27.xlsx"
NAVY, BLUE, LIGHT, RED, GREEN = "#1F3864", "#2E75B6", "#9DC3E6", "#C0504D", "#548235"

st.set_page_config(page_title="REVIQ – SaaS revenue reconciliation", page_icon="📊", layout="wide")
st.markdown("<style>[data-testid='stMetricValue']{font-size:1.6rem;}"
            "[data-testid='stMetricLabel'] p{white-space:normal;}"
            "[data-testid='stMetricDelta']{font-size:0.8rem;}</style>", unsafe_allow_html=True)


def fmt_table(df: pd.DataFrame, pct_cols: tuple = ()):
    num = df.select_dtypes("number").columns
    f = {c: (lambda v: f"{v * 100:.1f}%") if c in pct_cols else (lambda v: inr(v)) for c in num}
    return df.style.format(f, na_rep="")


def month_cols(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out.columns = [c.strftime("%b-%y") if hasattr(c, "strftime") else c for c in out.columns]
    return out


# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.title("REVIQ")
    st.caption("SaaS revenue reconciliation · Ind AS 115 / IFRS 15")
    upload = st.file_uploader("Upload input workbook (.xlsx)", type=["xlsx"])
    use_sample = st.button("Use sample data", width="stretch")
    st.divider()
    threshold = st.number_input("Difference threshold (INR)", min_value=0.0, value=10.0, step=5.0,
                                help="Differences below this are treated as rounding.")
    high = st.number_input("High-severity threshold (INR)", min_value=0.0, value=100000.0, step=10000.0)
    st.divider()
    st.download_button("Download blank input template", build_template(), file_name="REVIQ_Input_Template.xlsx",
                       width="stretch", help="Sheets, headers, dropdowns and a guide for loading your own data.")
    with open(SAMPLE, "rb") as fh:
        st.download_button("Download sample input (filled example)", fh.read(), file_name=SAMPLE.name, width="stretch")

if use_sample:
    st.session_state["source"] = ("sample", SAMPLE.read_bytes())
elif upload is not None:
    st.session_state["source"] = (upload.name, upload.getvalue())

if "source" not in st.session_state:
    st.title("REVIQ – SaaS revenue reconciliation")
    st.markdown(
        "Upload a workbook with contracts, invoices, usage and GL revenue, or click **Use sample data**. REVIQ will:\n"
        "- build the expected revenue schedule from contracts (daily, over the service period),\n"
        "- reconcile billing (with GST), GL revenue and deferred revenue line by line,\n"
        "- classify every difference into an exception with a suggested correction, and\n"
        "- calculate MRR/ARR, retention, CAC, LTV, payback and RPO.")
    st.markdown("**Using your own data?** Download the blank input template from the sidebar. Its Guide sheet explains "
                "every column with an example. The sample input shows a fully filled-in workbook.")
    st.download_button("Download blank input template", build_template(), file_name="REVIQ_Input_Template.xlsx",
                       key="tpl_landing")
    st.stop()

cfg = load_config(overrides={"thresholds": {"difference": threshold, "high_severity": high}})
name, payload = st.session_state["source"]
key = (name, len(payload), threshold, high)
if st.session_state.get("key") != key:
    try:
        with st.spinner("Reconciling…"):
            st.session_state["res"] = run(io.BytesIO(payload), config=cfg)
            st.session_state["key"] = key
            st.session_state.pop("commentary", None)
    except (LoadError, ValueError) as e:
        st.error(str(e))
        st.stop()
res = st.session_state["res"]
s = res.summary()
k = res.metrics["kpis"]
ex = res.exceptions

st.title(f"REVIQ · {s['company']}")
st.caption(f"FY {s['fy_start']:%d-%b-%Y} to {s['fy_end']:%d-%b-%Y} · source: {name}")

tabs = st.tabs(["Overview", "Exceptions", "Revenue", "Billing & GST", "Deferred revenue", "SaaS metrics",
                "Contract explorer", "Ask REVIQ", "Download"])

# ------------------------------------------------------------------ overview
with tabs[0]:
    c = st.columns(3)
    c[0].metric("Revenue (expected)", lakh(s["revenue_expected"]), f"GL {lakh(s['revenue_gl'])}", delta_color="off",
                help=f"Expected ₹{inr(s['revenue_expected'])}; GL ₹{inr(s['revenue_gl'])}; "
                     f"difference ₹{inr(s['revenue_gl'] - s['revenue_expected'])}")
    c[1].metric("Closing ARR", lakh(s["closing_arr"]), f"{k['ARR growth'] * 100:.0f}% vs opening",
                help=f"₹{inr(s['closing_arr'])}")
    c[2].metric("NRR / GRR", f"{s['nrr'] * 100:.1f}% / {s['grr'] * 100:.1f}%")
    c = st.columns(3)
    c[0].metric("Exceptions", s["exceptions"], f"{s['high']} high", delta_color="inverse")
    c[1].metric("Unexplained deferred diff.", inr(s["unexplained_close"]),
                "fully explained" if abs(s["unexplained_close"]) < threshold else "investigate", delta_color="off")
    c[2].metric("RPO at FY end", lakh(s["rpo"]), help=f"₹{inr(s['rpo'])}")

    m = res.metrics["monthly"]
    x = [d.strftime("%b-%y") for d in m.index]
    left, right = st.columns(2)
    with left:
        fig = go.Figure()
        for col, colr in (("New MRR", BLUE), ("Expansion MRR", LIGHT), ("Contraction MRR", "#F4B183"), ("Churned MRR", RED)):
            fig.add_bar(x=x, y=m[col], name=col.replace(" MRR", ""), marker_color=colr)
        fig.add_scatter(x=x, y=m["Closing MRR"], name="Closing MRR", yaxis="y2", line=dict(color=NAVY, width=3))
        fig.update_layout(barmode="relative", title="MRR movements and closing MRR (INR)", height=380,
                          yaxis2=dict(overlaying="y", side="right", showgrid=False), legend=dict(orientation="h", y=-0.2),
                          margin=dict(t=50, b=10))
        st.plotly_chart(fig, width="stretch")
    with right:
        fig = go.Figure()
        fig.add_bar(x=x, y=m["Revenue (expected)"], name="Revenue (expected)", marker_color=NAVY)
        fig.add_bar(x=x, y=res.revenue["gl"].sum().values, name="Revenue (GL)", marker_color=LIGHT)
        fig.add_bar(x=x, y=m["Billings – invoiced"], name="Invoiced", marker_color=BLUE)
        fig.update_layout(barmode="group", title="Revenue vs billings (INR)", height=380,
                          legend=dict(orientation="h", y=-0.2), margin=dict(t=50, b=10))
        st.plotly_chart(fig, width="stretch")

    st.subheader("AI commentary")
    if ai.available():
        if st.button("Generate CFO commentary"):
            with st.spinner("Writing commentary…"):
                try:
                    st.session_state["commentary"] = ai.month_end_commentary(res)
                except Exception as e:  # network / API errors
                    st.warning(f"AI commentary unavailable: {e}")
        if st.session_state.get("commentary"):
            st.markdown(st.session_state["commentary"])
            st.caption("AI-generated from the computed figures above. Verify before sharing.")
    else:
        st.caption("Set ANTHROPIC_API_KEY to generate a narrative. All figures above are deterministic.")

# ------------------------------------------------------------------ exceptions
with tabs[1]:
    f1, f2, f3 = st.columns(3)
    sev = f1.multiselect("Severity", ["High", "Medium", "Low", "Info"], default=["High", "Medium", "Low"])
    area = f2.multiselect("Area", sorted(ex.Area.unique()), default=sorted(ex.Area.unique()))
    txt = f3.text_input("Search contract / line / text")
    view = ex[ex.Severity.isin(sev) & ex.Area.isin(area)]
    if txt:
        view = view[view.apply(lambda r: txt.lower() in " ".join(map(str, r.values)).lower(), axis=1)]
    st.dataframe(fmt_table(view.drop(columns=["Title"])), width="stretch", hide_index=True, height=420)
    pick = st.selectbox("Drill down", view.ID.tolist())
    if pick:
        f = next(x for x in res.findings if x.id == pick)
        st.markdown(f"**{f.id} · {f.title}** ({f.severity})  \n{f.detail}  \n**Correction:** {f.correction}")
        if f.evidence:
            st.markdown("Evidence")
            st.dataframe(pd.json_normalize(f.evidence), width="stretch", hide_index=True)
        if f.entries:
            st.markdown("Proposed entry")
            st.dataframe(fmt_table(pd.DataFrame(f.entries)), width="stretch", hide_index=True)
        if ai.available() and st.button("Explain with AI", key=f"exp_{pick}"):
            with st.spinner("Explaining…"):
                st.markdown(ai.explain_exception(res, pick) or "")
                st.caption("AI-generated explanation.")

# ------------------------------------------------------------------ revenue
with tabs[2]:
    st.subheader("Revenue reconciliation – GL minus expected")
    d = month_cols(res.revenue["difference"])
    d["FY"] = d.sum(axis=1)
    d["Status"] = res.revenue["status"]
    only = st.checkbox("Show only lines to investigate", value=True)
    st.dataframe(fmt_table(d[d.Status == "Investigate"] if only else d), width="stretch")
    st.subheader("Expected revenue schedule")
    r = month_cols(res.schedules.revenue)
    r["FY"] = r.sum(axis=1)
    st.dataframe(fmt_table(r), width="stretch")

# ------------------------------------------------------------------ billing & gst
with tabs[3]:
    st.subheader("Billing reconciliation – invoiced minus expected (net of GST)")
    b = month_cols(res.billing["difference"])
    b["FY"] = b.sum(axis=1)
    st.dataframe(fmt_table(b[(b.abs() >= threshold).any(axis=1)]), width="stretch")
    st.subheader("GST check")
    g = res.gst[["invoice_no", "invoice_date", "customer_id", "line_id", "taxable_value", "tax_type", "cgst", "sgst", "igst",
                 "expected_tax_type", "expected_gst", "gst_difference", "gst_status"]]
    bad_only = st.checkbox("Show only GST issues", value=True)
    st.dataframe(fmt_table(g[g.gst_status != "OK"] if bad_only else g), width="stretch", hide_index=True)

# ------------------------------------------------------------------ deferred
with tabs[4]:
    w = res.walk
    xs = [d.strftime("%b-%y") for d in w.columns]
    fig = go.Figure()
    fig.add_scatter(x=xs, y=w.loc["Expected closing (net)"], name="Schedule", line=dict(color=NAVY, width=3))
    fig.add_scatter(x=xs, y=w.loc["GL closing per TB"], name="GL", line=dict(color=RED, width=3, dash="dash"))
    fig.update_layout(title="Deferred revenue (net of unbilled) – schedule vs GL", height=360, margin=dict(t=50))
    st.plotly_chart(fig, width="stretch")
    st.subheader("Explanation walk")
    st.dataframe(fmt_table(month_cols(w)), width="stretch")
    st.subheader("By line (positive = deferred revenue, negative = unbilled revenue)")
    st.dataframe(fmt_table(month_cols(res.schedules.deferred)), width="stretch")

# ------------------------------------------------------------------ saas metrics
with tabs[5]:
    pct = ("ARR growth", "Gross revenue retention (GRR)", "Net revenue retention (NRR)", "Logo churn – opening cohort",
           "Average monthly gross MRR churn", "Gross margin % (FY)")
    cols = st.columns(3)
    for i, (lab, v) in enumerate(k.items()):
        if lab in pct:
            val = f"{v * 100:.1f}%"
        elif lab in ("LTV : CAC",):
            val = f"{v:.1f}x"
        elif lab in ("CAC payback (months)",):
            val = f"{v:.1f} months"
        elif lab == "New customers (FY)":
            val = str(v)
        else:
            val = lakh(v)
        cols[i % 3].metric(lab, val)
    mm = res.metrics["monthly"].copy()
    mm.index = [d.strftime("%b-%y") for d in mm.index]
    st.dataframe(fmt_table(mm.T, ()), width="stretch")
    st.subheader("MRR by customer")
    st.dataframe(fmt_table(month_cols(res.metrics["mrr_by_customer"])), width="stretch")
    st.subheader("Remaining performance obligations")
    st.dataframe(fmt_table(res.rpo), width="stretch", hide_index=True)

# ------------------------------------------------------------------ contract explorer
with tabs[6]:
    L = res.lines.set_index("line_id")
    lid = st.selectbox("Contract line", L.index.tolist())
    ln = L.loc[lid]
    a, b2 = st.columns([1, 2])
    with a:
        st.markdown(f"**{lid}** · {ln.contract_id} · {ln.customer_id}  \n{ln['product']}  \nPattern: *{ln.pattern}*")
        facts = {
            "Service period": f"{ln.start:%d-%b-%y} to {ln.end:%d-%b-%y}",
            "Effective end": f"{ln.eff_end:%d-%b-%y}" + (" (terminated)" if ln.termination_date else ""),
            "Monthly fee": inr(ln.monthly_fee), "Invoiced price": inr(ln.invoiced_eff),
            "Allocated price": inr(ln.alloc_eff, 2), "Allocation basis": ln.allocation_basis,
            "Billing": f"every {ln.interval} month(s) in advance" if ln.pattern == "Ratable – recurring" else "—",
        }
        st.table(pd.Series(facts, name="Value"))
    with b2:
        t = pd.DataFrame({
            "Expected revenue": res.schedules.revenue.loc[lid], "GL revenue": res.revenue["gl"].loc[lid],
            "Difference": res.revenue["difference"].loc[lid], "Expected billing": res.billing["expected"].loc[lid],
            "Invoiced": res.billing["invoiced"].loc[lid], "Deferred (closing)": res.schedules.deferred.loc[lid].iloc[1:],
        })
        t.index = [d.strftime("%b-%y") for d in t.index]
        st.dataframe(fmt_table(t), width="stretch")
    with st.expander("How the revenue is calculated"):
        if ln.pattern == "Ratable – recurring" or ln.pattern == "Ratable – one-time fee":
            st.markdown(f"Cumulative revenue at date X = allocated price × days from {ln.start:%d-%b-%y} to X ÷ "
                        f"{(ln.end - ln.start).days + 1} days in the service period. "
                        + ("On termination the cumulative amount is trued up to the effective price." if ln.termination_date else ""))
        elif ln.pattern == "Point in time":
            st.markdown(f"Full allocated price recognised on delivery ({ln.delivery_date:%d-%b-%y})." if ln.delivery_date
                        else "No delivery date – no revenue yet.")
        else:
            st.markdown("Overage = max(0, actual − included) ÷ 1,000 × rate, recognised in the usage month; invoiced the next month.")
        st.caption(f"Recognised to FY end: {inr(res.schedules.cum_revenue.loc[lid].iloc[-1], 2)} of allocated {inr(ln.alloc_eff, 2)}.")
    mine = ex[ex.Line.astype(str).str.contains(lid, regex=False)]
    if not mine.empty:
        st.markdown("Exceptions on this line")
        st.dataframe(fmt_table(mine), width="stretch", hide_index=True)

# ------------------------------------------------------------------ ask
with tabs[7]:
    if not ai.available():
        st.info("Set ANTHROPIC_API_KEY (environment variable or Streamlit secret) to ask questions about the results.")
    else:
        q = st.text_input("Ask a question about this reconciliation",
                          placeholder="Why is deferred revenue in the GL lower than the schedule?")
        if q:
            with st.spinner("Thinking…"):
                st.markdown(ai.ask(res, q) or "")
            st.caption("Answers use only the computed results (summary, KPIs and exceptions).")

# ------------------------------------------------------------------ download
with tabs[8]:
    st.download_button("Download Excel reconciliation pack", build_pack(res),
                       file_name=f"REVIQ_Pack_{s['fy_end']:%Y%m%d}.xlsx", width="stretch",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.download_button("Download exceptions (CSV)", ex.to_csv(index=False).encode(), file_name="REVIQ_Exceptions.csv",
                       width="stretch")
    dq = res.data_quality
    st.subheader("Data quality")
    st.write("No issues found." if dq.empty else dq)
