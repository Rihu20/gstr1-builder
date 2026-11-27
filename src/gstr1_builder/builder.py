"""Validate sales rows and build GSTR-1 JSON (B2B, B2CL, B2CS, CDNR, CDNUR, EXP, HSN, DOC)."""

from __future__ import annotations

import re
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from .common import b2cl_threshold, config, fmt_date, gstin_error, money, period_bounds, to_float
from .reader import Issue, SalesRow

ZERO = Decimal("0")


@dataclass
class Document:
    """An invoice or note assembled from one or more register rows."""

    doc_type: str
    number: str
    rows: List[SalesRow]
    section: str = ""
    inter: bool = False
    value: Decimal = ZERO
    issues: List[Issue] = field(default_factory=list)

    @property
    def first(self) -> SalesRow:
        return self.rows[0]

    @property
    def has_errors(self) -> bool:
        return any(i.severity == "ERROR" for i in self.issues) or any(
            i.severity == "ERROR" for r in self.rows for i in r.issues
        )


@dataclass
class BuildResult:
    """Output of :func:`build_gstr1`."""

    data: Dict[str, Any]
    issues: List[Issue]
    documents: List[Document]
    summary: Dict[str, Dict[str, Any]]

    @property
    def errors(self) -> List[Issue]:
        return [i for i in self.issues if i.severity == "ERROR"]

    @property
    def warnings(self) -> List[Issue]:
        return [i for i in self.issues if i.severity == "WARNING"]

    @property
    def ok(self) -> bool:
        return not self.errors


# ----------------------------------------------------------------- row checks
def _check_row(r: SalesRow, supplier_gstin: str, start, end, min_hsn: int) -> None:
    cfg = config()

    def add(sev: str, fld: str, msg: str) -> None:
        r.issues.append(Issue(sev, msg, r.row, r.invoice_no, fld))

    rule = cfg["invoice_number"]
    if not r.invoice_no:
        add("ERROR", "invoice_no", "Invoice/note number is missing")
    elif len(r.invoice_no) > rule["max_length"] or not re.match(rule["pattern"], r.invoice_no):
        add("ERROR", "invoice_no",
            f"'{r.invoice_no}' must be up to {rule['max_length']} characters using A-Z, 0-9, '-' or '/'")
    if r.invoice_date is None:
        if not any(i.field == "invoice_date" for i in r.issues):
            add("ERROR", "invoice_date", "Date is missing")
    elif r.invoice_date > end:
        add("ERROR", "invoice_date", f"Date {r.invoice_date:%d-%m-%Y} is after the return period")
    elif r.invoice_date < start:
        add("WARNING", "invoice_date", f"Date {r.invoice_date:%d-%m-%Y} is before the return period (late reporting)")
    if r.taxable_value is None:
        add("ERROR", "taxable_value", "Taxable value is missing")
    elif r.taxable_value < 0:
        add("ERROR", "taxable_value", "Taxable value is negative; report returns as a credit note")
    if r.rate is None:
        add("ERROR", "rate", "GST rate is missing")
    elif float(r.rate) not in [float(x) for x in cfg["allowed_rates"]]:
        add("ERROR", "rate", f"Rate {r.rate}% is not a valid GST rate")

    if r.recipient_gstin:
        err = gstin_error(r.recipient_gstin)
        if err:
            add("ERROR", "recipient_gstin", err)
        elif r.recipient_gstin == supplier_gstin:
            add("ERROR", "recipient_gstin", "Recipient GSTIN is the same as the supplier GSTIN")
    if r.invoice_type in ("SEWP", "SEWOP", "DE") and not r.recipient_gstin:
        add("ERROR", "invoice_type", f"Invoice type {r.invoice_type} needs a recipient GSTIN")

    if r.place_of_supply is None and not any(i.field == "place_of_supply" for i in r.issues):
        if r.recipient_gstin and not gstin_error(r.recipient_gstin):
            r.place_of_supply = r.recipient_gstin[:2]
        elif r.export_type:
            r.place_of_supply = cfg["foreign_pos"]
        else:
            add("ERROR", "place_of_supply", "Place of supply is required for unregistered customers")
    if r.place_of_supply == cfg["foreign_pos"] and not r.export_type and not r.recipient_gstin:
        r.export_type = "WPAY" if (r.igst or ZERO) > 0 else "WOPAY"
    if r.export_type and r.recipient_gstin:
        add("WARNING", "export_type", "Export row has a GSTIN; it will be reported as an export (EXP)")

    if not r.hsn:
        add("ERROR", "hsn", "HSN/SAC is missing (mandatory in Table 12)")
    elif not r.hsn.isdigit():
        add("ERROR", "hsn", f"HSN '{r.hsn}' must contain digits only")
    elif not (min_hsn <= len(r.hsn) <= 8):
        add("ERROR", "hsn", f"HSN '{r.hsn}' must have {min_hsn} to 8 digits")
    if r.hsn.startswith("99"):  # services: no quantity/UQC
        r.uqc, r.quantity = "NA", ZERO
    elif r.uqc and r.uqc not in cfg["uqc"]:
        add("WARNING", "uqc", f"UQC '{r.uqc}' is not a GST UQC; using OTH")
        r.uqc = "OTH"
    elif not r.uqc:
        r.uqc = "OTH" if r.quantity == 0 else "NOS"


