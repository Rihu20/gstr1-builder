import json
from pathlib import Path

import pytest

from gstr1_builder import build_from_file, build_gstr1, load_mapping, parse_rows
from gstr1_builder.cli import main
from gstr1_builder.common import b2cl_threshold, gstin_error, period_bounds, resolve_pos

SAMPLE = Path(__file__).resolve().parents[1] / "examples" / "sample_sales.csv"
GSTIN = "27AAPFU0939F1ZV"
KA = "29AAPFU0939F1ZR"
HEADERS = ["Invoice No", "Invoice Date", "GSTIN", "Place of Supply", "HSN", "Taxable Value", "Rate",
           "IGST", "CGST", "SGST", "Document Type", "Invoice Value", "Invoice Type", "Export Type", "Status"]


def build_rows(rows, period="042025", **kw):
    full = [{h: r.get(h) for h in HEADERS} for r in rows]
    parsed, fi = parse_rows(HEADERS, full, load_mapping())
    return build_gstr1(parsed, GSTIN, period, file_issues=fi, **kw)


def base(**over):
    row = {"Invoice No": "A-1", "Invoice Date": "10-04-2025", "HSN": "8471", "Taxable Value": 1000, "Rate": 18,
           "Place of Supply": "27"}
    row.update(over)
    return row


@pytest.fixture(scope="module")
def sample():
    return build_from_file(SAMPLE, GSTIN, "042025")


# ------------------------------------------------------------ full sample
def test_sample_builds_without_errors(sample):
    assert sample.ok, [i.message for i in sample.errors]
    d = sample.data
    assert d["gstin"] == GSTIN and d["fp"] == "042025"
    assert set(d) >= {"b2b", "b2cl", "b2cs", "cdnr", "cdnur", "exp", "hsn", "doc_issue"}


def test_b2b_section(sample):
    b2b = {x["ctin"]: x["inv"] for x in sample.data["b2b"]}
    inv1 = b2b[KA][0]
    assert inv1["inum"] == "INV-001" and inv1["idt"] == "05-04-2025" and inv1["pos"] == "29"
    assert inv1["val"] == 12850.0 and inv1["inv_typ"] == "R" and inv1["rchrg"] == "N"
    assert [i["itm_det"]["rt"] for i in inv1["itms"]] == [18.0, 5.0]
    assert inv1["itms"][0]["itm_det"]["iamt"] == 1800.0
    local = b2b["27AABCS1234C1ZX"]
    intra = next(i for i in local if i["inum"] == "INV-002")
    assert intra["itms"][0]["itm_det"]["camt"] == 450.0 and "iamt" not in intra["itms"][0]["itm_det"]
    sez = next(i for i in local if i["inum"] == "INV-007")
    assert sez["inv_typ"] == "SEWOP" and sez["itms"][0]["itm_det"]["iamt"] == 0.0


def test_b2cl_and_b2cs(sample):
    assert sample.data["b2cl"] == [{"pos": "29", "inv": [{
        "inum": "INV-003", "idt": "07-04-2025", "val": 177000.0,
        "itms": [{"num": 1, "itm_det": {"txval": 150000.0, "rt": 18.0, "iamt": 27000.0, "csamt": 0.0}}]}]}]
    b2cs = {(r["sply_ty"], r["pos"], r["rt"]): r for r in sample.data["b2cs"]}
    assert b2cs[("INTER", "29", 18.0)]["iamt"] == 360.0
    # INV-005 (3000) minus small credit note CN-003 (500) at 5% intra
    intra = b2cs[("INTRA", "27", 5.0)]
    assert intra["txval"] == 2500.0 and intra["camt"] == 62.5


def test_notes_and_exports(sample):
    cdnr = sample.data["cdnr"][0]
    assert cdnr["ctin"] == KA and cdnr["nt"][0]["ntty"] == "C" and cdnr["nt"][0]["nt_num"] == "CN-001"
    cdnur = sample.data["cdnur"][0]
    assert cdnur["typ"] == "B2CL" and cdnur["pos"] == "29" and cdnur["val"] == 141600.0
    exp = sample.data["exp"][0]
    assert exp["exp_typ"] == "WOPAY"
    inv = exp["inv"][0]
    assert inv["sbpcode"] == "INNSA1" and inv["sbnum"] == "1234567" and inv["sbdt"] == "12-04-2025"
    assert inv["itms"][0]["iamt"] == 0.0


