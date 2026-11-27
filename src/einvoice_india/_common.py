"""Config loading and small helpers."""

from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from importlib import resources
from typing import Any, Dict, Optional

_CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z][Z][0-9A-Z]$")


@lru_cache(maxsize=None)
def _load(name: str) -> Dict[str, Any]:
    text = resources.files("einvoice_india").joinpath("data").joinpath(name).read_text(encoding="utf-8")
    return json.loads(text)


def config() -> Dict[str, Any]:
    return _load("einvoice_config.json")


def state_codes() -> Dict[str, Dict[str, Any]]:
    return _load("state_codes.json")["codes"]


def gstin_problem(gstin: str) -> Optional[str]:
    """``None`` if the GSTIN is structurally valid (format, state, check digit)."""
    g = str(gstin or "").upper()
    if not _GSTIN_RE.match(g):
        return "invalid GSTIN format"
    if g[:2] not in state_codes():
        return f"unknown state code {g[:2]} in GSTIN"
    total = 0
    for i, ch in enumerate(g[:14]):
        p = _CHARSET.index(ch) * (1 if i % 2 == 0 else 2)
        total += p // 36 + p % 36
    if _CHARSET[(36 - total % 36) % 36] != g[14]:
        return "wrong GSTIN check digit"
    return None


def D(value: Any) -> Decimal:
    """Decimal from JSON numbers / strings (floats via repr)."""
    if value is None or value == "":
        return Decimal("0")
    if isinstance(value, float):
        return Decimal(repr(value))
    return Decimal(str(value))


def r2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def num(value: Decimal) -> float:
    """JSON numbers with 2 decimals."""
    return float(r2(value))