def _apply_tax(r: SalesRow, supplier_state: str) -> bool:
    """Fill or verify tax amounts. Returns True if supply is inter-state."""
    cfg = config()
    inter = bool(r.export_type) or r.invoice_type in ("SEWP", "SEWOP") or (
        r.place_of_supply is not None and r.place_of_supply != supplier_state
    )
    if r.taxable_value is None or r.rate is None:
        return inter
    zero_tax = r.invoice_type == "SEWOP" or r.export_type == "WOPAY"
    rate = ZERO if zero_tax else r.rate
    exp_i = money(r.taxable_value * rate / 100) if inter else ZERO
    exp_c = ZERO if inter else money(r.taxable_value * rate / 200)
    tol = Decimal(str(cfg["tax_tolerance"]))

    def add(fld: str, msg: str) -> None:
        r.issues.append(Issue("ERROR", msg, r.row, r.invoice_no, fld))

    if r.igst is None and r.cgst is None and r.sgst is None:
        r.igst, r.cgst, r.sgst = exp_i, exp_c, exp_c
        return inter
    r.igst, r.cgst, r.sgst = r.igst or ZERO, r.cgst or ZERO, r.sgst or ZERO
    if inter and (r.cgst or r.sgst):
        add("cgst", "Inter-state supply must have IGST, not CGST/SGST")
    elif not inter and r.igst:
        add("igst", "Intra-state supply must have CGST+SGST, not IGST")
    elif abs(r.igst - exp_i) > tol or abs(r.cgst - exp_c) > tol or abs(r.sgst - exp_c) > tol:
        add("rate", f"Tax amounts do not match {r.rate}% of {r.taxable_value} "
                    f"(expected IGST {exp_i}, CGST {exp_c}, SGST {exp_c})")
    elif r.cgst != r.sgst:
        add("sgst", "CGST and SGST must be equal")
    return inter


# --------------------------------------------------------------- documents
def _group(rows: List[SalesRow]) -> List[Document]:
    docs: "OrderedDict[Tuple[str, str], Document]" = OrderedDict()
    for r in rows:
        key = (r.doc_type, r.invoice_no.upper())
        if key in docs:
            docs[key].rows.append(r)
        else:
            docs[key] = Document(r.doc_type, r.invoice_no, [r])
    for d in docs.values():
        f = d.first
        for r in d.rows[1:]:
            for attr in ("invoice_date", "recipient_gstin", "place_of_supply"):
                if getattr(r, attr) != getattr(f, attr):
                    d.issues.append(Issue("ERROR", f"Rows of {d.number} disagree on {attr} "
                                          f"(row {f.row} vs row {r.row}); duplicate invoice number?",
                                          r.row, d.number, attr))
                    break
    return list(docs.values())


