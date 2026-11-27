# Changelog

All notable changes to this project are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[SemVer](https://semver.org/).

## [Unreleased]

### Documentation
- VERIFY.md: confirm in the GST Offline Tool whether export WOPAY (and SEZWOP) rows
  should carry the applicable rate or 0 in `rt`. Current behaviour (applicable rate,
  tax 0) is pinned by a test so any change is deliberate.

## [0.1.0] - 2026-11-27

### Added
- Sales register reader (CSV/Excel) with configurable column mapping (JSON/YAML).
- GSTR-1 sections: B2B, B2CL, B2CS, CDNR, CDNUR, EXP, HSN (with B2B/B2C split
  from May 2025), document summary.
- Validations with ERROR/WARNING severity and Excel error report.
- `gstr1-builder` CLI.
- Config file with B2CL thresholds (date-wise), HSN digit rules, rate list, UQC list.
