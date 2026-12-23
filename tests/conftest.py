from pathlib import Path

import pandas as pd
import pytest

from reviq.pipeline import run

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "sample_data" / "REVIQ_Sample_Input_FY27.xlsx"
FIXTURE = ROOT / "tests" / "fixtures" / "REVIQ_Expected_Results_FY27.xlsx"


@pytest.fixture(scope="session")
def res():
    return run(str(SAMPLE))


@pytest.fixture(scope="session")
def line_ids(res):
    return list(res.lines.line_id)


def fixture_block(sheet: str, first: int, last: int, line_ids) -> pd.DataFrame:
    """Read a calculated fixture sheet (headers row 4) and keep only real contract lines.

    The fixture also holds 'Total', 'Net deferred revenue', 'of which…' and note rows –
    these are excluded so they are never compared as lines.
    """
    df = pd.read_excel(FIXTURE, sheet_name=sheet, header=3)
    df = df[df.iloc[:, 0].isin(line_ids)].set_index(df.columns[0])
    return df.iloc[:, first:last]
