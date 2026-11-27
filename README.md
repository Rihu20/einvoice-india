# einvoice-india

> Build and validate Indian GST **e-invoice (IRN) JSON offline** against schema 1.1 — mandatory fields, GSTINs, HSN, state codes, tax maths and totals — with errors a human can read, then parse the IRP's signed response (IRN, Ack No/Date, QR). **No portal or API calls.**

[![CI](https://github.com/Rihu20/einvoice-india/actions/workflows/ci.yml/badge.svg)](https://github.com/Rihu20/einvoice-india/actions)
![Python](https://img.shields.io/badge/python-3.9%2B-blue) ![License: MIT](https://img.shields.io/badge/license-MIT-green)

Catch rejections *before* you hit the IRP: wrong check digit, IGST on an
intra-state sale, `TotItemVal` not adding up, HSN of the wrong length, a
service code with `IsServc = N`, a document number starting with `0`, a missing
country code on an export, and many more.

## Install

```bash
pip install einvoice-india
```

## Usage

### 1. Build an e-invoice

```python
from einvoice_india import Party, Item, build_einvoice

seller = Party("29AABCT1332L1ZA", "Acme Technologies Pvt Ltd", "12 MG Road", "Bengaluru", 560001)
buyer = Party("27AAACR5055K1Z7", "Rao Retail Ltd", "1 Link Road", "Mumbai", 400001)
inv = build_einvoice("INV/001", "15/04/2025", seller, buyer, [
    Item("Laptop", "84713010", qty=2, unit_price=50000, gst_rate=18, discount=1000),
    Item("Installation", "998713", unit_price=2000, gst_rate=18),     # IsServc = Y automatically
])
inv["ValDtls"]   # {'AssVal': 101000.0, 'IgstVal': 18180.0, ..., 'TotInvVal': 119180.0}
```

Dates may be given as `date` objects or as `"15/04/2025"`, `"15-04-2025"`,
`"2025-04-15"` or `"15.04.2025"`; they are always written as DD/MM/YYYY. Anything
else raises a `ValueError` naming the accepted formats. Optional fields that are
`None` (such as `EcmGstin`) are left out of the JSON instead of being written as `null`.

### 2. Validate any e-invoice JSON (yours or from your ERP)

```python
from einvoice_india import validate_einvoice

for problem in validate_einvoice(inv):
    print(problem)
# ItemList[0].IgstAmt: expected 17820.00 (18% of 99000.00), found 1782
# DocDtls.No: '0INV1' must be 1-16 characters ... and must not start with 0, '/' or '-'
```

### 3. Exports and SEZ

```python
foreign = Party("URP", "US Buyer Inc", "1 Main St", "New York", 999999)
exp = build_einvoice("EXP-1", "10/04/2025", seller, foreign,
                     [Item("Software", "997331", unit_price=100000, gst_rate=18)],
                     sup_type="EXPWOP",
                     export={"ShipBNo": "1234567", "ShipBDt": "11/04/2025", "Port": "INBLR4",
                             "CntCode": "US", "ForCur": "USD", "RefClm": "N"})
sez = build_einvoice("S-1", "10/04/2025", seller, buyer, [...], sup_type="SEZWP")
```

### 4. 30-day reporting warning (AATO ≥ ₹10 crore)

```python
validate_einvoice(inv, aato_crore=12)   # WARNING if the invoice date is > 30 days old
```

### 5. Parse the signed IRP response

```python
from einvoice_india import parse_irn_response

res = parse_irn_response(open("irp_response.json").read())
res.irn, res.ack_no, res.ack_date
res.qr_data          # {'SellerGstin': ..., 'DocNo': ..., 'TotInvVal': ..., 'Irn': ...}
res.invoice_data     # the signed invoice payload
```

Errors from the IRP (`Status: 0`) raise `EInvoiceResponseError` with the
`ErrorCode`/`ErrorMessage` list in `.errors`.

### 6. Command line

```bash
einvoice-india validate invoice.json bulk_invoices.json
einvoice-india parse irp_response.json
```

> JWT signatures are **decoded, not verified**. Verify them with the IRP public
> key before trusting a QR code from an outside source.

## Data

Schema version, supply types, rate list, tolerances, document-number pattern,
UQC list and the 30-day rule live in `src/einvoice_india/data/einvoice_config.json`
(with sources and `last_verified`). See [VERIFY.md](VERIFY.md).

## हिंदी सारांश

`einvoice-india` ई-इनवॉइस (IRN) JSON को बिना पोर्टल के, ऑफ़लाइन बनाता और जाँचता है —
ज़रूरी फ़ील्ड, GSTIN, HSN, राज्य कोड, टैक्स और टोटल की गणना। हर गलती आसान भाषा में
बताता है (जैसे "ItemList[0].IgstAmt: expected 17820.00")। IRP से मिले जवाब से IRN,
Ack No/Date और QR कोड का डेटा भी निकालता है।

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and [GOOD_FIRST_ISSUES.md](GOOD_FIRST_ISSUES.md).
Please add a test for every new validation rule, quoting the NIC rule number.

## License

MIT © Himanshu Dhyani
