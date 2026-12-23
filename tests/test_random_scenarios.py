"""Stress tests on freshly generated random datasets.

``scenario_generator.py`` builds a fictional company, computes the truth with its own
implementation of the accounting rules (no REVIQ code), plants errors on separate lines
and writes the workbook. REVIQ must reproduce the truth and find exactly the planted errors.
"""
import numpy as np
import pandas as pd
import pytest

from scenario_generator import Scenario
from reviq.pipeline import run

ALL_RULES = ("BILL_MISSING", "BILL_DUPLICATE", "BILL_PRICE", "BILL_LATE", "BILL_AFTER_TERMINATION", "GST_TYPE",
             "GST_AMOUNT", "REV_INVOICE_BASIS", "REV_UPFRONT_ONE_TIME", "REV_MISSED_PERIOD", "REV_PRORATION",
             "REV_MISPOSTING", "REV_CUTOFF_USAGE", "OPEN_BALANCE", "REV_UNMAPPED")


def _run(tmp_path, seed, plant, **kw):
    sc = Scenario(seed, 30, plant)
    path = sc.write(tmp_path / f"s{seed}.xlsx", **kw)
    return sc, run(str(path))


def _found(res):
    ex = res.exceptions
    ex = ex[ex.Severity != "Info"]
    return {(r.Rule, r.Line if isinstance(r.Line, str) else None) for r in ex.itertuples()} - {("DEF_DIFFERENCE", None)}


@pytest.mark.parametrize("seed", [101, 104, 109, 118, 119])
def test_random_dataset_with_planted_errors(tmp_path, seed):
    sc, res = _run(tmp_path, seed, ALL_RULES)
    for lid, truth in sc.exp_rev.items():
        assert np.allclose(res.schedules.revenue.loc[lid].values, truth, atol=0.01), lid
    for lid, truth in sc.exp_bill.items():
        assert np.allclose(res.schedules.billing.loc[lid].values, truth, atol=0.01), lid
    assert res.walk.loc["Unexplained difference"].abs().max() < 1
    assert _found(res) == set(sc.planted)


def test_clean_dataset_has_no_exceptions(tmp_path):
    _, res = _run(tmp_path, 99, ())
    assert _found(res) == set()
    assert res.walk.loc["Difference (GL − expected)"].abs().max() < 10  # whole-rupee GL rounding only


def test_header_variants_and_missing_optional_sheets(tmp_path):
    sc, res = _run(tmp_path, 77, ALL_RULES, header_variants=True, drop_optional=True)
    assert _found(res) == set(sc.planted)
    assert res.metrics["kpis"]["CAC"] == 0  # no Opex sheet → CAC not computed, no crash


def test_broken_references_are_reported(tmp_path):
    sc = Scenario(5, 10, ())
    path = sc.write(tmp_path / "broken.xlsx")
    xl = pd.read_excel(path, sheet_name=None)
    xl["Contract_Lines"].loc[0, "Contract ID"] = "NO-SUCH-CONTRACT"
    xl["Contract_Lines"] = pd.concat([xl["Contract_Lines"], xl["Contract_Lines"].iloc[[1]]])  # duplicate Line ID
    bad = tmp_path / "broken2.xlsx"
    with pd.ExcelWriter(bad) as xw:
        for k, v in xl.items():
            v.to_excel(xw, sheet_name=k, index=False)
    with pytest.raises(ValueError) as e:
        run(str(bad))
    assert "Unknown contract NO-SUCH-CONTRACT" in str(e.value) and "Duplicate line_id" in str(e.value)
