import base64
import copy
import json
from datetime import date

import pytest

from einvoice_india import (
    EInvoiceResponseError,
    Item,
    Party,
    build_einvoice,
    decode_jwt_payload,
    is_valid,
    parse_irn_response,
    validate_einvoice,
)
from einvoice_india.cli import main

TODAY = date(2025, 4, 20)
SELLER = Party("29AABCT1332L1ZA", "Acme Technologies Pvt Ltd", "12 MG Road", "Bengaluru", 560001, phone="9999999999")
BUYER_MH = Party("27AAACR5055K1Z7", "Rao Retail Ltd", "1 Link Road", "Mumbai", 400001)
BUYER_KA = Party("29AAPFU0939F1ZR", "Karnataka Traders", "5 Residency Rd", "Bengaluru", 560025)
FOREIGN = Party("URP", "US Buyer Inc", "1 Main St", "New York", 999999)


def inter():
    return build_einvoice("INV/001", "15/04/2025", SELLER, BUYER_MH, [
        Item("Laptop", "84713010", qty=2, unit_price=50000, gst_rate=18, discount=1000),
        Item("Installation", "998713", qty=1, unit_price=2000, gst_rate=18),
    ])


def errors_for(inv, **kw):
    return {e.path: e.message for e in validate_einvoice(inv, today=TODAY, **kw) if e.severity == "ERROR"}


# ---------------------------------------------------------------- build
def test_build_inter_state():
    inv = inter()
    assert inv["Version"] == "1.1" and inv["TranDtls"]["SupTyp"] == "B2B"
    assert inv["BuyerDtls"]["Pos"] == "27" and inv["SellerDtls"]["Stcd"] == "29"
    it = inv["ItemList"][0]
    assert it["TotAmt"] == 100000.0 and it["AssAmt"] == 99000.0 and it["IgstAmt"] == 17820.0
    assert inv["ItemList"][1]["IsServc"] == "Y" and "Unit" not in inv["ItemList"][1]
    assert inv["ValDtls"]["IgstVal"] == 18180.0 and inv["ValDtls"]["TotInvVal"] == 119180.0
    assert errors_for(inv) == {}


def test_build_intra_state_with_round_off():
    inv = build_einvoice("A-7", date(2025, 4, 10), SELLER, BUYER_KA,
                         [Item("Pens", "96081019", qty=3, unit_price="33.33", gst_rate=18, unit="pcs")])
    it = inv["ItemList"][0]
    assert it["CgstAmt"] == it["SgstAmt"] == 9.0 and it["IgstAmt"] == 0.0 and it["Unit"] == "PCS"
    assert inv["ValDtls"]["RndOffAmt"] == 0.01 and inv["ValDtls"]["TotInvVal"] == 118.0
    assert errors_for(inv) == {}


def test_build_igst_on_intra_and_cess():
    inv = build_einvoice("A-8", "10/04/2025", SELLER, BUYER_KA,
                         [Item("Car", "87032291", qty=1, unit_price=500000, gst_rate=28, cess_rate=15)],
                         igst_on_intra=True)
    assert inv["ItemList"][0]["IgstAmt"] == 140000.0 and inv["ItemList"][0]["CesAmt"] == 75000.0
    assert errors_for(inv) == {}


def test_build_export_without_payment():
    inv = build_einvoice("EXP-1", "10/04/2025", SELLER, FOREIGN,
                         [Item("Software", "997331", qty=1, unit_price=100000, gst_rate=18)],
                         sup_type="EXPWOP",
                         export={"ShipBNo": "1234567", "ShipBDt": "11/04/2025", "Port": "INBLR4", "CntCode": "US",
                                 "ForCur": "USD", "RefClm": "N"})
    assert inv["BuyerDtls"]["Pos"] == "96" and inv["BuyerDtls"]["Stcd"] == "96"
    assert inv["ValDtls"]["IgstVal"] == 0.0 and inv["ValDtls"]["TotInvVal"] == 100000.0
    assert errors_for(inv) == {}


def test_build_sez_with_payment_same_state():
    inv = build_einvoice("S-1", "10/04/2025", SELLER, BUYER_KA,
                         [Item("Laptop", "8471", qty=1, unit_price=1000, gst_rate=18)], sup_type="SEZWP")
    assert inv["ItemList"][0]["IgstAmt"] == 180.0
    assert errors_for(inv) == {}


def test_item_other_charges_in_total():
    inv = build_einvoice("O-1", "10/04/2025", SELLER, BUYER_MH,
                         [Item("Box", "4819", qty=1, unit_price=100, gst_rate=18, other_charges=10)], round_off=False)
    assert inv["ItemList"][0]["TotItemVal"] == 128.0 and inv["ValDtls"]["TotInvVal"] == 128.0
    assert errors_for(inv) == {}


