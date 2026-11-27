"""Read a sales register (CSV/Excel) into normalised :class:`SalesRow` objects."""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from .common import config, load_data, match_alias, parse_date, resolve_pos, to_decimal

PathLike = Union[str, Path]


@dataclass
class Issue:
    """A validation problem. ``severity`` is ``ERROR`` (blocks JSON) or ``WARNING``."""

    severity: str
    message: str
    row: Optional[int] = None
    invoice_no: str = ""
    field: str = ""


@dataclass
class SalesRow:
    """One line of the sales register after mapping and type conversion."""

    row: int
    doc_type: str = "INV"  # INV, C (credit note), D (debit note)
    invoice_no: str = ""
    invoice_date: Optional[date] = None
    recipient_gstin: str = ""
    recipient_name: str = ""
    place_of_supply: Optional[str] = None
    reverse_charge: bool = False
    invoice_type: str = "R"  # R, SEWP, SEWOP, DE
    invoice_value: Optional[Decimal] = None
    hsn: str = ""
    description: str = ""
    uqc: str = ""
    quantity: Decimal = Decimal("0")
    taxable_value: Optional[Decimal] = None
    rate: Optional[Decimal] = None
    igst: Optional[Decimal] = None
    cgst: Optional[Decimal] = None
    sgst: Optional[Decimal] = None
    cess: Decimal = Decimal("0")
    export_type: Optional[str] = None  # WPAY / WOPAY
    port_code: str = ""
    shipping_bill_no: str = ""
    shipping_bill_date: Optional[date] = None
    cancelled: bool = False
    issues: List[Issue] = field(default_factory=list)


def _norm(header: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(header or "").lower())


def load_mapping(path: Optional[PathLike] = None) -> Dict[str, List[str]]:
    """Default mapping merged with an optional user JSON/YAML file.

    User file format: ``{"columns": {"invoice_no": "Bill No", "rate": ["GST%", "Rate"]}}``.
    """
    mapping: Dict[str, List[str]] = {k: list(v) for k, v in load_data("default_mapping.json")["columns"].items()}
    if path:
        p = Path(path)
        text = p.read_text(encoding="utf-8")
        if p.suffix.lower() in (".yml", ".yaml"):
            try:
                import yaml  # type: ignore[import-untyped]
            except ImportError as exc:  # pragma: no cover
                raise ImportError("YAML mapping needs PyYAML: pip install 'gstr1-builder[yaml]'") from exc
            user = yaml.safe_load(text) or {}
        else:
            user = json.loads(text)
        for key, val in (user.get("columns", user) or {}).items():
            if key.startswith("_"):
                continue
            if key not in mapping:
                raise ValueError(f"Unknown mapping field '{key}'. Valid: {sorted(mapping)}")
            mapping[key] = [val] if isinstance(val, str) else list(val)
    return mapping


def read_table(path: PathLike, sheet: Optional[str] = None) -> Tuple[List[str], List[Dict[str, Any]]]:
    """Return (headers, rows) from a CSV or Excel file. First non-empty row is the header."""
    p = Path(path)
    if p.suffix.lower() == ".csv":
        with p.open(newline="", encoding="utf-8-sig") as fh:
            reader = csv.reader(fh)
            data = [r for r in reader]
    elif p.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook

        wb = load_workbook(p, read_only=True, data_only=True)
        ws = wb[sheet] if sheet else wb.active
        data = [list(r) for r in ws.iter_rows(values_only=True)]
        wb.close()
    else:
        raise ValueError(f"Unsupported file type '{p.suffix}' (use .xlsx or .csv)")
    while data and all(c is None or str(c).strip() == "" for c in data[0]):
        data.pop(0)
    if not data:
        return [], []
    headers = ["" if h is None else str(h).strip() for h in data[0]]
    rows = []
    for r in data[1:]:
        if all(c is None or str(c).strip() == "" for c in r):
            continue
        rows.append(dict(zip(headers, r)))
    return headers, rows


def _find_columns(headers: List[str], mapping: Dict[str, List[str]]) -> Dict[str, str]:
    by_norm = {_norm(h): h for h in headers if h}
    found = {}
    for fld, candidates in mapping.items():
        for cand in candidates:
            if _norm(cand) in by_norm:
                found[fld] = by_norm[_norm(cand)]
                break
    return found