def _items(doc: Document) -> List[Dict[str, Any]]:
    """One item per rate (GSTR-1 requires rate-wise items)."""
    by_rate: "OrderedDict[Decimal, Dict[str, Decimal]]" = OrderedDict()
    for r in doc.rows:
        rt = r.rate or ZERO
        agg = by_rate.setdefault(rt, defaultdict(lambda: ZERO))
        agg["txval"] += r.taxable_value or ZERO
        agg["iamt"] += r.igst or ZERO
        agg["camt"] += r.cgst or ZERO
        agg["samt"] += r.sgst or ZERO
        agg["csamt"] += r.cess
    items = []
    for n, (rt, a) in enumerate(by_rate.items(), start=1):
        det: Dict[str, Any] = {"txval": to_float(a["txval"]), "rt": float(rt)}
        if doc.inter:
            det["iamt"] = to_float(a["iamt"])
        else:
            det["camt"], det["samt"] = to_float(a["camt"]), to_float(a["samt"])
        det["csamt"] = to_float(a["csamt"])
        items.append({"num": n, "itm_det": det})
    return items


def _doc_value(doc: Document) -> Decimal:
    computed = sum(((r.taxable_value or ZERO) + (r.igst or ZERO) + (r.cgst or ZERO) + (r.sgst or ZERO) + r.cess
                    for r in doc.rows), ZERO)
    given = next((r.invoice_value for r in doc.rows if r.invoice_value is not None), None)
    if given is None:
        return money(computed)
    tol = Decimal(str(config()["invoice_value_tolerance"]))
    if abs(given - computed) > tol:
        doc.issues.append(Issue("WARNING", f"Invoice value {given} differs from taxable + tax = {money(computed)}",
                                doc.first.row, doc.number, "invoice_value"))
    return money(given)


def _is_large_inter_b2c(doc: Document) -> bool:
    """Inter-state B2C document above the B2CL threshold on its date."""
    f = doc.first
    return bool(doc.inter and f.invoice_date and doc.value > b2cl_threshold(f.invoice_date))


def _classify(doc: Document) -> str:
    f = doc.first
    if doc.doc_type == "INV":
        if f.export_type:
            return "exp"
        if f.recipient_gstin:
            return "b2b"
        return "b2cl" if _is_large_inter_b2c(doc) else "b2cs"
    if f.recipient_gstin and not f.export_type:
        return "cdnr"
    if f.export_type or _is_large_inter_b2c(doc):
        return "cdnur"
    return "b2cs"  # small B2C notes are netted into B2CS


