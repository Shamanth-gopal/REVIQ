"""Configuration loading with safe defaults."""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml

DEFAULTS: dict[str, Any] = {
    "thresholds": {"difference": 10.0, "high_severity": 100000.0, "late_invoice_grace_days": 5},
    "gst": {"rate": 0.18, "export_tax_type": "Export – LUT (nil)"},
    "billing": {"usage_invoice_day": 5},
    "gl_accounts": {
        "deferred_revenue": "2310 Deferred revenue (contract liability)",
        "unbilled_revenue": "1360 Unbilled revenue (contract asset)",
        "trade_receivables": "1310 Trade receivables",
        "output_gst": "2420 Output GST payable",
    },
    "ai": {"model": "claude-sonnet-5-5", "max_tokens": 900},
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: str | Path | None = None, overrides: dict | None = None) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    if path is None:
        candidate = Path(__file__).resolve().parents[1] / "config.yaml"
        path = candidate if candidate.exists() else None
    if path is not None and Path(path).exists():
        with open(path, encoding="utf-8") as fh:
            cfg = _merge(cfg, yaml.safe_load(fh) or {})
    return _merge(cfg, overrides or {})
