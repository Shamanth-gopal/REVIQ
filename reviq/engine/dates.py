"""Date helpers that mirror the Excel functions used in the accounting policy."""
from __future__ import annotations

import datetime as dt
import math
from typing import Any

from dateutil.relativedelta import relativedelta

Date = dt.date


def to_date(value: Any) -> Date | None:
    """Convert Excel / pandas / python values to ``datetime.date`` (None for blanks)."""
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if hasattr(value, "to_pydatetime"):  # pandas Timestamp
        if str(value) == "NaT":
            return None
        value = value.to_pydatetime()
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, (int, float)):  # Excel serial (1900 date system)
        return dt.date(1899, 12, 30) + dt.timedelta(days=int(value))
    if isinstance(value, str) and value.strip():
        import pandas as pd
        return pd.to_datetime(value, dayfirst=True).date()
    return None


def eom(d: Date) -> Date:
    """EOMONTH(d, 0)."""
    return d.replace(day=1) + relativedelta(months=1) - dt.timedelta(days=1)


def edate(d: Date, months: int) -> Date:
    """EDATE(d, months)."""
    return d + relativedelta(months=months)


def months_between(start: Date, end: Date) -> int:
    """DATEDIF(start, end, "m") – whole months."""
    r = relativedelta(end, start)
    return r.years * 12 + r.months


def days_incl(a: Date, b: Date) -> int:
    """Inclusive day count from a to b."""
    return (b - a).days + 1


def month_ends(first_eom: Date, n: int) -> list[Date]:
    out = [eom(first_eom)]
    for _ in range(n - 1):
        out.append(eom(out[-1] + dt.timedelta(days=1)))
    return out
