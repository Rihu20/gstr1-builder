"""``gstr1-builder sales.xlsx --gstin <gstin> --period MMYYYY``"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .builder import build_gstr1
from .reader import read_sales_register
from .report import write_error_report


def main(argv: Optional[List[str]] = None) -> int:
    """Exit codes: 0 = JSON written, 1 = validation errors (no JSON unless --force), 2 = bad usage."""
    p = argparse.ArgumentParser(prog="gstr1-builder", description="Build GSTR-1 JSON from a sales register.")
    p.add_argument("file", help="Sales register (.xlsx or .csv)")
    p.add_argument("--gstin", required=True, help="Supplier GSTIN")
    p.add_argument("--period", required=True, help="Return period MMYYYY, e.g. 042025")
    p.add_argument("--mapping", help="Column-mapping JSON/YAML file")
    p.add_argument("--sheet", help="Excel sheet name")
    p.add_argument("--out", help="Output JSON path (default: GSTR1_<gstin>_<period>.json)")
    p.add_argument("--errors", help="Error report .xlsx (default: GSTR1_<gstin>_<period>_report.xlsx)")
    p.add_argument("--aato-above-5cr", action="store_true", help="Require 6-digit HSN (turnover > Rs 5 crore)")
    p.add_argument("--force", action="store_true", help="Write JSON even if some documents have errors")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = p.parse_args(argv)

    try:
        rows, file_issues = read_sales_register(args.file, args.mapping, args.sheet)
        result = build_gstr1(rows, args.gstin, args.period, args.aato_above_5cr, file_issues)
    except (ValueError, FileNotFoundError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    gstin = args.gstin.strip().upper()
    stem = f"GSTR1_{gstin}_{args.period}"
    report = Path(args.errors or f"{stem}_report.xlsx")
    write_error_report(result, report)

    print(f"Read {len(rows)} rows -> {len(result.documents)} documents")
    for sec, vals in result.summary.items():
        print(f"  {sec.upper():6} {vals['documents']:5} docs  taxable {vals['taxable_value']:>14}  tax {vals['tax']:>12}")
    print(f"{len(result.errors)} error(s), {len(result.warnings)} warning(s). Report: {report}")
    for issue in result.errors[:10]:
        print(f"  row {issue.row}: {issue.invoice_no} {issue.field}: {issue.message}")

    if result.errors and not args.force:
        print("JSON not written because of errors (fix them or use --force to skip those documents).")
        return 1
    out = Path(args.out or f"{stem}.json")
    out.write_text(json.dumps(result.data, indent=2), encoding="utf-8")
    print(f"GSTR-1 JSON written to {out}")
    return 0 if not result.errors else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