# ------------------------------------------------------------ validate
def mutate(path, value, base=None):
    inv = copy.deepcopy(base or inter())
    node = inv
    keys = path.split(".")
    for k in keys[:-1]:
        node = node[int(k)] if k.isdigit() else node[k]
    last = keys[-1]
    if value is KeyError:
        del node[last]
    else:
        node[int(last) if last.isdigit() else last] = value
    return inv


@pytest.mark.parametrize(
    "path,value,err_path",
    [
        ("Version", "1.0", "Version"),
        ("TranDtls.SupTyp", "B2C", "TranDtls.SupTyp"),
        ("TranDtls.TaxSch", "VAT", "TranDtls.TaxSch"),
        ("DocDtls.Typ", "BILL", "DocDtls.Typ"),
        ("DocDtls.No", "0INV1", "DocDtls.No"),
        ("DocDtls.No", "INV/2025/000000001", "DocDtls.No"),
        ("DocDtls.Dt", "2025-04-15", "DocDtls.Dt"),
        ("DocDtls.Dt", "15/05/2025", "DocDtls.Dt"),
        ("SellerDtls.Gstin", "29AABCT1332L1ZB", "SellerDtls.Gstin"),
        ("SellerDtls.Stcd", "27", "SellerDtls.Stcd"),
        ("BuyerDtls.Gstin", "29AABCT1332L1ZA", "BuyerDtls.Gstin"),
        ("BuyerDtls.Pin", 40001, "BuyerDtls.Pin"),
        ("BuyerDtls.Pos", "55", "BuyerDtls.Pos"),
        ("ItemList.0.HsnCd", "847", "ItemList[0].HsnCd"),
        ("ItemList.0.IsServc", "Y", "ItemList[0].IsServc"),
        ("ItemList.1.IsServc", "N", "ItemList[1].IsServc"),
        ("ItemList.0.GstRt", 17, "ItemList[0].GstRt"),
        ("ItemList.0.Unit", "XYZ", "ItemList[0].Unit"),
        ("ItemList.0.TotAmt", 90000, "ItemList[0].TotAmt"),
        ("ItemList.0.IgstAmt", 1782, "ItemList[0].IgstAmt"),
        ("ItemList.0.CgstAmt", 8910, "ItemList[0].CgstAmt"),
        ("ItemList.0.TotItemVal", 1, "ItemList[0].TotItemVal"),
        ("ItemList.1.SlNo", "1", "ItemList[1].SlNo"),
        ("ValDtls.AssVal", 1, "ValDtls.AssVal"),
        ("ValDtls.IgstVal", 1, "ValDtls.IgstVal"),
        ("ValDtls.TotInvVal", 1, "ValDtls.TotInvVal"),
        ("ValDtls.RndOffAmt", 150, "ValDtls.RndOffAmt"),
        ("BuyerDtls.LglNm", "", "BuyerDtls.LglNm"),
        ("ItemList.0.HsnCd", KeyError, "ItemList[0].HsnCd"),
    ],
)
def test_single_field_errors(path, value, err_path):
    errs = errors_for(mutate(path, value))
    assert err_path in errs, errs


def test_readable_messages():
    errs = errors_for(mutate("ItemList.0.IgstAmt", 1782))
    assert errs["ItemList[0].IgstAmt"] == "expected 17820.00 (18% of 99000.00), found 1782"
    intra = errors_for(mutate("ItemList.0.CgstAmt", 8910))
    assert "not applicable" in intra["ItemList[0].CgstAmt"]


def test_missing_sections_short_circuit():
    errs = validate_einvoice({"Version": "1.1"}, today=TODAY)
    paths = {e.path for e in errs}
    assert {"TranDtls", "DocDtls", "ItemList", "ValDtls"} <= paths
    assert validate_einvoice([], today=TODAY)[0].path == "$"


def test_export_rules():
    base = build_einvoice("EXP-1", "10/04/2025", SELLER, FOREIGN,
                          [Item("Software", "997331", qty=1, unit_price=100, gst_rate=18)], sup_type="EXPWP")
    errs = errors_for(base)
    assert "ExpDtls.CntCode" in errs
    assert "BuyerDtls.Gstin" in errors_for(mutate("BuyerDtls.Gstin", "27AAACR5055K1Z7", base))
    assert "BuyerDtls.Pin" in errors_for(mutate("BuyerDtls.Pin", 400001, base))
    wrong_tax = mutate("ItemList.0.IgstAmt", 0, base)
    assert "ItemList[0].IgstAmt" in errors_for(wrong_tax)


