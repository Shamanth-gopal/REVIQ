"""Indian-style number formatting (lakh / crore grouping)."""
from __future__ import annotations

import math


def inr(value, decimals: int = 0) -> str:
    """Format a number with Indian digit grouping, e.g. 12345678.9 -> '1,23,45,679'."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    v = round(abs(float(value)), decimals)
    neg = value < 0 and v != 0
    whole = int(v)
    frac = f"{v - whole:.{decimals}f}"[1:] if decimals else ""
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups + [tail])
    return ("-" if neg else "") + s + frac


def excel_inr_format(value) -> str:
    """Excel number format giving Indian grouping for the magnitude of this value."""
    try:
        a = abs(float(value))
    except (TypeError, ValueError):
        return "General"
    if a >= 1e7:
        return '##\\,##\\,##\\,##0'
    if a >= 1e5:
        return '##\\,##\\,##0'
    return '#,##0'


def lakh(value) -> str:
    """Short display: crore above 1 Cr, else lakh."""
    if abs(value) >= 1e7:
        return f"₹{value / 1e7:,.2f} Cr"
    return f"₹{value / 1e5:,.2f} L"
