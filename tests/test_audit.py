import copy

from sentinel.audit import AuditSigner


def bundle(signer):
    case = {"id": "case-1", "status": "standard_review"}
    events = []
    signer.append(events, "tool_result", {"status": "ok"}, "case-1")
    signer.append(events, "snapshot", {"case": case}, "case-1")
    return {"case": case, "events": events, "receipt": signer.seal(events, "case-1")}


def test_audit_valid_then_tampered(tmp_path):
    signer = AuditSigner(tmp_path / "key.pem")
    original = bundle(signer)
    assert signer.verify(original)["valid"]
    changed = copy.deepcopy(original)
    changed["events"][0]["payload"]["status"] = "fake"
    assert not signer.verify(changed)["valid"]
    assert signer.verify(original)["valid"]


def test_truncation_projection_and_public_key_replacement(tmp_path):
    signer = AuditSigner(tmp_path / "key.pem")
    original = bundle(signer)
    for mutation in ("truncate", "projection", "key"):
        changed = copy.deepcopy(original)
        if mutation == "truncate":
            changed["events"].pop()
        elif mutation == "projection":
            changed["case"]["status"] = "released"
        else:
            other = AuditSigner(tmp_path / "other.pem")
            changed["receipt"] = other.seal(changed["events"], "case-1")
        assert not signer.verify(changed)["valid"]


def test_signing_key_persists(tmp_path):
    path = tmp_path / "key.pem"
    signer = AuditSigner(path)
    assert AuditSigner(path).verify(bundle(signer))["valid"]
