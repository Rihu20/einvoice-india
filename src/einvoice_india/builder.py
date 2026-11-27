"""Build e-invoice (schema 1.1) JSON from simple Python objects.

Example:
    >>> from einvoice_india import Party, Item, build_einvoice
    >>> seller = Party("29AABCT1332L1ZA", "Acme Pvt Ltd", "12 MG Road", "Bengaluru", 560001)
    >>> buyer = Party("27AAACR5055K1Z7", "Buyer Ltd", "1 Link Rd", "Mumbai", 400001)
    >>> inv = build_einvoice("INV/001", "15/04/2025", seller, buyer,
    ...                      [Item("Laptop", "8471", qty=2, unit_price=50000, gst_rate=18)])
    >>> inv["ValDtls"]["IgstVal"]
    18000.0
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional, Sequence, Union

from ._common import D, config, num, r2

Number = Union[int, float, str, Decimal]


@dataclass
class Party:
    """Seller or buyer details.

    ``state_code`` defaults to the first two digits of the GSTIN. For exports use
    ``gstin="URP"``, ``pin=999999`` and ``state_code="96"``.
    """

    gstin: str
    legal_name: str
    address1: str
    location: str
    pin: int
    state_code: Optional[str] = None
    trade_name: Optional[str] = None
    address2: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None

    def to_json(self, pos: Optional[str] = None) -> Dict[str, Any]:
        gstin = self.gstin.strip().upper()
        stcd = self.state_code or (gstin[:2] if gstin[:2].isdigit() else config()["export_state_code"])
        out: Dict[str, Any] = {"Gstin": gstin, "LglNm": self.legal_name}
        if self.trade_name:
            out["TrdNm"] = self.trade_name
        if pos is not None:
            out["Pos"] = pos
        out["Addr1"] = self.address1
        if self.address2:
            out["Addr2"] = self.address2
        out.update({"Loc": self.location, "Pin": int(self.pin), "Stcd": stcd})
        if self.phone:
            out["Ph"] = self.phone
        if self.email:
            out["Em"] = self.email
        return out


@dataclass
class Item:
    """One invoice line. Tax amounts are computed by :func:`build_einvoice`."""

    description: str
    hsn: str
    qty: Number = 1
    unit_price: Number = 0
    gst_rate: Number = 0
    unit: str = "NOS"
    discount: Number = 0
    cess_rate: Number = 0
    cess_non_advol: Number = 0
    other_charges: Number = 0
    is_service: Optional[bool] = None  # default: HSN starting with 99


#: String date formats accepted by :func:`build_einvoice` (output is always DD/MM/YYYY).
INPUT_DATE_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d.%m.%Y")


def _fmt_date(value: Union[str, date, datetime], field: str = "doc_date") -> str:
    """Return the date as DD/MM/YYYY.

    Accepts ``date``/``datetime`` objects or strings in DD/MM/YYYY, DD-MM-YYYY,
    YYYY-MM-DD or DD.MM.YYYY.

    Raises:
        ValueError: for any other value, naming the field and the accepted formats.
    """
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.strftime(config()["date_format"])
    text = str(value).strip()
    for fmt in INPUT_DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).strftime(config()["date_format"])
        except ValueError:
            continue
    raise ValueError(
        f"{field} {value!r} is not a valid date; use DD/MM/YYYY, DD-MM-YYYY, YYYY-MM-DD or DD.MM.YYYY "
        "(or a datetime.date)"
    )


def drop_none(value: Any) -> Any:
    """Recursively remove keys whose value is ``None`` (the IRP schema omits unused optional fields)."""
    if isinstance(value, dict):
        return {k: drop_none(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [drop_none(v) for v in value]
    return value


def build_einvoice(
    doc_no: str,
    doc_date: Union[str, date],
    seller: Party,
    buyer: Party,
    items: Sequence[Item],
    doc_type: str = "INV",
    sup_type: str = "B2B",
    place_of_supply: Optional[str] = None,
    reverse_charge: bool = False,
    igst_on_intra: bool = False,
    round_off: bool = True,
    export: Optional[Dict[str, Any]] = None,
    ecom_gstin: Optional[str] = None,
) -> Dict[str, Any]:
    """Return an e-invoice JSON dict (schema 1.1) with all amounts computed.

    Args:
        place_of_supply: State code; defaults to the buyer's state code.
        igst_on_intra: Charge IGST even though seller state == POS (e.g. Sec 7(5)(b)).
        round_off: Round the total invoice value to the nearest rupee (``RndOffAmt``).
        export: ``ExpDtls`` dict, e.g. ``{"ShipBNo": "123", "ShipBDt": "16/04/2025",
            "Port": "INNSA1", "CntCode": "US", "ForCur": "USD", "RefClm": "N"}``.

    ``doc_date`` may be a ``date`` or a string in DD/MM/YYYY, DD-MM-YYYY, YYYY-MM-DD
    or DD.MM.YYYY; it is always written as DD/MM/YYYY. Optional fields whose value
    is ``None`` (e.g. ``EcmGstin``) are left out of the JSON.

    Use :func:`einvoice_india.validate_einvoice` on the result before uploading.

    Raises:
        ValueError: if ``doc_date`` is not in an accepted format.
    """
    cfg = config()
    seller_json = seller.to_json()
    pos = place_of_supply or buyer.to_json()["Stcd"]
    if sup_type in cfg["export_sup_types"]:
        pos = cfg["export_state_code"]
    inter = (sup_type in cfg["igst_sup_types"]) or igst_on_intra or seller_json["Stcd"] != pos
    zero_tax = sup_type in cfg["zero_tax_sup_types"]

    item_list: List[Dict[str, Any]] = []
    tot = {k: Decimal("0") for k in ("ass", "cgst", "sgst", "igst", "ces", "stces", "disc", "oth")}
    for n, it in enumerate(items, start=1):
        qty, price = D(it.qty), D(it.unit_price)
        tot_amt = r2(qty * price)
        disc = r2(D(it.discount))
        ass = r2(tot_amt - disc)
        rate = D(it.gst_rate)
        tax_rate = Decimal("0") if zero_tax else rate
        igst = r2(ass * tax_rate / 100) if inter else Decimal("0")
        cgst = Decimal("0") if inter else r2(ass * tax_rate / 200)
        ces = Decimal("0") if zero_tax else r2(ass * D(it.cess_rate) / 100)
        ces_na = Decimal("0") if zero_tax else r2(D(it.cess_non_advol))
        oth = r2(D(it.other_charges))
        total_item = ass + igst + 2 * cgst + ces + ces_na + oth
        is_service = it.is_service if it.is_service is not None else str(it.hsn).startswith("99")
        line: Dict[str, Any] = {
            "SlNo": str(n), "PrdDesc": it.description, "IsServc": "Y" if is_service else "N",
            "HsnCd": str(it.hsn), "Qty": float(qty), "Unit": it.unit.upper(), "UnitPrice": float(price),
            "TotAmt": num(tot_amt), "Discount": num(disc), "AssAmt": num(ass), "GstRt": float(rate),
            "IgstAmt": num(igst), "CgstAmt": num(cgst), "SgstAmt": num(cgst),
            "CesRt": float(D(it.cess_rate)), "CesAmt": num(ces), "CesNonAdvlAmt": num(ces_na),
            "OthChrg": num(oth), "TotItemVal": num(total_item),
        }
        if is_service:
            line.pop("Unit")
        item_list.append(line)
        tot["ass"] += ass
        tot["igst"] += igst
        tot["cgst"] += cgst
        tot["sgst"] += cgst
        tot["ces"] += ces + ces_na
        tot["oth"] += oth

    # invoice value = sum of item values (which already include item other charges)
    total = tot["ass"] + tot["igst"] + tot["cgst"] + tot["sgst"] + tot["ces"] + tot["oth"]
    rnd = (r2(total).quantize(Decimal("1"), rounding=ROUND_HALF_UP) - r2(total)) if round_off else Decimal("0")
    inv: Dict[str, Any] = {
        "Version": cfg["schema_version"],
        "TranDtls": {"TaxSch": "GST", "SupTyp": sup_type, "RegRev": "Y" if reverse_charge else "N",
                     "EcmGstin": ecom_gstin, "IgstOnIntra": "Y" if igst_on_intra else "N"},
        "DocDtls": {"Typ": doc_type, "No": doc_no, "Dt": _fmt_date(doc_date)},
        "SellerDtls": seller_json,
        "BuyerDtls": buyer.to_json(pos=pos),
        "ItemList": item_list,
        "ValDtls": {
            "AssVal": num(tot["ass"]), "CgstVal": num(tot["cgst"]), "SgstVal": num(tot["sgst"]),
            "IgstVal": num(tot["igst"]), "CesVal": num(tot["ces"]), "StCesVal": 0.0, "Discount": 0.0,
            "OthChrg": 0.0, "RndOffAmt": num(rnd), "TotInvVal": num(total + rnd),
        },
    }
    if export:
        exp = dict(export)
        if exp.get("ShipBDt"):
            exp["ShipBDt"] = _fmt_date(exp["ShipBDt"], "export ShipBDt")
        inv["ExpDtls"] = exp
    return drop_none(inv)
