"""Verify the documentation receipt using an explicitly pinned public trust anchor."""

import argparse
import base64
import json
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from sentinel.audit import canonical, digest

ROOT = Path(__file__).resolve().parent.parent


def verify(bundle, trusted_public_key):
    if not isinstance(bundle, dict):
        raise ValueError("Invalid report")
    events, case, receipt = bundle["events"], bundle["case"], bundle["receipt"]
    if not isinstance(events, list) or not isinstance(case, dict) or not isinstance(receipt, dict):
        raise ValueError("Invalid report shape")
    if receipt["public_key"] != trusted_public_key or not 1 <= len(events) <= 500:
        raise ValueError("Untrusted public key or invalid event count")
    previous = "0" * 64
    for seq, event in enumerate(events, 1):
        if not isinstance(event, dict):
            raise ValueError("Invalid event")
        body = {k: v for k, v in event.items() if k != "hash"}
        if (
            event["seq"] != seq
            or event["case_id"] != case["id"]
            or event["prev_hash"] != previous
            or digest(body) != event["hash"]
        ):
            raise ValueError("Event hash chain mismatch")
        previous = event["hash"]
    signed = {k: receipt[k] for k in ("case_id", "event_count", "head")}
    if signed != {"case_id": case["id"], "event_count": len(events), "head": previous}:
        raise ValueError("Receipt head/count mismatch")
    Ed25519PublicKey.from_public_bytes(base64.b64decode(trusted_public_key, validate=True)).verify(
        base64.b64decode(receipt["signature"], validate=True), canonical(signed)
    )
    if events[-1]["kind"] != "snapshot" or events[-1]["payload"]["case"] != case:
        raise ValueError("Case projection mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "bundle", nargs="?", type=Path, default=ROOT / "docs/evidence/demo-receipt.json"
    )
    parser.add_argument(
        "--public-key", type=Path, default=ROOT / "docs/evidence/demo-public-key.txt"
    )
    args = parser.parse_args()
    try:
        verify(json.loads(args.bundle.read_text()), args.public_key.read_text().strip())
    except (OSError, KeyError, TypeError, ValueError, InvalidSignature, IndexError):
        print("FAIL: receipt, event chain, case snapshot, or trusted key does not match.")
        return 1
    print("PASS: SHA-256 event chain, case snapshot, and pinned Ed25519 signature verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
