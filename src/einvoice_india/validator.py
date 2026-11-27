"""Offline validation of e-invoice JSON (schema 1.1) with readable messages.

Every problem is reported as ``EInvoiceError(path, message)``, e.g.
``ItemList[2].IgstAmt: expected 180.00 (18% of 1000.00), found 18.00``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from ._common import D, config, gstin_problem, r2, state_codes


@dataclass
class EInvoiceError:
    path: str
    message: str
    severity: str = "ERROR"

    def __str__(self) -> str:
        return f"{self.path}: {self.message}"


def _pct(rate: Decimal) -> str:
    """18.0 -> '18%', 2.5 -> '2.5%'."""
    text = f"{rate:f}"
    return (text.rstrip("0").rstrip(".") if "." in text else text) + "%"


MANDATORY = {
    "": ["Version", "TranDtls", "DocDtls", "SellerDtls", "BuyerDtls", "ItemList", "ValDtls"],
    "TranDtls": ["TaxSch", "SupTyp"],
    "DocDtls": ["Typ", "No", "Dt"],
    "SellerDtls": ["Gstin", "LglNm", "Addr1", "Loc", "Pin", "Stcd"],
    "BuyerDtls": ["Gstin", "LglNm", "Pos", "Addr1", "Loc", "Pin", "Stcd"],
    "ValDtls": ["AssVal", "TotInvVal"],
}
ITEM_MANDATORY = ["SlNo", "IsServc", "HsnCd", "UnitPrice", "TotAmt", "AssAmt", "GstRt", "TotItemVal"]


def validate_einvoice(inv: Dict[str, Any], today: Optional[date] = None,
                      aato_crore: Optional[float] = None) -> List[EInvoiceError]:
    """Return all problems found (empty list = valid).

    Args:
        inv: The e-invoice dict.
        today: Reference date for "future date" / 30-day checks (default: today).
        aato_crore: Seller's aggregate turnover in crore; enables the 30-day
            reporting warning when at or above the configured limit.
    """
    cfg = config()
    errs: List[EInvoiceError] = []
    tol = Decimal(str(cfg["tolerance"]))
    today = today or date.today()

    def err(path: str, msg: str, sev: str = "ERROR") -> None:
        errs.append(EInvoiceError(path, msg, sev))

    if not isinstance(inv, dict):
        return [EInvoiceError("$", "e-invoice must be a JSON object")]

    # ----------------------------------------------------- mandatory fields
    for section, fields in MANDATORY.items():
        node = inv if not section else inv.get(section)
        if section and not isinstance(node, dict):
            if section in MANDATORY[""] and section not in inv:
                continue  # already reported as missing section
            err(section, "must be an object")
            continue
        for f in fields:
            if node.get(f) in (None, "", []):
                err(f"{section + '.' if section else ''}{f}", "is mandatory")
    if errs:
        return errs  # structure broken; detailed checks would only add noise

    if str(inv["Version"]) != cfg["schema_version"]:
        err("Version", f"expected '{cfg['schema_version']}', found '{inv['Version']}'")
    tran, doc, seller, buyer = inv["TranDtls"], inv["DocDtls"], inv["SellerDtls"], inv["BuyerDtls"]

    # ------------------------------------------------------ transaction
    if tran["TaxSch"] != "GST":
        err("TranDtls.TaxSch", "must be 'GST'")
    sup = tran["SupTyp"]
    if sup not in cfg["sup_types"]:
        err("TranDtls.SupTyp", f"'{sup}' is not one of {cfg['sup_types']}")
    for flag in ("RegRev", "IgstOnIntra"):
        if tran.get(flag) not in (None, "Y", "N"):
            err(f"TranDtls.{flag}", "must be 'Y' or 'N'")
    if tran.get("EcmGstin"):
        p = gstin_problem(tran["EcmGstin"])
        if p:
            err("TranDtls.EcmGstin", p)

    # --------------------------------------------------------- document
    if doc["Typ"] not in cfg["doc_types"]:
        err("DocDtls.Typ", f"'{doc['Typ']}' must be one of {cfg['doc_types']}")
    if not re.match(cfg["doc_no_pattern"], str(doc["No"])):
        err("DocDtls.No", f"'{doc['No']}' must be 1-16 characters (A-Z, 0-9, '/', '-') and must not start with 0, '/' or '-'")
    try:
        dt = datetime.strptime(str(doc["Dt"]), cfg["date_format"]).date()
    except ValueError:
        err("DocDtls.Dt", f"'{doc['Dt']}' must be in DD/MM/YYYY format")
        dt = None
    if dt:
        if dt > today:
            err("DocDtls.Dt", f"{doc['Dt']} is in the future")
        elif aato_crore is not None and aato_crore >= cfg["reporting_limit_aato_crore"] and \
                (today - dt).days > cfg["reporting_days_limit"]:
            err("DocDtls.Dt", f"invoice is {(today - dt).days} days old; IRP may reject reporting after "
                              f"{cfg['reporting_days_limit']} days for AATO >= Rs {cfg['reporting_limit_aato_crore']} crore",
                "WARNING")

    # ---------------------------------------------------------- parties
    is_export = sup in cfg["export_sup_types"]
    states = state_codes()
    p = gstin_problem(seller["Gstin"])
    if p:
        err("SellerDtls.Gstin", p)
    elif str(seller["Stcd"]) != seller["Gstin"][:2]:
        err("SellerDtls.Stcd", f"'{seller['Stcd']}' does not match GSTIN state code {seller['Gstin'][:2]}")
    if is_export:
        if buyer["Gstin"] != cfg["unregistered_buyer_gstin"]:
            err("BuyerDtls.Gstin", f"must be '{cfg['unregistered_buyer_gstin']}' for exports")
        if str(buyer["Pos"]) != cfg["export_state_code"]:
            err("BuyerDtls.Pos", f"must be '{cfg['export_state_code']}' for exports")
        if str(buyer["Pin"]) != str(cfg["export_pin"]):
            err("BuyerDtls.Pin", f"must be {cfg['export_pin']} for exports")
        if not (inv.get("ExpDtls") or {}).get("CntCode"):
            err("ExpDtls.CntCode", "country code is mandatory for exports")
    else:
        p = gstin_problem(buyer["Gstin"])
        if p:
            err("BuyerDtls.Gstin", p)
        elif buyer["Gstin"] == seller["Gstin"]:
            err("BuyerDtls.Gstin", "buyer GSTIN cannot be the same as seller GSTIN")
    for who, party in (("SellerDtls", seller), ("BuyerDtls", buyer)):
        pin = str(party["Pin"])
        if not re.fullmatch(r"[1-9][0-9]{5}", pin):
            err(f"{who}.Pin", f"'{pin}' must be a 6-digit PIN code not starting with 0")
        if str(party["Stcd"]) not in states:
            err(f"{who}.Stcd", f"unknown state code '{party['Stcd']}'")
        for f, mx in (("LglNm", 100), ("Addr1", 100), ("Loc", 100)):
            if len(str(party.get(f, ""))) > mx:
                err(f"{who}.{f}", f"longer than {mx} characters")
    if str(buyer["Pos"]) not in states:
        err("BuyerDtls.Pos", f"unknown place of supply '{buyer['Pos']}'")

    inter = sup in cfg["igst_sup_types"] or tran.get("IgstOnIntra") == "Y" or str(seller["Stcd"]) != str(buyer["Pos"])
    zero_tax = sup in cfg["zero_tax_sup_types"]

    # ------------------------------------------------------------ items
    items = inv["ItemList"]
    if not isinstance(items, list):
        err("ItemList", "must be a list")
        return errs
    if len(items) > cfg["max_items"]:
        err("ItemList", f"has {len(items)} items; maximum is {cfg['max_items']}")
    seen = set()
    sums = {k: Decimal("0") for k in ("AssAmt", "IgstAmt", "CgstAmt", "SgstAmt", "CesAmt", "CesNonAdvlAmt",
                                      "StateCesAmt", "StateCesNonAdvlAmt", "TotItemVal")}
    for i, it in enumerate(items):
        base = f"ItemList[{i}]"
        missing = [f for f in ITEM_MANDATORY if it.get(f) in (None, "")]
        for f in missing:
            err(f"{base}.{f}", "is mandatory")
        if missing:
            continue
        if it["SlNo"] in seen:
            err(f"{base}.SlNo", f"duplicate serial number '{it['SlNo']}'")
        seen.add(it["SlNo"])
        hsn = str(it["HsnCd"])
        if not hsn.isdigit() or len(hsn) not in cfg["hsn_lengths"]:
            err(f"{base}.HsnCd", f"'{hsn}' must be {', '.join(map(str, cfg['hsn_lengths']))} digits")
        elif hsn.startswith("99") and it["IsServc"] != "Y":
            err(f"{base}.IsServc", f"HSN {hsn} is a service code (starts with 99); IsServc must be 'Y'")
        elif not hsn.startswith("99") and it["IsServc"] == "Y":
            err(f"{base}.IsServc", f"HSN {hsn} is a goods code; IsServc must be 'N'")
        if it["IsServc"] == "N" and it.get("Unit") and it["Unit"] not in cfg["uqc"]:
            err(f"{base}.Unit", f"'{it['Unit']}' is not a valid UQC")
        rate = D(it["GstRt"])
        if float(rate) not in [float(r) for r in cfg["allowed_rates"]]:
            err(f"{base}.GstRt", f"{rate}% is not a valid GST rate")

        qty, price = D(it.get("Qty")), D(it["UnitPrice"])
        tot_amt, ass = D(it["TotAmt"]), D(it["AssAmt"])
        if it.get("Qty") is not None and abs(r2(qty * price) - tot_amt) > tol:
            err(f"{base}.TotAmt", f"expected {r2(qty * price)} (Qty {qty} x UnitPrice {price}), found {tot_amt}")
        exp_ass = tot_amt - D(it.get("Discount"))
        if abs(exp_ass - ass) > tol:
            err(f"{base}.AssAmt", f"expected {r2(exp_ass)} (TotAmt - Discount), found {ass}")

        tax_rate = Decimal("0") if zero_tax else rate
        exp_igst = r2(ass * tax_rate / 100) if inter else Decimal("0")
        exp_half = Decimal("0") if inter else r2(ass * tax_rate / 200)
        for f, expected, pct in (("IgstAmt", exp_igst, tax_rate), ("CgstAmt", exp_half, tax_rate / 2),
                                 ("SgstAmt", exp_half, tax_rate / 2)):
            found = D(it.get(f))
            if abs(found - expected) > tol:
                why = ("not applicable for this supply type / place of supply" if expected == 0 and found
                       else f"{_pct(pct)} of {r2(ass)}")
                err(f"{base}.{f}", f"expected {expected} ({why}), found {found}")
        exp_ces = r2(ass * D(it.get("CesRt")) / 100)
        if not zero_tax and abs(D(it.get("CesAmt")) - exp_ces) > tol:
            err(f"{base}.CesAmt", f"expected {exp_ces} ({D(it.get('CesRt'))}% of {ass}), found {D(it.get('CesAmt'))}")

        parts = ("AssAmt", "IgstAmt", "CgstAmt", "SgstAmt", "CesAmt", "CesNonAdvlAmt", "StateCesAmt",
                 "StateCesNonAdvlAmt", "OthChrg")
        exp_item = sum((D(it.get(f)) for f in parts), Decimal("0"))
        if abs(exp_item - D(it["TotItemVal"])) > tol:
            err(f"{base}.TotItemVal", f"expected {r2(exp_item)} (assessable + taxes + cess + other charges), "
                                      f"found {D(it['TotItemVal'])}")
        for k in sums:
            sums[k] += D(it.get(k))

    # ----------------------------------------------------------- totals
    val = inv["ValDtls"]
    checks = [("AssVal", sums["AssAmt"]), ("IgstVal", sums["IgstAmt"]), ("CgstVal", sums["CgstAmt"]),
              ("SgstVal", sums["SgstAmt"]), ("CesVal", sums["CesAmt"] + sums["CesNonAdvlAmt"]),
              ("StCesVal", sums["StateCesAmt"] + sums["StateCesNonAdvlAmt"])]
    for f, expected in checks:
        if abs(D(val.get(f)) - expected) > tol:
            err(f"ValDtls.{f}", f"expected {r2(expected)} (sum of items), found {D(val.get(f))}")
    rnd = D(val.get("RndOffAmt"))
    if abs(rnd) > Decimal(str(cfg["round_off_limit"])):
        err("ValDtls.RndOffAmt", f"{rnd} is outside +/-{cfg['round_off_limit']}")
    exp_total = sums["TotItemVal"] + D(val.get("OthChrg")) - D(val.get("Discount")) + rnd
    if abs(exp_total - D(val["TotInvVal"])) > tol:
        err("ValDtls.TotInvVal", f"expected {r2(exp_total)} (sum of item values + other charges - discount + "
                                 f"round off), found {D(val['TotInvVal'])}")
    return errs


def is_valid(inv: Dict[str, Any], **kw: Any) -> bool:
    """``True`` if :func:`validate_einvoice` finds no ERROR-level problems."""
    return not [e for e in validate_einvoice(inv, **kw) if e.severity == "ERROR"]
