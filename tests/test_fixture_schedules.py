"""Compare the engine with the answer key (tolerance INR 1 per line per month)."""
import numpy as np
import openpyxl
import pytest

from conftest import FIXTURE, fixture_block

TOL = 1.0


def _compare(actual, expected, label):
    expected = expected.loc[actual.index]
    diff = actual.values - expected.values
    bad = np.argwhere(np.abs(diff) > TOL)
    msgs = [f"{actual.index[i]} {actual.columns[j]}: expected {expected.values[i, j]:,.2f}, got {actual.values[i, j]:,.2f}"
            for i, j in bad[:30]]
    assert not msgs, f"{label}: {len(bad)} differences\n" + "\n".join(msgs)


def test_all_43_lines_present(line_ids):
    assert len(line_ids) == 43


def test_expected_revenue_monthly(res, line_ids):
    # Expected_Revenue columns: A-D ids (index uses A), E-Q cumulative, R blank, S-AD monthly
    _compare(res.schedules.revenue, fixture_block("Expected_Revenue", 17, 29, line_ids), "Expected revenue")


def test_expected_revenue_cumulative(res, line_ids):
    _compare(res.schedules.cum_revenue, fixture_block("Expected_Revenue", 3, 16, line_ids), "Cumulative revenue")


def test_expected_billing_monthly(res, line_ids):
    _compare(res.schedules.billing, fixture_block("Expected_Billing", 17, 29, line_ids), "Expected billing")


def test_invoiced_by_line_month(res, line_ids):
    _compare(res.billing["invoiced"], fixture_block("Expected_Billing", 31, 43, line_ids), "Invoiced")


def test_gl_revenue_by_line_month(res, line_ids):
    _compare(res.revenue["gl"], fixture_block("Rev_Recon", 17, 29, line_ids), "GL revenue")


def test_expected_deferred(res, line_ids):
    _compare(res.schedules.deferred, fixture_block("Expected_Deferred", 3, 16, line_ids), "Expected deferred")


def test_allocations(res, line_ids):
    fx = fixture_block("Line_Calc", 0, 40, line_ids)
    L = res.lines.set_index("line_id").loc[fx.index]
    for col, eng in (("Allocated price – original", "alloc_orig"), ("Allocated price – effective", "alloc_eff"),
                     ("Invoiced price – effective", "invoiced_eff"), ("Monthly fee (net)", "monthly_fee")):
        d = (L[eng] - fx[col]).abs()
        assert d.max() <= TOL, f"{col}: {d[d > TOL].to_dict()}"
    assert L.loc["K-113-01", "alloc_eff"] == pytest.approx(1057359.77, abs=0.01)
    assert L.loc["K-113-02", "alloc_eff"] == pytest.approx(183569.41, abs=0.01)
    assert L.loc["K-113-03", "alloc_eff"] == pytest.approx(55070.82, abs=0.01)


def test_rpo(res, line_ids):
    fx = fixture_block("Line_Calc", 0, 40, line_ids)
    r = res.rpo.set_index("line_id")
    assert (r.rpo_total - fx.loc[r.index, "RPO at FY end"]).abs().max() <= TOL
    assert (r.rpo_within_12m - fx.loc[r.index, "RPO within 12 months"]).abs().max() <= TOL


def test_totals(res):
    s = res.summary()
    assert s["revenue_expected"] == pytest.approx(10121604.03, abs=1)
    assert s["revenue_gl"] == pytest.approx(10474012, abs=1)
    assert s["billing_expected"] == pytest.approx(11942780, abs=1)
    assert s["billing_invoiced"] == pytest.approx(11911580, abs=1)
    assert res.schedules.deferred.iloc[:, 0].sum() == pytest.approx(1231902.30, abs=1)
    assert s["deferred_expected_close"] == pytest.approx(3053078.28, abs=1)
    assert s["deferred_gl_close"] == pytest.approx(2693470, abs=1)


def test_deferred_walk_fully_explained(res):
    assert res.walk.loc["Unexplained difference"].abs().max() < TOL
    wb = openpyxl.load_workbook(FIXTURE, data_only=True)
    ws = wb["Deferred_Recon"]
    fx_diff = [ws.cell(row=7, column=c).value for c in range(2, 15)]
    assert np.allclose(res.walk.loc["Difference (GL − expected)"].values, fx_diff, atol=TOL)


def test_kpis_match_fixture(res):
    wb = openpyxl.load_workbook(FIXTURE, data_only=True)
    ws = wb["SaaS_Metrics"]
    fx = {ws.cell(row=r, column=1).value: ws.cell(row=r, column=4).value for r in range(1, ws.max_row + 1)
          if ws.cell(row=r, column=4).value is not None and ws.cell(row=r, column=1).value}
    k = res.metrics["kpis"]
    pairs = {"Opening ARR": "Opening ARR", "Closing ARR": "Closing ARR", "Gross revenue retention (GRR)": None,
             "Net revenue retention (NRR)": None, "Logo churn – opening cohort": None, "CAC": None, "ARPA": None,
             "LTV": None, "CAC payback (months)": None, "RPO at FY end": None,
             "  of which within 12 months": "RPO within 12 months", "Average monthly gross MRR churn": None,
             "Gross margin % (FY)": None}
    for fx_label, eng_label in pairs.items():
        assert k[eng_label or fx_label] == pytest.approx(fx[fx_label], rel=1e-6, abs=0.01), fx_label
