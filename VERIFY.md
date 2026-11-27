# Items to verify against official sources

| # | Item | Where | Why unsure | Check against |
|---|------|-------|-----------|---------------|
| 1 | Schema version `1.1` and field names | `data/einvoice_config.json`, `builder.py` | Schema may have newer minor versions | einvoice1.gst.gov.in > e-Invoice schema; Notf 60/2020-CT |
| 2 | Document number pattern `^[a-zA-Z1-9][a-zA-Z0-9/-]{0,15}$` | `doc_no_pattern` | NIC rule "must not start with 0, / or -" | NIC validations document |
| 3 | `TotInvVal` = Σ `TotItemVal` + `OthChrg` − `Discount` + `RndOffAmt` | `validator.py` | NIC may define it from AssVal + tax heads instead; equivalent unless item-level other charges are used | NIC validations |
| 4 | Round-off limit ±99.99 | `round_off_limit` | Not sure of the exact IRP limit | NIC validations |
| 5 | Tolerance ₹1 on computed amounts | `tolerance` | IRP tolerance may be per field | NIC validations |
| 6 | 30-day reporting limit for AATO ≥ ₹10 crore (from 01-Apr-2025) | `reporting_days_limit`, `reporting_limit_aato_crore` | Confirm threshold and effective date; also whether it applies to CRN/DBN | GSTN advisory (Nov 2024) |
| 7 | Export: Buyer GSTIN `URP`, PIN `999999`, Pos/Stcd `96`, `CntCode` mandatory | config, validator | Common practice per NIC FAQ | NIC FAQ |
| 8 | HSN lengths 4/6/8; services start with `99` | `hsn_lengths` | Confirm 4-digit allowed for AATO ≤ 5 Cr on e-invoice | Notf 78/2020-CT |
| 9 | IRP response shape (`Status`, `Data` as JSON string, `AckNo`, `AckDt`, `Irn`, `SignedInvoice`, `SignedQRCode`, `EwbNo`) | `response.py` | GSPs wrap responses differently | NIC API docs / your GSP |
| 10 | QR payload keys (`SellerGstin`, `BuyerGstin`, `DocNo`, `DocTyp`, `DocDt`, `TotInvVal`, `ItemCnt`, `MainHsnCode`, `Irn`, `IrnDt`) | `IRNResponse.qr_data` | From NIC documentation | NIC |
| 10a | Optional fields with no value are **omitted** (not sent as `null`), e.g. `EcmGstin`, `ExpDtls.ForCur` | `builder.drop_none` | Confirm the IRP accepts missing optional keys (it rejects some `null`s) | NIC schema / sandbox |
| 10b | Accepted input date formats DD/MM/YYYY, DD-MM-YYYY, YYYY-MM-DD, DD.MM.YYYY (output DD/MM/YYYY) | `builder.INPUT_DATE_FORMATS` | Library convenience; output format is the schema rule | Schema 1.1 |
| 11 | Rate list incl. 40% | `allowed_rates` | GST 2.0 | Notf 9/2025-CT(Rate) |
