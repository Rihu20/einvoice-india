"""Parse the IRP's signed response (IRN, Ack No/Date, signed invoice, signed QR).

The JWTs are only *decoded* here, not cryptographically verified. To verify,
check the signature with the NIC/IRP public key using a JWT library.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Union


class EInvoiceResponseError(ValueError):
    """The IRP returned an error (``Status`` 0) or the response is malformed."""

    def __init__(self, message: str, errors: Optional[List[Dict[str, str]]] = None) -> None:
        super().__init__(message)
        self.errors = errors or []


def decode_jwt_payload(token: str) -> Dict[str, Any]:
    """Decode (without verifying) the payload part of a JWT."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload.encode()).decode("utf-8"))
    except (IndexError, ValueError, UnicodeDecodeError) as exc:
        raise EInvoiceResponseError(f"Not a valid JWT: {exc}") from exc
    if isinstance(data.get("data"), str):  # IRP nests the content as a JSON string
        try:
            data["data"] = json.loads(data["data"])
        except ValueError:
            pass
    return data


@dataclass
class IRNResponse:
    irn: str
    ack_no: str
    ack_date: Optional[datetime]
    status: str
    signed_invoice: str
    signed_qr_code: str
    ewb_no: Optional[str] = None
    ewb_date: Optional[datetime] = None
    ewb_valid_till: Optional[datetime] = None
    raw: Dict[str, Any] = field(default_factory=dict)

    @property
    def qr_data(self) -> Dict[str, Any]:
        """Decoded QR payload: SellerGstin, BuyerGstin, DocNo, DocTyp, DocDt, TotInvVal,
        ItemCnt, MainHsnCode, Irn, IrnDt."""
        if not self.signed_qr_code:
            return {}
        d = decode_jwt_payload(self.signed_qr_code)
        return d.get("data", d) if isinstance(d.get("data", d), dict) else d

    @property
    def invoice_data(self) -> Dict[str, Any]:
        """Decoded signed invoice (the e-invoice JSON plus Irn, AckNo, AckDt)."""
        if not self.signed_invoice:
            return {}
        d = decode_jwt_payload(self.signed_invoice)
        return d.get("data", d) if isinstance(d.get("data", d), dict) else d


def _dt(value: Any) -> Optional[datetime]:
    if not value:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%d/%m/%Y %I:%M:%S %p", "%d/%m/%Y %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(str(value), fmt)
        except ValueError:
            continue
    return None


def parse_irn_response(response: Union[str, bytes, Dict[str, Any]]) -> IRNResponse:
    """Parse an IRP / GSP response (as JSON text or dict).

    Handles the NIC shape ``{"Status": 1, "Data": "<json string>"}``, GSP
    shapes where ``Data``/``data``/``result`` is already an object, and a bare
    data object.

    Raises:
        EInvoiceResponseError: Status 0 (with ``ErrorDetails``) or missing IRN.
    """
    if isinstance(response, (str, bytes)):
        try:
            response = json.loads(response)
        except ValueError as exc:
            raise EInvoiceResponseError(f"Response is not JSON: {exc}") from exc
    if not isinstance(response, dict):
        raise EInvoiceResponseError("Response must be a JSON object")
    status = response.get("Status", response.get("status"))
    if str(status) == "0":
        details = response.get("ErrorDetails") or response.get("error") or []
        if isinstance(details, dict):
            details = [details]
        msgs = [f"{d.get('ErrorCode', '')}: {d.get('ErrorMessage', '')}".strip(": ") for d in details]
        raise EInvoiceResponseError("IRP rejected the invoice: " + ("; ".join(msgs) or "unknown error"),
                                    errors=details)
    data: Any = response
    for key in ("Data", "data", "result"):
        if key in response and response[key]:
            data = response[key]
            break
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError as exc:
            raise EInvoiceResponseError(f"Data field is not JSON: {exc}") from exc
    irn = data.get("Irn") or data.get("irn")
    if not irn:
        raise EInvoiceResponseError("Response has no Irn")
    if len(irn) != 64:
        raise EInvoiceResponseError(f"IRN must be 64 characters, got {len(irn)}")
    return IRNResponse(
        irn=irn, ack_no=str(data.get("AckNo", "")), ack_date=_dt(data.get("AckDt")),
        status=data.get("Status", "ACT") if isinstance(data.get("Status"), str) else "ACT",
        signed_invoice=data.get("SignedInvoice", ""), signed_qr_code=data.get("SignedQRCode", ""),
        ewb_no=str(data["EwbNo"]) if data.get("EwbNo") else None, ewb_date=_dt(data.get("EwbDt")),
        ewb_valid_till=_dt(data.get("EwbValidTill")), raw=data,
    )
