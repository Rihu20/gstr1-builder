# Items to verify against official sources

Test every generated JSON in the official GSTN Offline Tool before relying on it.

| # | Item | Where | Why unsure | Check against |
|---|------|-------|-----------|---------------|
| 1 | JSON `version` value (`GST3.2`) | `data/gstr1_config.json` → `schema_version` | GSTN updates the offline tool version often | Latest GSTR-1 offline tool / JSON schema on gst.gov.in |
| 2 | B2CL threshold ₹2.5 lakh → ₹1 lakh from 01-Aug-2024 | `b2cl_threshold` | Confirm notification number and effective date | Notification 12/2024-CT dated 10-Jul-2024 |
| 3 | HSN table split into `hsn_b2b` / `hsn_b2c` and its JSON keys; effective period `052025` | `hsn_table_split_from_period`, `builder._hsn_summary` | Key names are my best understanding of the Phase-III change | GSTN advisory on Table 12 (2025) and latest schema |
| 4 | HSN digits: 4 (AATO ≤ ₹5 Cr) / 6 (> ₹5 Cr); max 8 | `hsn_min_digits` | Phase-III made these hard validations; confirm B2C rules for small taxpayers | Notf 78/2020-CT; GSTN advisories |
| 5 | Credit notes to unregistered persons below the B2CL limit are netted into B2CS (may give negative B2CS rows) | `builder._classify` | Confirm portal accepts negative B2CS `txval` | GSTR-1 FAQ |
| 6 | CDNUR `typ` values `B2CL`, `EXPWP`, `EXPWOP`; `pos` only for B2CL | `builder` | Confirm field rules | Schema |
| 7 | Doc summary codes 1 (invoices), 4 (debit notes), 5 (credit notes) | `doc_summary_codes` | Confirm numbering | GSTR-1 Table 13 schema |
| 8 | Invoice number rule: ≤16 chars, `A-Z a-z 0-9 - /` | `invoice_number` | Rule 46(b) | CGST Rules |
| 9 | Rate list (incl. 40% from 22-Sep-2025) | `allowed_rates` | GST 2.0 changes | Notf 9/2025-CT(Rate) |
| 10 | UQC list | `uqc` | GSTN may add codes | GST portal UQC master |
| 10a | **Export WOPAY (under LUT) rows: should `rt` carry the applicable rate (e.g. 18) or 0?** Currently the applicable rate from the register is written to `exp[].inv[].itms[].rt` with `iamt` 0 (same for SEZWOP in B2B) | `builder.py` (`_items`, EXP section); pinned by `test_wopay_rate_behaviour` | Offline Tool / portal behaviour not confirmed | **Open the generated JSON in the GST Offline Tool** and check whether it accepts / expects the rate or 0 for WOPAY and SEZWOP |
| 11 | Inter-state SEZ supply within same state and DE (deemed export) tax treatment | `builder._apply_tax` | DE is treated as normal (IGST if inter, CGST+SGST if intra) | IGST Act Sec 7(5), Notf 48/2017-CT |