def test_zero_rated_must_have_no_tax():
    inv = build_einvoice("S-2", "10/04/2025", SELLER, BUYER_MH,
                         [Item("X", "8471", qty=1, unit_price=1000, gst_rate=18)], sup_type="SEZWOP")
    assert errors_for(inv) == {}
    assert "ItemList[0].IgstAmt" in errors_for(mutate("ItemList.0.IgstAmt", 180, inv))


def test_thirty_day_warning_only_for_large_taxpayers():
    inv = mutate("DocDtls.Dt", "01/02/2025")
    warn = [e for e in validate_einvoice(inv, today=TODAY, aato_crore=12) if e.severity == "WARNING"]
    assert warn and "days old" in warn[0].message
    assert not [e for e in validate_einvoice(inv, today=TODAY, aato_crore=5) if e.severity == "WARNING"]
    assert is_valid(inv, today=TODAY, aato_crore=12)  # warning, not error


def test_tolerance_one_rupee():
    # item tax off by 0.90 is within the Rs 1 tolerance (totals then differ by 0.90 too, also within tolerance)
    assert errors_for(mutate("ItemList.0.IgstAmt", 17820.9)) == {}
    assert "ItemList[0].IgstAmt" in errors_for(mutate("ItemList.0.IgstAmt", 17822))


# ------------------------------------------------------------ responses
def jwt(payload):
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    return f"{enc({'alg': 'RS256', 'typ': 'JWT'})}.{enc(payload)}.c2lnbmF0dXJl"


IRN = "a" * 64
QR = {"data": json.dumps({"SellerGstin": SELLER.gstin, "BuyerGstin": BUYER_MH.gstin, "DocNo": "INV/001",
                          "DocTyp": "INV", "DocDt": "15/04/2025", "TotInvVal": 119180, "ItemCnt": 2,
                          "MainHsnCode": "84713010", "Irn": IRN, "IrnDt": "2025-04-15 12:00:00"}),
      "iss": "NIC"}


def nic_response():
    data = {"AckNo": 112510000000001, "AckDt": "2025-04-15 12:00:00", "Irn": IRN,
            "SignedInvoice": jwt({"data": json.dumps({"Irn": IRN, "DocDtls": {"No": "INV/001"}})}),
            "SignedQRCode": jwt(QR), "Status": "ACT", "EwbNo": None}
    return {"Status": 1, "Data": json.dumps(data), "ErrorDetails": None, "InfoDtls": None}


def test_parse_nic_response():
    r = parse_irn_response(json.dumps(nic_response()))
    assert r.irn == IRN and r.ack_no == "112510000000001"
    assert r.ack_date.year == 2025 and r.status == "ACT" and r.ewb_no is None
    assert r.qr_data["DocNo"] == "INV/001" and r.qr_data["ItemCnt"] == 2
    assert r.invoice_data["DocDtls"]["No"] == "INV/001"


def test_parse_gsp_object_shape():
    resp = nic_response()
    resp["data"] = json.loads(resp.pop("Data"))
    resp.pop("Status")
    r = parse_irn_response(resp)
    assert r.irn == IRN


def test_parse_error_response():
    with pytest.raises(EInvoiceResponseError) as e:
        parse_irn_response({"Status": 0, "ErrorDetails": [{"ErrorCode": "2150", "ErrorMessage": "Duplicate IRN"}]})
    assert "2150: Duplicate IRN" in str(e.value) and e.value.errors[0]["ErrorCode"] == "2150"


@pytest.mark.parametrize("bad", ["not json", "[]", {"Status": 1, "Data": "{}"}, {"Status": 1, "Data": {"Irn": "short"}},
                                 {"Status": 1, "Data": "{broken"}])
def test_parse_malformed(bad):
    with pytest.raises(EInvoiceResponseError):
        parse_irn_response(bad)


def test_decode_jwt_errors():
    with pytest.raises(EInvoiceResponseError):
        decode_jwt_payload("nodots")
    assert decode_jwt_payload(jwt({"a": 1})) == {"a": 1}


# -------------------------------------------------------------------- cli
def test_cli_validate_and_parse(tmp_path, capsys):
    good, bad, resp = tmp_path / "good.json", tmp_path / "bad.json", tmp_path / "resp.json"
    good.write_text(json.dumps([inter()]), encoding="utf-8")
    bad.write_text(json.dumps(mutate("ItemList.0.GstRt", 17)), encoding="utf-8")
    resp.write_text(json.dumps(nic_response()), encoding="utf-8")
    assert main(["validate", str(good)]) == 0
    assert main(["validate", str(good), str(bad)]) == 1
    assert "GstRt" in capsys.readouterr().out
    assert main(["parse", str(resp)]) == 0
    assert IRN in capsys.readouterr().out
    assert main(["parse", str(bad)]) == 1
