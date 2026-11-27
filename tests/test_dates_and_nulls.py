import json
from datetime import date, datetime

import pytest

from einvoice_india import Item, Party, build_einvoice, validate_einvoice
from einvoice_india.builder import drop_none

SELLER = Party("29AABCT1332L1ZA", "Acme Technologies Pvt Ltd", "12 MG Road", "Bengaluru", 560001)
BUYER = Party("27AAACR5055K1Z7", "Rao Retail Ltd", "1 Link Road", "Mumbai", 400001)
ITEMS = [Item("Laptop", "8471", qty=1, unit_price=1000, gst_rate=18)]


def build(doc_date, **kw):
    return build_einvoice("INV/9", doc_date, SELLER, BUYER, ITEMS, **kw)


@pytest.mark.parametrize("value", ["15/04/2025", "15-04-2025", "2025-04-15", "15.04.2025", " 15-04-2025 ",
                                   date(2025, 4, 15), datetime(2025, 4, 15, 10, 30)])
def test_accepted_date_formats(value):
    assert build(value)["DocDtls"]["Dt"] == "15/04/2025"


@pytest.mark.parametrize("bad", ["2025/04/15", "15-Apr-2025", "15/13/2025", "", "yesterday", "20250415"])
def test_bad_dates_raise_clear_error(bad):
    with pytest.raises(ValueError) as e:
        build(bad)
    msg = str(e.value)
    assert "doc_date" in msg and "DD/MM/YYYY" in msg and "YYYY-MM-DD" in msg


def test_export_shipping_bill_date_normalised():
    foreign = Party("URP", "US Buyer", "1 Main St", "New York", 999999)
    inv = build_einvoice("E-1", "2025-04-10", SELLER, foreign, ITEMS, sup_type="EXPWOP",
                         export={"ShipBNo": "1", "ShipBDt": "2025-04-11", "Port": "INBLR4", "CntCode": "US",
                                 "ForCur": None})
    assert inv["ExpDtls"]["ShipBDt"] == "11/04/2025" and "ForCur" not in inv["ExpDtls"]


def test_none_fields_omitted():
    inv = build("15/04/2025")
    assert "EcmGstin" not in inv["TranDtls"]
    assert "null" not in json.dumps(inv)
    with_ecm = build("15/04/2025", ecom_gstin="29AAPFU0939F1ZR")
    assert with_ecm["TranDtls"]["EcmGstin"] == "29AAPFU0939F1ZR"


def test_built_invoice_still_valid():
    errs = [e for e in validate_einvoice(build("2025-04-15"), today=date(2025, 4, 20)) if e.severity == "ERROR"]
    assert errs == []


def test_drop_none_recursive():
    assert drop_none({"a": None, "b": {"c": None, "d": 1}, "e": [{"f": None, "g": 0}], "h": ""}) == \
        {"b": {"d": 1}, "e": [{"g": 0}], "h": ""}
