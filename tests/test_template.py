"""The input template must load in REVIQ exactly like the sample workbook."""
import io

import openpyxl
import pandas as pd
import pytest

from conftest import SAMPLE
from reviq.io.loader import LoadError, load_workbook
from reviq.io.template import SPEC, build_template
from reviq.pipeline import run


def _filled_template(tmp_path):
    wb = openpyxl.load_workbook(io.BytesIO(build_template()))
    sample = pd.read_excel(SAMPLE, sheet_name=None)
    st = wb["Company_Settings"]
    params = dict(zip(sample["Company_Settings"].iloc[:, 0], sample["Company_Settings"].iloc[:, 1]))
    for r in range(2, st.max_row + 1):
        name = st.cell(row=r, column=1).value
        if name in params:
            v = params[name]
            st.cell(row=r, column=2, value=v.to_pydatetime() if hasattr(v, "to_pydatetime") else v)
    for sheet, cols in SPEC.items():
        df = sample[sheet]
        assert len(df.columns) == len(cols), sheet
        ws = wb[sheet]
        for i, row in enumerate(df.itertuples(index=False), start=2):
            for j, v in enumerate(row, start=1):
                if pd.isna(v):
                    continue
                ws.cell(row=i, column=j, value=v.to_pydatetime() if hasattr(v, "to_pydatetime") else v)
    path = tmp_path / "filled_template.xlsx"
    wb.save(path)
    return path


def test_template_headers_match_loader():
    wb = openpyxl.load_workbook(io.BytesIO(build_template()))
    assert {"Guide", "Company_Settings", *SPEC} <= set(wb.sheetnames)
    for sheet, cols in SPEC.items():
        assert [c.value for c in wb[sheet][1]] == [c[0] for c in cols]


def test_blank_template_gives_clear_message():
    with pytest.raises(LoadError):
        load_workbook(io.BytesIO(build_template()))


def test_filled_template_reproduces_sample_results(tmp_path, res):
    r2 = run(str(_filled_template(tmp_path)))
    assert r2.summary()["revenue_expected"] == pytest.approx(res.summary()["revenue_expected"], abs=0.01)
    assert r2.summary()["deferred_gl_close"] == pytest.approx(res.summary()["deferred_gl_close"], abs=0.01)
    a = res.exceptions[["Rule", "Line", "FY impact (INR)"]].reset_index(drop=True)
    b = r2.exceptions[["Rule", "Line", "FY impact (INR)"]].reset_index(drop=True)
    pd.testing.assert_frame_equal(a, b)
    assert r2.metrics["kpis"]["CAC"] == pytest.approx(res.metrics["kpis"]["CAC"])