def test_wopay_rate_behaviour(sample):
    """Pins current behaviour pending VERIFY item 10a: WOPAY/SEZWOP keep the applicable rate, tax 0."""
    exp_item = sample.data["exp"][0]["inv"][0]["itms"][0]
    assert exp_item["rt"] == 18.0 and exp_item["iamt"] == 0.0
    sez = next(i for x in sample.data["b2b"] for i in x["inv"] if i["inum"] == "INV-007")
    assert sez["itms"][0]["itm_det"]["rt"] == 18.0 and sez["itms"][0]["itm_det"]["iamt"] == 0.0


def test_hsn_before_split_period(sample):
    rows = {(r["hsn_sc"], r["rt"]): r for r in sample.data["hsn"]["data"]}
    # 8471 @18: 10000+150000+2000+50000+40000-1000-120000 = 131000
    assert rows[("8471", 18.0)]["txval"] == 131000.0
    assert rows[("998314", 18.0)]["uqc"] == "NA" and rows[("998314", 18.0)]["qty"] == 0.0


def test_hsn_split_after_may_2025():
    rows =[base(**{"Invoice No": "A-1", "GSTIN": KA, "Place of Supply": "29", "Invoice Date": "10-05-2025"}),
            base(**{"Invoice No": "A-2", "Invoice Date": "11-05-2025"})]
    res = build_rows(rows, period="052025")
    assert res.ok
    assert set(res.data["hsn"]) == {"hsn_b2b", "hsn_b2c"}


def test_doc_summary_includes_cancelled(sample):
    det = {d["doc_num"]: d["docs"] for d in sample.data["doc_issue"]["doc_det"]}
    inv_series = {s["from"][:3]: s for s in det[1]}
    assert inv_series["INV"]["from"] == "INV-001" and inv_series["INV"]["to"] == "INV-007"
    assert inv_series["INV"]["totnum"] == 7 and inv_series["INV"]["cancel"] == 1
    assert inv_series["INV"]["net_issue"] == 6
    assert det[5][0]["totnum"] == 3


def test_summary_counts(sample):
    s = sample.summary
    assert s["b2b"]["documents"] == 3
    assert s["exp"]["documents"] == 1


# --------------------------------------------------------- validations
@pytest.mark.parametrize(
    "row,field",
    [
        (base(**{"Invoice No": "THIS-IS-WAY-TOO-LONG-1"}), "invoice_no"),
        (base(**{"Invoice No": "A 1#"}), "invoice_no"),
        (base(**{"Invoice No": ""}), "invoice_no"),
        (base(**{"Invoice Date": "05-05-2025"}), "invoice_date"),
        (base(**{"Invoice Date": "not a date"}), "invoice_date"),
        (base(**{"Rate": 17}), "rate"),
        (base(**{"Taxable Value": "abc"}), "taxable_value"),
        (base(**{"HSN": ""}), "hsn"),
        (base(**{"HSN": "84"}), "hsn"),
        (base(**{"HSN": "84AB"}), "hsn"),
        (base(**{"GSTIN": "29AAPFU0939F1ZX"}), "recipient_gstin"),
        (base(**{"GSTIN": GSTIN}), "recipient_gstin"),
        (base(**{"Place of Supply": None}), "place_of_supply"),
        (base(**{"Place of Supply": "Narnia"}), "place_of_supply"),
        (base(**{"IGST": 180}), "igst"),
        (base(**{"Place of Supply": "29", "CGST": 90, "SGST": 90}), "cgst"),
        (base(**{"CGST": 50, "SGST": 50}), "rate"),
        (base(**{"Invoice Type": "SEZ with payment"}), "invoice_type"),
        (base(**{"Document Type": "Proforma"}), "doc_type"),
    ],
)
def test_row_errors(row, field):
    res = build_rows([row])
    assert not res.ok
    assert field in {i.field for i in res.errors}, [(i.field, i.message) for i in res.errors]
    assert "b2cs" not in res.data and "b2b" not in res.data  # bad document excluded


def test_earlier_period_is_warning_only():
    res = build_rows([base(**{"Invoice Date": "15-03-2025"})])
    assert res.ok and res.warnings[0].field == "invoice_date"


def test_six_digit_hsn_rule():
    assert not build_rows([base()], aato_above_5cr=True).ok
    assert build_rows([base(HSN="847130")], aato_above_5cr=True).ok


def test_duplicate_invoice_number_detected():
    res = build_rows([base(), base(**{"Invoice Date": "12-04-2025"})])
    assert any("disagree" in i.message for i in res.errors)


def test_invoice_value_mismatch_warning():
    res = build_rows([base(**{"Invoice Value": 5000})])
    assert res.ok and any(i.field == "invoice_value" for i in res.warnings)


