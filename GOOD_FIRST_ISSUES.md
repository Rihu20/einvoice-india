# Good First Issues

1. **Dispatch / Ship-to details** — add optional `DispDtls` and `ShipDtls` to
   `build_einvoice` and validate their PIN/state code.

2. **QR code image** — `qr_png(response, path)` using the optional `qrcode`
   package (extra `[qr]`), lazily imported.

3. **E-way bill part (`EwbDtls`)** — validate transporter GSTIN, distance
   (0–4000 km), vehicle number format and transport mode.

4. **Credit note checks** — for `CRN`/`DBN`, validate `RefDtls.PrecDocDtls`
   (original invoice number and date).

5. **JSON Schema export** — generate a JSON-Schema (draft 2020-12) file from
   the rules so other languages can reuse the validation.
