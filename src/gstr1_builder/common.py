"""Shared helpers: config loading, value parsing, GSTIN check digit."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import lru_cache
from importlib import resources
from typing import Any, Dict, Optional

_CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z][Z][0-9A-Z]$")


@lru_cache(maxsize=None)
def load_data(name: str) -> Dict[str, Any]:
    text = resources.files("gstr1_builder").joinpath("data").joinpath(name).read_text(encoding="utf-8")
    return json.loads(text)


def config() -> Dict[str, Any]:
    return load_data("gstr1_config.json")


def state_codes() -> Dict[str, Dict[str, Any]]:
    return load_data("state_codes.json")["codes"]


def gstin_check_digit(first14: str) -> str:
    """GSTN mod-36 check character for the first 14 characters of a GSTIN."""
    total = 0
    for i, ch in enumerate(first14):
        product = _CHARSET.index(ch) * (1 if i % 2 == 0 else 2)
        total += product // 36 + product % 36
    return _CHARSET[(36 - total % 36) % 36]


def gstin_error(gstin: str) -> Optional[str]:
    """Return an error message, or ``None`` if the GSTIN is structurally valid."""
    if not _GSTIN_RE.match(gstin):
        return f"GSTIN '{gstin}' has an invalid format"
    if gstin[:2] not in state_codes():
        return f"GSTIN '{gstin}' has unknown state code {gstin[:2]}"
    if gstin_check_digit(gstin[:14]) != gstin[14]:
        return f"GSTIN '{gstin}' has a wrong check digit"
    return None


def to_decimal(value: Any) -> Optional[Decimal]:
    """Parse a spreadsheet cell to Decimal; blank -> ``None``; raises ValueError if junk."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("boolean is not a number")
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        return Decimal(repr(value))
    if isinstance(value, int):
        return Decimal(value)
    text = str(value).strip().replace(",", "").replace("₹", "").replace("%", "")
    if text == "" or text == "-":
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        raise ValueError(f"'{value}' is not a number") from None


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def to_float(value: Decimal) -> float:
    """Decimals go into GSTR-1 JSON as numbers with 2 decimals."""
    return float(money(value))


def parse_date(value: Any) -> Optional[date]:
    """Excel dates, ``dd-mm-yyyy``, ``dd/mm/yyyy``, ``yyyy-mm-dd``, ``dd-Mon-yyyy``."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip().split(" ")[0]
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%b-%Y", "%d.%m.%Y", "%d-%m-%y", "%d/%m/%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"'{value}' is not a date (use dd-mm-yyyy)")


def fmt_date(d: date) -> str:
    return d.strftime(config()["date_format"])


def match_alias(value: Any, table: Dict[str, list]) -> Optional[str]:
    """Map free text (e.g. 'Credit Note') to a code using alias lists from config."""
    text = re.sub(r"\s+", " ", str(value or "").strip().lower())
    for code, aliases in table.items():
        if text == code.lower() or text in aliases:
            return code
    return None


def resolve_pos(value: Any) -> Optional[str]:
    """State code from '27', 27, '27-Maharashtra', 'Maharashtra'. ``None`` if unknown."""
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    if not text:
        return None
    m = re.match(r"^(\d{1,2})\b", text)
    codes = state_codes()
    if m and m.group(1).zfill(2) in codes:
        return m.group(1).zfill(2)
    low = re.sub(r"^\d+\s*[-:]\s*", "", text).lower()
    for code, info in codes.items():
        if info["name"].lower() == low:
            return code
    return None


def b2cl_threshold(on: date) -> Decimal:
    """B2CL invoice-value threshold applicable on a date (from config)."""
    amount = None
    for slab in sorted(config()["b2cl_threshold"], key=lambda s: s["effective_from"]):
        if on >= datetime.strptime(slab["effective_from"], "%Y-%m-%d").date():
            amount = slab["amount"]
    return Decimal(str(amount if amount is not None else config()["b2cl_threshold"][0]["amount"]))


def period_bounds(period: str) -> "tuple[date, date]":
    """``"042025"`` -> (1-Apr-2025, 30-Apr-2025). Raises ValueError if malformed."""
    if not re.fullmatch(r"(0[1-9]|1[0-2])\d{4}", period or ""):
        raise ValueError(f"Period '{period}' must be MMYYYY, e.g. 042025")
    month, year = int(period[:2]), int(period[2:])
    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    from datetime import timedelta

    return start, end - timedelta(days=1)