# --------------------------------------------------------------------- main
def build_gstr1(rows: List[SalesRow], gstin: str, period: str, aato_above_5cr: bool = False,
                file_issues: Optional[List[Issue]] = None) -> BuildResult:
    """Validate rows and build the GSTR-1 JSON dict.

    Documents with errors are left out of the JSON; every issue is returned in
    ``result.issues`` so you can fix the register and re-run.

    Raises:
        ValueError: if ``gstin`` or ``period`` is invalid.
    """
    cfg = config()
    gstin = gstin.strip().upper()
    err = gstin_error(gstin)
    if err:
        raise ValueError(f"Supplier {err}")
    start, end = period_bounds(period)
    supplier_state = gstin[:2]
    min_hsn = cfg["hsn_min_digits"]["aato_above_5cr" if aato_above_5cr else "aato_up_to_5cr"]

    issues: List[Issue] = list(file_issues or [])
    for r in rows:
        _check_row(r, gstin, start, end, min_hsn)
    docs = _group(rows)
    for d in docs:
        inter_flags = {_apply_tax(r, supplier_state) for r in d.rows}
        d.inter = True in inter_flags
        d.value = _doc_value(d)
        d.section = "cancelled" if d.first.cancelled else _classify(d)
    for r in rows:
        issues.extend(r.issues)
    for d in docs:
        issues.extend(d.issues)

    good = [d for d in docs if not d.has_errors and d.section != "cancelled"]
    data: Dict[str, Any] = {"gstin": gstin, "fp": period, "version": cfg["schema_version"], "hash": "hash"}

    # B2B
    b2b: "OrderedDict[str, List[Dict[str, Any]]]" = OrderedDict()
    for d in (x for x in good if x.section == "b2b"):
        f = d.first
        b2b.setdefault(f.recipient_gstin, []).append({
            "inum": d.number, "idt": fmt_date(f.invoice_date), "val": to_float(d.value),
            "pos": f.place_of_supply, "rchrg": "Y" if f.reverse_charge else "N",
            "inv_typ": f.invoice_type, "itms": _items(d),
        })
    if b2b:
        data["b2b"] = [{"ctin": k, "inv": v} for k, v in b2b.items()]

    # B2CL
    b2cl: "OrderedDict[str, List[Dict[str, Any]]]" = OrderedDict()
    for d in (x for x in good if x.section == "b2cl"):
        f = d.first
        b2cl.setdefault(f.place_of_supply, []).append(
            {"inum": d.number, "idt": fmt_date(f.invoice_date), "val": to_float(d.value), "itms": _items(d)})
    if b2cl:
        data["b2cl"] = [{"pos": k, "inv": v} for k, v in b2cl.items()]

    # B2CS (aggregated by supply type, POS and rate; notes reduce the totals)
    b2cs: Dict[Tuple[str, str, Decimal], Dict[str, Decimal]] = OrderedDict()
    for d in (x for x in good if x.section == "b2cs"):
        sign = -1 if d.doc_type == "C" else 1
        for r in d.rows:
            key = ("INTER" if d.inter else "INTRA", r.place_of_supply or supplier_state, r.rate or ZERO)
            a = b2cs.setdefault(key, defaultdict(lambda: ZERO))
            a["txval"] += sign * (r.taxable_value or ZERO)
            a["iamt"] += sign * (r.igst or ZERO)
            a["camt"] += sign * (r.cgst or ZERO)
            a["samt"] += sign * (r.sgst or ZERO)
            a["csamt"] += sign * r.cess
    if b2cs:
        rows_out = []
        for (sply, pos, rt), a in b2cs.items():
            row: Dict[str, Any] = {"sply_ty": sply, "rt": float(rt), "typ": "OE", "pos": pos,
                                   "txval": to_float(a["txval"])}
            if sply == "INTER":
                row["iamt"] = to_float(a["iamt"])
            else:
                row["camt"], row["samt"] = to_float(a["camt"]), to_float(a["samt"])
            row["csamt"] = to_float(a["csamt"])
            rows_out.append(row)
        data["b2cs"] = rows_out

    # CDNR
    cdnr: "OrderedDict[str, List[Dict[str, Any]]]" = OrderedDict()
    for d in (x for x in good if x.section == "cdnr"):
        f = d.first
        cdnr.setdefault(f.recipient_gstin, []).append({
            "ntty": d.doc_type, "nt_num": d.number, "nt_dt": fmt_date(f.invoice_date),
            "pos": f.place_of_supply, "rchrg": "Y" if f.reverse_charge else "N",
            "inv_typ": f.invoice_type, "val": to_float(d.value), "itms": _items(d),
        })
    if cdnr:
        data["cdnr"] = [{"ctin": k, "nt": v} for k, v in cdnr.items()]

    # CDNUR
    cdnur = []
    for d in (x for x in good if x.section == "cdnur"):
        f = d.first
        typ = "B2CL" if not f.export_type else ("EXPWP" if f.export_type == "WPAY" else "EXPWOP")
        entry: Dict[str, Any] = {"typ": typ, "ntty": d.doc_type, "nt_num": d.number,
                                 "nt_dt": fmt_date(f.invoice_date), "val": to_float(d.value), "itms": _items(d)}
        if typ == "B2CL":
            entry["pos"] = f.place_of_supply
        cdnur.append(entry)
    if cdnur:
        data["cdnur"] = cdnur

    # EXP
    exp: "OrderedDict[str, List[Dict[str, Any]]]" = OrderedDict()
    for d in (x for x in good if x.section == "exp"):
        f = d.first
        inv: Dict[str, Any] = {"inum": d.number, "idt": fmt_date(f.invoice_date), "val": to_float(d.value)}
        if f.port_code:
            inv["sbpcode"] = f.port_code
        if f.shipping_bill_no:
            inv["sbnum"] = f.shipping_bill_no
        if f.shipping_bill_date:
            inv["sbdt"] = fmt_date(f.shipping_bill_date)
        inv["itms"] = [{"txval": i["itm_det"]["txval"], "rt": i["itm_det"]["rt"],
                        "iamt": i["itm_det"].get("iamt", 0.0), "csamt": i["itm_det"]["csamt"]} for i in _items(d)]
        exp.setdefault(f.export_type, []).append(inv)
    if exp:
        data["exp"] = [{"exp_typ": k, "inv": v} for k, v in exp.items()]

    # HSN summary
    hsn = _hsn_summary(good, period)
    if hsn:
        data["hsn"] = hsn

    # Document summary (includes cancelled documents)
    doc_issue = _doc_summary([d for d in docs if not d.has_errors])
    if doc_issue:
        data["doc_issue"] = {"doc_det": doc_issue}

    summary = _summary(good)
    return BuildResult(data, issues, docs, summary)


