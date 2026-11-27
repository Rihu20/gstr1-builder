# gstr1-builder

> Turn your sales register (Excel/CSV from Tally, Busy, Zoho or any ERP) into **GST portal GSTR-1 JSON** in one command, with a readable Excel error report for anything the portal would reject.

[![CI](https://github.com/Rihu20/gstr1-builder/actions/workflows/ci.yml/badge.svg)](https://github.com/Rihu20/gstr1-builder/actions)
![Python](https://img.shields.io/badge/python-3.9%2B-blue) ![License: MIT](https://img.shields.io/badge/license-MIT-green)

**Sections:** B2B (incl. SEZ / deemed export / reverse charge), B2CL, B2CS,
CDNR, CDNUR, EXP (WPAY / WOPAY with shipping bill), HSN summary (split into
B2B/B2C from May 2025), and Document summary (with cancelled documents).

**Validations:** supplier/recipient GSTIN check digit, period, invoice number
rules (16 chars, `A-Z 0-9 - /`), duplicate numbers, GST rate list, IGST vs
CGST/SGST against place of supply, tax amount tolerance, invoice value vs line
totals, HSN digits (4 or 6), UQC, SEZ needs GSTIN, and more.

## Install

```bash
pip install gstr1-builder
pip install "gstr1-builder[yaml]"   # if you want YAML mapping files
```

## Usage

### 1. Command line

```bash
gstr1-builder sales.xlsx --gstin 27AAPFU0939F1ZV --period 042025
# -> GSTR1_27AAPFU0939F1ZV_042025.json  and  GSTR1_27AAPFU0939F1ZV_042025_report.xlsx
```

If any document has errors, the JSON is **not** written (exit code 1). Fix the
rows listed in the report, or add `--force` to write JSON without the bad documents.

### 2. Your own column names

```json
{"columns": {"invoice_no": "Bill#", "invoice_date": "Dt", "taxable_value": "Net", "rate": ["GST%", "Tax Rate"]}}
```

```bash
gstr1-builder register.csv --gstin 27AAPFU0939F1ZV --period 042025 --mapping my_columns.json
```

All fields and their default header names are in
[`src/gstr1_builder/data/default_mapping.json`](src/gstr1_builder/data/default_mapping.json).

### 3. Turnover above ₹5 crore (6-digit HSN)

```bash
gstr1-builder sales.xlsx --gstin 27AAPFU0939F1ZV --period 052025 --aato-above-5cr
```

### 4. From Python

```python
from gstr1_builder import build_from_file, write_error_report
import json

result = build_from_file("sales.xlsx", gstin="27AAPFU0939F1ZV", period="042025")
print(result.summary)               # documents / taxable value / tax per section
for issue in result.errors:
    print(issue.row, issue.invoice_no, issue.field, issue.message)
write_error_report(result, "report.xlsx")
if result.ok:
    json.dump(result.data, open("gstr1.json", "w"), indent=2)
```

### 5. Build from rows you already have (e.g. from a database)

```python
from gstr1_builder import parse_rows, load_mapping, build_gstr1

headers = ["Invoice No", "Invoice Date", "GSTIN", "Place of Supply", "HSN", "Taxable Value", "Rate"]
rows = [{"Invoice No": "A-1", "Invoice Date": "10-04-2025", "GSTIN": "29AAPFU0939F1ZR",
         "Place of Supply": "29", "HSN": "8471", "Taxable Value": 1000, "Rate": 18}]
parsed, file_issues = parse_rows(headers, rows, load_mapping())
result = build_gstr1(parsed, "27AAPFU0939F1ZV", "042025", file_issues=file_issues)
result.data["b2b"][0]["inv"][0]["itms"]   # [{'num': 1, 'itm_det': {'txval': 1000.0, 'rt': 18.0, 'iamt': 180.0, 'csamt': 0.0}}]
```

### 6. Try it with the sample file

```bash
gstr1-builder examples/sample_sales.csv --gstin 27AAPFU0939F1ZV --period 042025
```

## How rows are classified

| Row | Section |
|-----|---------|
| Invoice with recipient GSTIN | B2B (`inv_typ` R / SEWP / SEWOP / DE) |
| Invoice, no GSTIN, inter-state, value > B2CL limit (₹1 lakh from 1-Aug-2024, ₹2.5 lakh before) | B2CL |
| Other invoices without GSTIN | B2CS (aggregated by supply type, POS, rate) |
| Export type WPAY/WOPAY or POS 96 | EXP |
| Credit/debit note with GSTIN | CDNR |
| Note without GSTIN, export or large inter-state | CDNUR |
| Other notes without GSTIN | netted into B2CS |
| Status "Cancelled" | only in Document summary |

One register row = one invoice line. Rows with the same document type + number
form one document; items are combined rate-wise. Tax columns may be blank — they
are then computed from the rate and place of supply.

> ⚠️ Always open the JSON in the official GST Offline Tool before uploading, and
> check the items in [VERIFY.md](VERIFY.md). The schema version is in
> `data/gstr1_config.json`.

## हिंदी सारांश

`gstr1-builder` आपके सेल्स रजिस्टर (Excel/CSV) से GST पोर्टल पर अपलोड होने वाली
GSTR-1 JSON फ़ाइल बनाता है — B2B, B2CL, B2CS, क्रेडिट/डेबिट नोट (CDNR/CDNUR),
एक्सपोर्ट, HSN सारांश और डॉक्यूमेंट सारांश सहित। गलत GSTIN, गलत टैक्स, गलत HSN
जैसी गलतियों की Excel रिपोर्ट भी देता है। कमांड:
`gstr1-builder sales.xlsx --gstin <gstin> --period MMYYYY`।

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and [GOOD_FIRST_ISSUES.md](GOOD_FIRST_ISSUES.md).
Please use **dummy GSTINs** in tests and sample files.

## License

MIT © Himanshu Dhyani
