"""Disposable, local-only execution demonstration of the owning evidence SDK.

No model, credentials, external service, host workspace or production ledger.
Run from the repository root: python -m scripts.public_execution_lab --serve
"""

from __future__ import annotations

import argparse
import copy
import html
import json
import re
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from app.evidence_product import EvidenceLedger, action, validate_receipt

NAMESPACE = "synthetic.local.execution.lab"


def bounded_integer(value: str) -> int:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,6}", value):
        raise ValueError("Enter a whole number from 1 to 100000.")
    number = int(value)
    if not 1 <= number <= 100000:
        raise ValueError("Enter a whole number from 1 to 100000.")
    return number


def execute(quantity: str, units_per_batch: str) -> dict:
    """Calculate batches, record the execution and check actual SDK integrity."""
    q, b = bounded_integer(quantity), bounded_integer(units_per_batch)
    batches = (q + b - 1) // b
    result = {"quantity": q, "units_per_batch": b, "batches": batches, "unused_capacity": batches * b - q}
    with tempfile.TemporaryDirectory(prefix="orqevia-public-lab-") as root:
        ledger = EvidenceLedger(Path(root) / "demo.sqlite3")
        with action(
            ledger,
            namespace=NAMESPACE,
            objective="Calculate synthetic batch capacity",
            actor={"type": "LOCAL_DEMO", "id": "public-lab"},
            authority={"scope": "synthetic.calculate", "source": "local-demo-only"},
            idempotency_key="demo:create",
        ) as item:
            item.invoke(tool_ref="integer-ceiling:v1", idempotency_key="demo:invoke")
            ref = item.observe("local-calculation", result, idempotency_key="demo:observation")
            item.claim(
                "Batch capacity calculated locally",
                state="CALCULATED",
                evidence_refs=[ref],
                idempotency_key="demo:claim",
            )
            item.verify("PARTIAL", [ref], idempotency_key="demo:verify")
            receipt = item.receipt()
            intact = validate_receipt(receipt)
            tampered = copy.deepcopy(receipt)
            tampered["envelope"]["observations"][0]["value"]["batches"] += 1
            modified = validate_receipt(tampered)
            chain = ledger.verify_chain(item.action_id, namespace=NAMESPACE)
            if (intact["verdict"], modified["verdict"], chain["verdict"]) != ("VALID", "INVALID", "VALID"):
                raise RuntimeError("Local evidence integrity check failed.")
            return {
                "result": result,
                "receipt": receipt,
                "receipt_check": intact,
                "tampered_receipt_check": modified,
                "ledger_check": chain,
                "scope": "synthetic local calculation, unsigned receipt; no trusted identity or external execution proof",
            }


def render(quantity="800", units="70", *, run=False) -> bytes:
    outcome = ""
    if run:
        try:
            data = execute(quantity, units)
            result = data["result"]
            outcome = (
                "<section><h2>Execution result</h2><p><strong>"
                + str(result["batches"])
                + " batches</strong> · "
                + str(result["unused_capacity"])
                + " unused capacity units</p>"
                + "<p>Receipt integrity: "
                + html.escape(data["receipt_check"]["verdict"])
                + " · Ledger integrity: "
                + html.escape(data["ledger_check"]["verdict"])
                + " · Modified receipt: "
                + html.escape(data["tampered_receipt_check"]["verdict"])
                + "</p><p>Verification state is PARTIAL; no signer or outside authority is asserted.</p>"
                + "<details><summary>Inspect actual evidence JSON</summary><pre>"
                + html.escape(json.dumps(data, indent=2))
                + "</pre></details></section>"
            )
        except ValueError as exc:
            outcome = "<p role='alert'>" + html.escape(str(exc)) + "</p>"
    return (
        """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ORQEVIA · Local execution lab</title>
<style>body{background:#101c20;color:#e9f4f2;font:1rem/1.6 system-ui,sans-serif;margin:0}main{max-width:48rem;margin:auto;padding:1.5rem}h1{font-size:clamp(2rem,6vw,3.5rem);line-height:1.1}fieldset,section{border:1px solid #527477;border-radius:12px;padding:1.2rem;margin:1rem 0;background:#17292e}label{display:block;margin:.75rem 0}input{display:block;font:inherit;width:12rem;max-width:100%;padding:.4rem}button{background:#8bd6c9;color:#102022;font:inherit;font-weight:700;border:0;border-radius:6px;padding:.7rem 1rem}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:.8rem}button:focus-visible,input:focus-visible,summary:focus-visible{outline:3px solid #8bd6c9;outline-offset:4px}</style></head><body><main>
<p>ORQEVIA · DISPOSABLE LOCAL EXECUTION</p><h1>Local execution lab</h1>
<p>Calculate a synthetic batch count and inspect a real receipt produced by ORQEVIA's portable evidence SDK. No AI account, external model, private host, production data or command execution is needed.</p>
<form action="/" method="get"><fieldset><legend>Bounded synthetic inputs</legend>
<label>Quantity<input name="quantity" type="number" min="1" max="100000" step="1" required value='"""
        + html.escape(quantity, quote=True)
        + """'></label><label>Units per batch<input name="units" type="number" min="1" max="100000" step="1" required value='"""
        + html.escape(units, quote=True)
        + """'></label><button type="submit">Execute and verify</button></fieldset></form>"""
        + outcome
        + """<p>Every execution uses a fresh temporary SQLite ledger. The receipt is unsigned; digest validity is not proof of a trusted signer, real-world truth or production authorization. A changed receipt without a matching digest is rejected. The lab deletes its temporary ledger; browser history may retain the sample inputs.</p></main></body></html>"""
    ).encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        # Only the loopback origin; no filesystem or runtime routes are exposed.
        port = self.server.server_port
        if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            self.send_error(403)
            return
        if len(self.path) > 512:
            self.send_error(414)
            return
        path = urlsplit(self.path)
        if path.path != "/":
            self.send_error(404)
            return
        try:
            query = (
                parse_qs(path.query, max_num_fields=2, strict_parsing=True, keep_blank_values=True)
                if path.query
                else {}
            )
            if query and (set(query) != {"quantity", "units"} or any(len(v) != 1 for v in query.values())):
                raise ValueError("Invalid query")
            page = render(query.get("quantity", ["800"])[0], query.get("units", ["70"])[0], run=bool(query))
        except ValueError:
            self.send_error(400)
            return
        except RuntimeError:
            self.send_error(500, "Local evidence integrity check failed.")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(page)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", action="store_true", help="Serve the disposable lab on loopback only.")
    parser.add_argument("--quantity", default="800")
    parser.add_argument("--units", default="70")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.serve:
        with HTTPServer(("127.0.0.1", args.port), Handler) as server:
            print(f"Local lab: http://127.0.0.1:{server.server_port}/", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    else:
        try:
            result = execute(args.quantity, args.units)
        except RuntimeError:
            parser.exit(1, "Local evidence integrity check failed.\n")
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
