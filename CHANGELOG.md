# Changelog

All notable changes to this project are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[SemVer](https://semver.org/).

## [Unreleased]

### Fixed
- `build_einvoice` converts string dates in DD-MM-YYYY, YYYY-MM-DD and DD.MM.YYYY
  (and DD/MM/YYYY) to DD/MM/YYYY for `DocDtls.Dt` and `ExpDtls.ShipBDt`; any other
  value raises a clear `ValueError`.
- Optional fields whose value is `None` (e.g. `EcmGstin`) are omitted from the JSON
  instead of being written as `null` (`builder.drop_none`).

## [0.1.0] - 2026-11-27

### Added
- `build_einvoice` with `Party` / `Item` (B2B, SEZWP/SEZWOP, EXPWP/EXPWOP, DEXP,
  IGST-on-intra, cess, other charges, round-off).
- `validate_einvoice`: mandatory fields, GSTIN check digit, state codes, PIN,
  document number/date, HSN, UQC, rate, item and invoice totals, export rules,
  30-day reporting warning.
- `parse_irn_response` and JWT payload decoding for signed invoice and QR.
- `einvoice-india validate|parse` CLI.
