import base64
import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def canonical(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


class AuditSigner:
    def __init__(self, key_path: Path):
        key_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            self.key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        else:
            self.key = Ed25519PrivateKey.generate()
            with os.fdopen(fd, "wb") as file:
                file.write(
                    self.key.private_bytes(
                        serialization.Encoding.PEM,
                        serialization.PrivateFormat.PKCS8,
                        serialization.NoEncryption(),
                    )
                )
        self.public = self.key.public_key()
        self.public_key = base64.b64encode(
            self.public.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        ).decode()

    def append(self, events, kind, payload, case_id):
        event = {
            "case_id": case_id,
            "seq": len(events) + 1,
            "kind": kind,
            "timestamp": datetime.now(UTC).isoformat(),
            "payload": payload,
            "prev_hash": events[-1]["hash"] if events else "0" * 64,
        }
        event["hash"] = digest(event)
        events.append(event)

    def seal(self, events, case_id):
        receipt = {
            "case_id": case_id,
            "event_count": len(events),
            "head": events[-1]["hash"] if events else "0" * 64,
        }
        return {
            **receipt,
            "signature": base64.b64encode(self.key.sign(canonical(receipt))).decode(),
            "public_key": self.public_key,
            "algorithm": "Ed25519/SHA-256",
        }

    def verify(self, bundle):
        try:
            events, case, receipt = bundle["events"], bundle["case"], bundle["receipt"]
            if (
                not isinstance(events, list)
                or not events
                or len(events) > 500
                or not isinstance(case, dict)
                or not isinstance(receipt, dict)
                or receipt["public_key"] != self.public_key
            ):
                raise ValueError("事件不存在、過多或簽署公鑰不符")
            prev = "0" * 64
            for seq, event in enumerate(events, 1):
                if not isinstance(event, dict):
                    raise ValueError("事件格式不符")
                body = {k: v for k, v in event.items() if k != "hash"}
                if (
                    event["seq"] != seq
                    or event["case_id"] != case["id"]
                    or event["prev_hash"] != prev
                    or digest(body) != event["hash"]
                ):
                    raise ValueError(f"第 {seq} 筆事件雜湊鏈不符")
                prev = event["hash"]
            signed = {k: receipt[k] for k in ("case_id", "event_count", "head")}
            if signed != {"case_id": case["id"], "event_count": len(events), "head": prev}:
                raise ValueError("事件數量或簽署摘要不符")
            self.public.verify(
                base64.b64decode(receipt["signature"], validate=True), canonical(signed)
            )
            if events[-1]["kind"] != "snapshot" or events[-1]["payload"]["case"] != case:
                raise ValueError("案件內容與已簽署快照不符")
            return {
                "valid": True,
                "event_count": len(events),
                "head": prev,
                "public_key": self.public_key,
                "message": "雜湊鏈、案件快照與簽章均通過驗證",
            }
        except (KeyError, TypeError, ValueError, InvalidSignature, IndexError):
            return {"valid": False, "message": "報告內容、事件鏈或簽章驗證失敗"}
