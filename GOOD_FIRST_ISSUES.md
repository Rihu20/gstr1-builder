# Good First Issues

1. **E-commerce supplies (ECO)** — support an "E-commerce GSTIN" column: B2CS
   `typ: "E"` with `etin`, and the newer Table 14/15 sections.

2. **Amendment sections** — B2BA / CDNRA / B2CSA from columns "Original Invoice
   No" and "Original Invoice Date".

3. **Nil / exempt / non-GST (Table 8)** — build the `nil` section from rows
   marked exempt / nil-rated / non-GST, split inter/intra and registered/unregistered.

4. **Advances (Tables 11A/11B)** — `at` and `txpd` sections from an advances sheet.

5. **Tally / Busy mapping presets** — ship `mappings/tally_prime.json` and
   `mappings/busy.json` for their default sales register exports, with a test each.
