"""The agent must find every planted error (E01–E21 in the answer key) and nothing else."""
import pytest

EXPECTED = {
    ("OPEN_BALANCE", "K-105-01"),
    ("BILL_MISSING", "K-112-01"),
    ("BILL_DUPLICATE", "K-106R-01"),
    ("BILL_PRICE", "K-114-01"),
    ("BILL_LATE", "K-109-01"),
    ("BILL_PERIOD_MISMATCH", "K-117-01"),
    ("BILL_AFTER_TERMINATION", "K-108-01"),
    ("GST_TYPE", "K-110-01, K-110-02, K-110-03"),
    ("GST_TYPE", "K-102E-01"),
    ("REV_INVOICE_BASIS", "K-110-01"),
    ("REV_UPFRONT_ONE_TIME", "K-116-02"),
    ("REV_AFTER_TERMINATION", "K-108-01"),
    ("REV_AFTER_TERMINATION", "K-108-02"),
    ("REV_MISSED_PERIOD", "K-109-01"),
    ("REV_PRORATION", "K-112-01"),
    ("REV_ALLOCATION", "K-113-01"),
    ("REV_ALLOCATION", "K-113-02"),
    ("REV_ALLOCATION", "K-113-03"),
    ("REV_MISPOSTING", "K-101R-01 / K-104R-01"),
    ("REV_CUTOFF_USAGE", "K-105-02"),
    ("DEF_DIFFERENCE", None),
}


def _found(res):
    ex = res.exceptions
    ex = ex[ex.Severity != "Info"]
    return {(r.Rule, r.Line if isinstance(r.Line, str) else None) for r in ex.itertuples()}


def test_every_planted_error_found(res):
    missing = EXPECTED - _found(res)
    assert not missing, f"Not detected: {sorted(missing, key=str)}"


def test_no_false_positives(res):
    extra = _found(res) - EXPECTED
    assert not extra, f"Unexpected exceptions: {sorted(extra, key=str)}"


def test_no_unexplained_or_unmapped(res):
    rules = set(res.exceptions.Rule)
    assert "DEF_UNEXPLAINED" not in rules and "REV_UNMAPPED" not in rules and "REV_OTHER" not in rules


@pytest.mark.parametrize("rule,line,fy,largest", [
    ("BILL_MISSING", "K-112-01", -97200, 97200),
    ("BILL_PRICE", "K-114-01", 36000, 36000),
    ("BILL_AFTER_TERMINATION", "K-108-01", 30000, 30000),
    ("BILL_DUPLICATE", "K-106R-01", 0, 119700),
    ("BILL_LATE", "K-109-01", 0, 115920),
    ("REV_INVOICE_BASIS", "K-110-01", 47342.47, 527079.45),
    ("REV_UPFRONT_ONE_TIME", "K-116-02", 250342.00, 287277.70),
    ("REV_AFTER_TERMINATION", "K-108-01", 58847.78, 30000),
    ("REV_PRORATION", "K-112-01", 14289.58, 14291.51),
    ("REV_ALLOCATION", "K-113-03", -55070.82, 55070.82),
    ("REV_MISPOSTING", "K-101R-01 / K-104R-01", 0, 58586.30),
    ("REV_CUTOFF_USAGE", "K-105-02", 0, 70000),
])
def test_impact_amounts(res, rule, line, fy, largest):
    ex = res.exceptions
    r = ex[(ex.Rule == rule) & (ex.Line == line)].iloc[0]
    assert r["FY impact (INR)"] == pytest.approx(fy, abs=1)
    assert r["Largest monthly impact (INR)"] == pytest.approx(largest, abs=1)


def test_gst_export_overcharge(res):
    ex = res.exceptions
    r = ex[(ex.Rule == "GST_TYPE") & (ex.Contract == "K-110")].iloc[0]
    assert r["FY impact (INR)"] == pytest.approx(128880, abs=1)


def test_duplicate_marked_resolved(res):
    ex = res.exceptions
    assert ex[ex.Rule == "BILL_DUPLICATE"].iloc[0].Status == "Resolved – timing"


def test_usage_unbilled_information_items(res):
    info = res.exceptions[res.exceptions.Severity == "Info"]
    assert set(info.Line) == {"K-102-03", "K-105R-02"}
