"""``einvoice-india validate invoice.json`` and ``einvoice-india parse response.json``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .response import EInvoiceResponseError, parse_irn_response
from .validator import validate_einvoice


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="einvoice-india", description="Offline e-invoice JSON tools (no portal calls).")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="Validate e-invoice JSON file(s)")
    v.add_argument("files", nargs="+")
    v.add_argument("--aato-crore", type=float, help="Seller AATO in crore (enables 30-day warning)")
    r = sub.add_parser("parse", help="Parse an IRP response JSON")
    r.add_argument("file")
    a = p.parse_args(argv)

    if a.cmd == "validate":
        bad = 0
        for f in a.files:
            try:
                data = json.loads(Path(f).read_text(encoding="utf-8-sig"))
            except (OSError, ValueError) as exc:
                print(f"{f}: cannot read JSON ({exc})")
                bad += 1
                continue
            docs = data if isinstance(data, list) else [data]  # bulk files hold a list
            for n, doc in enumerate(docs):
                problems = validate_einvoice(doc, aato_crore=a.aato_crore)
                errors = [e for e in problems if e.severity == "ERROR"]
                label = f"{f}[{n}]" if isinstance(data, list) else f
                print(f"{label}: {'OK' if not errors else f'{len(errors)} error(s)'}")
                for e in problems:
                    print(f"  {e.severity}: {e}")
                bad += bool(errors)
        return 1 if bad else 0

    try:
        res = parse_irn_response(Path(a.file).read_text(encoding="utf-8-sig"))
    except (OSError, EInvoiceResponseError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"IRN:      {res.irn}\nAck No:   {res.ack_no}\nAck Date: {res.ack_date}\nStatus:   {res.status}")
    if res.signed_qr_code:
        print("QR data: " + json.dumps(res.qr_data, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
