import json
import sqlite3
from contextlib import contextmanager

from .audit import AuditSigner


class Store:
    def __init__(self, directory):
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = directory / "cases.sqlite3"
        self.signer = AuditSigner(directory / "audit-key.pem")
        with self.connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS cases (id TEXT PRIMARY KEY, bundle TEXT NOT NULL)"
            )

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.db, timeout=15)
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def load(self, conn, case_id):
        row = conn.execute("SELECT bundle FROM cases WHERE id=?", (case_id,)).fetchone()
        if not row:
            raise KeyError(case_id)
        bundle = json.loads(row[0])
        if not self.signer.verify(bundle)["valid"]:
            raise ValueError("儲存的案件驗證失敗")
        return bundle

    def save(self, conn, case, events):
        self.signer.append(events, "snapshot", {"case": case}, case["id"])
        bundle = {"case": case, "events": events, "receipt": self.signer.seal(events, case["id"])}
        conn.execute(
            "INSERT INTO cases VALUES (?,?) ON CONFLICT(id) DO UPDATE SET bundle=excluded.bundle",
            (case["id"], json.dumps(bundle, ensure_ascii=False)),
        )
        return bundle