def _hsn_summary(docs: List[Document], period: str) -> Dict[str, Any]:
    split_from = config()["hsn_table_split_from_period"]
    split = (period[2:], period[:2]) >= (split_from[2:], split_from[:2])
    groups: Dict[str, "OrderedDict[Tuple[str, str, Decimal], Dict[str, Any]]"] = {"b2b": OrderedDict(), "b2c": OrderedDict()}
    for d in docs:
        sign = -1 if d.doc_type == "C" else 1
        bucket = "b2b" if d.first.recipient_gstin and not d.first.export_type else "b2c"
        for r in d.rows:
            key = (r.hsn, r.uqc, r.rate or ZERO)
            a = groups[bucket].setdefault(key, {"desc": r.description, **{k: ZERO for k in
                                                ("qty", "txval", "iamt", "camt", "samt", "csamt")}})
            a["qty"] += sign * r.quantity
            a["txval"] += sign * (r.taxable_value or ZERO)
            a["iamt"] += sign * (r.igst or ZERO)
            a["camt"] += sign * (r.cgst or ZERO)
            a["samt"] += sign * (r.sgst or ZERO)
            a["csamt"] += sign * r.cess

    def rows(g: "OrderedDict[Tuple[str, str, Decimal], Dict[str, Any]]") -> List[Dict[str, Any]]:
        out = []
        for n, ((h, uqc, rt), a) in enumerate(g.items(), start=1):
            out.append({"num": n, "hsn_sc": h, "desc": a["desc"][:30], "uqc": uqc, "qty": float(a["qty"]),
                        "rt": float(rt), "txval": to_float(a["txval"]), "iamt": to_float(a["iamt"]),
                        "camt": to_float(a["camt"]), "samt": to_float(a["samt"]), "csamt": to_float(a["csamt"])})
        return out

    if split:
        result = {}
        if groups["b2b"]:
            result["hsn_b2b"] = rows(groups["b2b"])
        if groups["b2c"]:
            result["hsn_b2c"] = rows(groups["b2c"])
        return result
    merged: "OrderedDict[Tuple[str, str, Decimal], Dict[str, Any]]" = OrderedDict()
    for g in (groups["b2b"], groups["b2c"]):
        for k, a in g.items():
            if k in merged:
                for f in ("qty", "txval", "iamt", "camt", "samt", "csamt"):
                    merged[k][f] += a[f]
            else:
                merged[k] = dict(a)
    return {"data": rows(merged)} if merged else {}


def _split_series(number: str) -> Tuple[str, int]:
    m = re.match(r"^(.*?)(\d+)$", number)
    return (m.group(1), int(m.group(2))) if m else (number, 0)


def _doc_summary(docs: List[Document]) -> List[Dict[str, Any]]:
    codes = config()["doc_summary_codes"]
    result = []
    for doc_type in ("INV", "D", "C"):
        series: "OrderedDict[str, List[Document]]" = OrderedDict()
        for d in docs:
            if d.doc_type == doc_type:
                series.setdefault(_split_series(d.number)[0], []).append(d)
        entries = []
        for n, (_, items) in enumerate(series.items(), start=1):
            items = sorted(items, key=lambda x: _split_series(x.number)[1])
            cancel = sum(1 for d in items if d.first.cancelled)
            entries.append({"num": n, "from": items[0].number, "to": items[-1].number,
                            "totnum": len(items), "cancel": cancel, "net_issue": len(items) - cancel})
        if entries:
            result.append({"doc_num": codes[doc_type], "docs": entries})
    return result


def _summary(docs: List[Document]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for d in docs:
        s = out.setdefault(d.section, {"documents": 0, "taxable_value": ZERO, "tax": ZERO})
        sign = -1 if d.doc_type == "C" and d.section == "b2cs" else 1
        s["documents"] += 1
        for r in d.rows:
            s["taxable_value"] += sign * (r.taxable_value or ZERO)
            s["tax"] += sign * ((r.igst or ZERO) + (r.cgst or ZERO) + (r.sgst or ZERO) + r.cess)
    return out
