"""gstr1-builder: turn a sales register (Excel/CSV) into GST portal GSTR-1 JSON."""

__version__ = "0.1.0"

from .builder import BuildResult, Document, build_gstr1
from .reader import Issue, SalesRow, load_mapping, parse_rows, read_sales_register
from .report import write_error_report


def build_from_file(path, gstin, period, mapping=None, sheet=None, aato_above_5cr=False):
    """One-call helper: read the register file and build GSTR-1. Returns :class:`BuildResult`."""
    rows, file_issues = read_sales_register(path, mapping, sheet)
    return build_gstr1(rows, gstin, period, aato_above_5cr, file_issues)


__all__ = [
    "__version__",
    "BuildResult",
    "Document",
    "Issue",
    "SalesRow",
    "build_from_file",
    "build_gstr1",
    "load_mapping",
    "parse_rows",
    "read_sales_register",
    "write_error_report",
]
