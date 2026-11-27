"""Write the validation / summary report to Excel."""

from __future__ import annotations

from pathlib import Path
from typing import Union

from .builder import BuildResult


def write_error_report(result: BuildResult, path: Union[str, Path]) -> Path:
    """Excel workbook with sheets: Issues (errors first), Summary, Documents."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Issues"
    ws.append(["Severity", "Row", "Invoice/Note No", "Field", "Message"])
    for c in ws[1]:
        c.font = Font(bold=True)
    red, amber = PatternFill("solid", fgColor="FFC7CE"), PatternFill("solid", fgColor="FFEB9C")
    ordered = sorted(result.issues, key=lambda i: (i.severity != "ERROR", i.row or 0))
    for i in ordered:
        ws.append([i.severity, i.row, i.invoice_no, i.field, i.message])
        for c in ws[ws.max_row]:
            c.fill = red if i.severity == "ERROR" else amber
    if not ordered:
        ws.append(["OK", None, None, None, "No issues found"])
    for col, width in zip("ABCDE", (10, 8, 18, 18, 90)):
        ws.column_dimensions[col].width = width

    s = wb.create_sheet("Summary")
    s.append(["Section", "Documents", "Taxable value", "Tax"])
    for c in s[1]:
        c.font = Font(bold=True)
    for sec, vals in result.summary.items():
        s.append([sec.upper(), vals["documents"], float(vals["taxable_value"]), float(vals["tax"])])
    s.append([])
    s.append(["Errors", len(result.errors)])
    s.append(["Warnings", len(result.warnings)])

    d = wb.create_sheet("Documents")
    d.append(["Type", "Number", "Date", "GSTIN", "POS", "Section", "Value", "Has errors"])
    for c in d[1]:
        c.font = Font(bold=True)
    for doc in result.documents:
        f = doc.first
        d.append([doc.doc_type, doc.number, f.invoice_date, f.recipient_gstin, f.place_of_supply,
                  doc.section.upper(), float(doc.value), "YES" if doc.has_errors else ""])
    out = Path(path)
    wb.save(out)
    return out
