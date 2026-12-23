"""Optional AI layer. Explains computed results; never computes or changes figures.

Uses the Anthropic API when ``ANTHROPIC_API_KEY`` is set (environment or Streamlit secrets).
Without a key every function returns ``None`` and the app simply hides the commentary.
"""
from __future__ import annotations

import json
import os

from reviq.report.formatting import inr

SYSTEM = (
    "You are REVIQ's finance commentary assistant for a SaaS company reporting under Ind AS 115. "
    "You only explain figures that are given to you in the JSON context. Rules: "
    "(1) Never calculate, estimate, round differently or invent any number – quote amounts exactly as provided. "
    "(2) Refer to exceptions by their ID (e.g. X004) and to contracts/lines by their IDs. "
    "(3) If the answer is not in the context, say 'That is not in the reconciliation data.' "
    "(4) Write for a CFO or controller: plain English, short paragraphs, no marketing language. "
    "(5) Amounts are INR; use the Indian-format strings supplied."
)


def api_key() -> str | None:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        return key
    try:
        import streamlit as st
        return st.secrets.get("ANTHROPIC_API_KEY")  # type: ignore[attr-defined]
    except Exception:
        return None


def available() -> bool:
    if not api_key():
        return False
    try:
        import anthropic  # noqa: F401
        return True
    except ImportError:
        return False


def context(res, max_exceptions: int = 30) -> dict:
    """Compact, already-computed facts for the model (no raw ledgers)."""
    s = res.summary()
    k = res.metrics["kpis"]
    ex = res.exceptions
    pct = {"ARR growth", "Gross revenue retention (GRR)", "Net revenue retention (NRR)", "Logo churn – opening cohort",
           "Average monthly gross MRR churn", "Gross margin % (FY)"}
    return {
        "company": s["company"], "period": f"{s['fy_start']:%d-%b-%Y} to {s['fy_end']:%d-%b-%Y}",
        "headline": {
            "revenue_expected": inr(s["revenue_expected"]), "revenue_gl": inr(s["revenue_gl"]),
            "revenue_difference_gl_minus_expected": inr(s["revenue_gl"] - s["revenue_expected"]),
            "billing_expected": inr(s["billing_expected"]), "billing_invoiced": inr(s["billing_invoiced"]),
            "deferred_revenue_schedule_fy_end": inr(s["deferred_expected_close"]),
            "deferred_revenue_gl_fy_end": inr(s["deferred_gl_close"]),
            "deferred_unexplained_fy_end": inr(s["unexplained_close"]),
            "exception_count": s["exceptions"], "high_severity_count": s["high"],
        },
        "kpis": {kk: (f"{v * 100:.1f}%" if kk in pct else (f"{v:.1f}" if kk in ("LTV : CAC", "CAC payback (months)")
                                                          else inr(v))) for kk, v in k.items()},
        "exceptions": [
            {"id": r.ID, "severity": r.Severity, "rule": r.Rule, "title": r.Title, "contract": r.Contract, "line": r.Line,
             "months": r["Month(s)"], "detail": r.Detail, "correction": r["Suggested correction"],
             "fy_impact": inr(r["FY impact (INR)"]), "largest_monthly_impact": inr(r["Largest monthly impact (INR)"]),
             "status": r.Status}
            for _, r in ex.head(max_exceptions).iterrows()
        ],
    }


def _call(prompt: str, res, max_tokens: int | None = None) -> str | None:
    if not available():
        return None
    import anthropic
    cfg = res.config["ai"]
    client = anthropic.Anthropic(api_key=api_key())
    msg = client.messages.create(
        model=cfg["model"], max_tokens=max_tokens or int(cfg["max_tokens"]), system=SYSTEM,
        messages=[{"role": "user", "content": "Context (JSON):\n" + json.dumps(context(res), default=str) + "\n\n" + prompt}],
    )
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()


def month_end_commentary(res) -> str | None:
    return _call("Write a month-end / year-end commentary of about 200 words for the CFO: revenue vs GL, billings, "
                 "deferred revenue position and what explains the difference, the most important exceptions (by ID) "
                 "and the key SaaS metrics. End with three prioritised actions.", res)


def explain_exception(res, exception_id: str) -> str | None:
    return _call(f"Explain exception {exception_id} in plain English for an accountant: what went wrong, why it matters "
                 f"under Ind AS 115 or GST, and exactly what to correct. Keep it under 150 words.", res, 400)


def ask(res, question: str) -> str | None:
    return _call(f"Answer this question using only the context: {question}", res, 600)