def _text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


REQUIRED = ("invoice_no", "invoice_date", "taxable_value", "rate")


def parse_rows(headers: List[str], raw_rows: List[Dict[str, Any]], mapping: Dict[str, List[str]],
               start_row: int = 2) -> Tuple[List[SalesRow], List[Issue]]:
    """Convert raw dict rows to :class:`SalesRow`. Returns (rows, file-level issues)."""
    cols = _find_columns(headers, mapping)
    file_issues = [Issue("ERROR", f"Required column for '{f}' not found (looked for {mapping[f]})", field=f)
                   for f in REQUIRED if f not in cols]
    if file_issues:
        return [], file_issues
    cfg = config()
    out: List[SalesRow] = []
    for offset, raw in enumerate(raw_rows):
        r = SalesRow(row=start_row + offset)

        def get(f: str) -> Any:
            return raw.get(cols[f]) if f in cols else None

        def bad(f: str, msg: str, sev: str = "ERROR") -> None:
            r.issues.append(Issue(sev, msg, r.row, r.invoice_no, f))

        r.invoice_no = _text(get("invoice_no"))
        doc = match_alias(get("doc_type"), cfg["doc_types"])
        if doc is None:
            bad("doc_type", f"Unknown document type '{get('doc_type')}' (use Invoice / Credit Note / Debit Note)")
        else:
            r.doc_type = doc
        inv_type = match_alias(get("invoice_type"), cfg["inv_types"])
        exp = match_alias(get("export_type"), cfg["export_types"]) if _text(get("export_type")) else None
        if inv_type is None:
            # an "Invoice Type" of "Export with payment" etc. is accepted too
            exp = exp or match_alias(get("invoice_type"), cfg["export_types"])
            if exp is None:
                bad("invoice_type", f"Unknown invoice type '{get('invoice_type')}'")
            inv_type = "R"
        r.invoice_type, r.export_type = inv_type, exp
        r.recipient_gstin = _text(get("recipient_gstin")).upper().replace(" ", "")
        if r.recipient_gstin.upper() in ("NA", "N/A", "URP", "-", "UNREGISTERED"):
            r.recipient_gstin = ""
        r.recipient_name = _text(get("recipient_name"))
        pos_raw = get("place_of_supply")
        r.place_of_supply = resolve_pos(pos_raw)
        if _text(pos_raw) and r.place_of_supply is None:
            bad("place_of_supply", f"Unknown place of supply '{pos_raw}'")
        r.reverse_charge = _text(get("reverse_charge")).lower() in ("y", "yes", "true", "1")
        r.hsn = re.sub(r"\.0$", "", _text(get("hsn"))).replace(" ", "")
        r.description = _text(get("description"))
        r.uqc = _text(get("uqc")).upper()
        r.port_code = _text(get("port_code")).upper()
        r.shipping_bill_no = _text(get("shipping_bill_no"))
        r.cancelled = _text(get("status")).lower() in ("cancelled", "canceled", "cancel", "y", "yes")
        for f in ("invoice_date", "shipping_bill_date"):
            try:
                setattr(r, f, parse_date(get(f)))
            except ValueError as exc:
                bad(f, str(exc))
        for f in ("invoice_value", "taxable_value", "rate", "igst", "cgst", "sgst"):
            try:
                setattr(r, f, to_decimal(get(f)))
            except ValueError as exc:
                bad(f, str(exc))
        for f in ("quantity", "cess"):
            try:
                setattr(r, f, to_decimal(get(f)) or Decimal("0"))
            except ValueError as exc:
                bad(f, str(exc))
        out.append(r)
    return out, []


def read_sales_register(path: PathLike, mapping_path: Optional[PathLike] = None,
                        sheet: Optional[str] = None) -> Tuple[List[SalesRow], List[Issue]]:
    """Read and parse a sales register file."""
    headers, raw = read_table(path, sheet)
    if not headers:
        return [], [Issue("ERROR", "The file is empty")]
    return parse_rows(headers, raw, load_mapping(mapping_path))
