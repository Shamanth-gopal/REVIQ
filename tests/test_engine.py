"""Edge-case unit tests for the accounting rules."""
import datetime as dt

import pandas as pd
import pytest

from reviq.engine.dates import days_incl, months_between
from reviq.engine.schedules import cumulative_billing, cumulative_revenue
from reviq.report.formatting import inr

D = dt.date


def line(res, lid):
    return res.lines.set_index("line_id").loc[lid].rename(lid).to_frame().T.reset_index() \
        .rename(columns={"index": "line_id"}).iloc[0]


def test_whole_month_rule():
    assert months_between(D(2027, 4, 1), D(2028, 4, 1)) == 12
    assert months_between(D(2026, 1, 15), D(2028, 1, 15)) == 24
    assert days_incl(D(2026, 7, 15), D(2026, 7, 31)) == 17


def test_leap_year_term(res):
    k118 = line(res, "K-118-01")
    assert k118.end == D(2028, 2, 29)
    assert k118.months_orig == 12
    assert k118.invoiced_eff == pytest.approx(12 * 21600)


def test_mid_month_start_proration(res):
    assert res.schedules.revenue.loc["K-112-01", D(2026, 7, 31)] == pytest.approx(18108.49, abs=0.01)


def test_termination_true_up(res):
    rev = res.schedules.revenue
    assert rev.loc["K-108-01", D(2026, 11, 30)] == pytest.approx(30740, abs=1)
    assert rev.loc["K-108-01", D(2026, 12, 31)] == 0
    assert rev.loc["K-108-02", D(2026, 11, 30)] == pytest.approx(15123, abs=1)
    assert rev.loc["K-108-02", D(2027, 1, 31)] == 0
    # before termination the original daily rate applies (no retrospective re-spread)
    assert rev.loc["K-108-01", D(2026, 4, 30)] == pytest.approx(360000 * 30 / 365, abs=0.01)


def test_terminated_line_fully_billed_and_recognised(res):
    l8 = line(res, "K-108-01")
    assert cumulative_revenue(l8, D(2030, 1, 1)) == pytest.approx(300000)
    assert cumulative_billing(l8, D(2030, 1, 1)) == pytest.approx(300000)


def test_usage_cutoff_unbilled_at_year_end(res):
    d = res.schedules.deferred
    assert d.loc["K-102-03", D(2027, 3, 31)] == pytest.approx(-98000)   # Mar-27 usage invoiced 05-Apr-27
    assert res.schedules.billing.loc["K-102-03", D(2026, 4, 30)] == pytest.approx(34000)  # Mar-26 usage billed Apr


def test_multi_year_annual_billing(res):
    ev = res.schedules.expected_invoices
    k116 = ev[ev.line_id == "K-116-01"]
    assert len(k116) == 2 and (k116.amount == 1382400).all()
    assert list(k116.invoice_date) == [D(2026, 12, 1), D(2027, 12, 1)]


def test_point_in_time_on_delivery(res):
    rev = res.schedules.revenue
    assert rev.loc["K-110-03", D(2026, 5, 31)] == pytest.approx(40000)
    assert rev.loc["K-113-03", D(2026, 8, 31)] == pytest.approx(55070.82, abs=0.01)


def test_waived_lines_not_billed(res):
    ev = res.schedules.expected_invoices
    assert ev[ev.line_id.isin(["K-113-02", "K-113-03"])].empty


def test_indian_number_format():
    assert inr(12345678.4) == "1,23,45,678"
    assert inr(-98000) == "-98,000"
    assert inr(999) == "999"


def test_excel_pack_builds(res):
    from openpyxl import load_workbook
    import io
    from reviq.report.excel_pack import build_pack
    wb = load_workbook(io.BytesIO(build_pack(res)))
    assert {"Summary", "Exceptions", "Adjusting_Entries", "Deferred_Walk", "GST_Check", "SaaS_Metrics"} <= set(wb.sheetnames)


def test_ai_context_has_no_raw_ledgers(res):
    from reviq.ai.commentary import context
    ctx = context(res)
    assert set(ctx) == {"company", "period", "headline", "kpis", "exceptions"}
    assert len(ctx["exceptions"]) == 21 + 2


def test_bad_workbook_reports_issue(tmp_path):
    from reviq.io.loader import LoadError, load_workbook
    p = tmp_path / "bad.xlsx"
    pd.DataFrame({"a": [1]}).to_excel(p, index=False)
    with pytest.raises(LoadError):
        load_workbook(str(p))