def test_b2cl_threshold_by_date():
    from datetime import date

    assert b2cl_threshold(date(2024, 7, 31)) == 250000
    assert b2cl_threshold(date(2024, 8, 1)) == 100000
    # 1.5 lakh inter-state B2C in July 2024 was B2CS, in Aug 2024 it is B2CL
    row = base(**{"Place of Supply": "29", "Taxable Value": 150000, "Invoice Date": "10-07-2024"})
    assert "b2cs" in build_rows([row], period="072024").data
    row["Invoice Date"] = "10-08-2024"
    assert "b2cl" in build_rows([row], period="082024").data


def test_tax_filled_when_missing():
    res = build_rows([base(**{"Place of Supply": "29"})])
    assert res.data["b2cs"][0]["iamt"] == 180.0


def test_missing_required_columns():
    parsed, fi = parse_rows(["Foo"], [{"Foo": 1}], load_mapping())
    assert parsed == [] and len(fi) == 4


def test_bad_supplier_gstin_and_period():
    with pytest.raises(ValueError):
        build_gstr1([], "27AAPFU0939F1ZX", "042025")
    with pytest.raises(ValueError):
        build_gstr1([], GSTIN, "132025")


def test_helpers():
    assert gstin_error(KA) is None
    assert resolve_pos("29-Karnataka") == "29" and resolve_pos(7.0) == "07" and resolve_pos("Delhi") == "07"
    assert resolve_pos("xx") is None
    assert period_bounds("022024")[1].day == 29


# -------------------------------------------------- mapping / excel / cli
def test_custom_mapping_json_and_yaml(tmp_path):
    csv_path = tmp_path / "s.csv"
    csv_path.write_text("Bill#,Dt,Party GSTIN,POS,HSN,Net,GST%\nB-1,10/04/2025,,27,8471,1000,18%\n", encoding="utf-8")
    mj = tmp_path / "m.json"
    mj.write_text(json.dumps({"columns": {"invoice_no": "Bill#", "invoice_date": "Dt", "taxable_value": "Net",
                                          "rate": "GST%"}}), encoding="utf-8")
    res = build_from_file(csv_path, GSTIN, "042025", mapping=mj)
    assert res.ok and res.data["b2cs"][0]["camt"] == 90.0
    my = tmp_path / "m.yaml"
    my.write_text("columns:\n  invoice_no: Bill#\n  invoice_date: Dt\n  taxable_value: Net\n  rate: GST%\n", encoding="utf-8")
    assert build_from_file(csv_path, GSTIN, "042025", mapping=my).ok
    bad = tmp_path / "bad.json"
    bad.write_text('{"columns": {"nonsense": "x"}}', encoding="utf-8")
    with pytest.raises(ValueError):
        load_mapping(bad)


def test_excel_input_with_dates(tmp_path):
    from datetime import datetime

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append([])  # blank first row is skipped
    ws.append(["Invoice No", "Invoice Date", "Place of Supply", "HSN", "Taxable Value", "Rate"])
    ws.append(["X-1", datetime(2025, 4, 3), 27, 8471.0, 1000.0, 18.0])
    p = tmp_path / "s.xlsx"
    wb.save(p)
    res = build_from_file(p, GSTIN, "042025")
    assert res.ok and res.data["hsn"]["data"][0]["hsn_sc"] == "8471"


def test_cli_success(tmp_path, capsys):
    out, rep = tmp_path / "g.json", tmp_path / "r.xlsx"
    code = main([str(SAMPLE), "--gstin", GSTIN, "--period", "042025", "--out", str(out), "--errors", str(rep)])
    assert code == 0
    assert json.loads(out.read_text())["fp"] == "042025"
    assert rep.exists()
    assert "JSON written" in capsys.readouterr().out


def test_cli_errors_block_json(tmp_path):
    from openpyxl import load_workbook

    bad = tmp_path / "bad.csv"
    bad.write_text("Invoice No,Invoice Date,Place of Supply,HSN,Taxable Value,Rate\nA-1,10-04-2025,27,8471,1000,17\n"
                   "A-2,10-04-2025,27,8471,1000,18\n", encoding="utf-8")
    out, rep = tmp_path / "g.json", tmp_path / "r.xlsx"
    assert main([str(bad), "--gstin", GSTIN, "--period", "042025", "--out", str(out), "--errors", str(rep)]) == 1
    assert not out.exists()
    ws = load_workbook(rep)["Issues"]
    assert ws["A2"].value == "ERROR" and ws["C2"].value == "A-1"
    assert main([str(bad), "--gstin", GSTIN, "--period", "042025", "--out", str(out), "--errors", str(rep), "--force"]) == 1
    assert len(json.loads(out.read_text())["b2cs"]) == 1


def test_cli_bad_usage(tmp_path):
    assert main([str(SAMPLE), "--gstin", "BAD", "--period", "042025", "--errors", str(tmp_path / "r.xlsx")]) == 2
