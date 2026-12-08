"""Deterministic BNB transaction evidence and public endpoint checks."""

from copy import deepcopy

import httpx
import pytest

from sentinel.tx_lookup import (
    BNBTransactionReader,
    ChainUnavailable,
    InvalidTxID,
    TransactionNotFound,
)

TXID = "0x" + "ab" * 32
FROM = "0x" + "11" * 20
TO = "0x" + "22" * 20


def rpc_reader(*, transaction=None, receipt=None, block=None, chain="0x38", fail=None):
    calls = []
    transaction = deepcopy(transaction) if transaction is not None else {
        "hash": TXID, "from": FROM, "to": TO, "value": "0xde0b6b3a7640000",
        "blockNumber": "0x10", "input": "0x",
    }
    receipt = deepcopy(receipt) if receipt is not None else {"status": "0x1"}
    block = deepcopy(block) if block is not None else {"timestamp": "0x65a0bc00"}
    results = {
        "eth_chainId": chain,
        "eth_getTransactionByHash": transaction,
        "eth_getTransactionReceipt": receipt,
        "eth_getBlockByNumber": block,
    }

    def handler(request):
        body = __import__("json").loads(request.content)
        calls.append(body["method"])
        if body["method"] == fail:
            raise httpx.ConnectError("private endpoint", request=request)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": results[body["method"]]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return BNBTransactionReader("https://rpc.example/secret", client), calls


def test_successful_native_transfer_has_verifiable_evidence():
    reader, calls = rpc_reader()
    result = reader.lookup("  " + TXID.upper().replace("0X", "0x") + "  ")
    assert result["txid"] == TXID
    assert result["chain_id"] == 56
    assert result["native_value_wei"] == "1000000000000000000"
    assert result["native_value_bnb"] == "1"
    assert result["execution_status"] == "success"
    assert result["interaction_kind"] == "native_transfer"
    assert result["block_number"] == 16
    assert result["block_time"]
    assert result["bscscan_url"] == f"https://bscscan.com/tx/{TXID}"
    assert "不代表收款者安全" in result["evidence_notice"]
    assert calls == ["eth_chainId", "eth_getTransactionByHash", "eth_getTransactionReceipt", "eth_getBlockByNumber"]


def test_failed_receipt_is_not_success():
    reader, _ = rpc_reader(receipt={"status": "0x0"})
    assert reader.lookup(TXID)["execution_status"] == "failed"


def test_missing_receipt_remains_unavailable():
    reader, _ = rpc_reader()
    reader._rpc = lambda method, params, deadline: None if method == "eth_getTransactionReceipt" else {
        "eth_chainId": "0x38",
        "eth_getTransactionByHash": {"hash": TXID, "from": FROM, "to": TO, "value": "0x0", "blockNumber": None, "input": "0x"},
    }[method]
    result = reader.lookup(TXID)
    assert result["execution_status"] == "unavailable"
    assert result["block_time"] is None


def test_transaction_not_found_is_distinct_from_rpc_failure():
    reader, _ = rpc_reader()
    reader._rpc = lambda method, params, deadline: "0x38" if method == "eth_chainId" else None
    with pytest.raises(TransactionNotFound):
        reader.lookup(TXID)


def test_wrong_chain_is_unavailable_before_transaction_lookup():
    reader, calls = rpc_reader(chain="0x1")
    with pytest.raises(ChainUnavailable):
        reader.lookup(TXID)
    assert calls == ["eth_chainId"]


def test_rpc_connection_failure_does_not_expose_endpoint():
    reader, _ = rpc_reader(fail="eth_getTransactionByHash")
    with pytest.raises(ChainUnavailable) as caught:
        reader.lookup(TXID)
    assert "secret" not in str(caught.value)


def test_rpc_timeout_is_unavailable_without_leaking_endpoint():
    def timeout(request):
        raise httpx.ReadTimeout("https://rpc.example/secret", request=request)

    reader = BNBTransactionReader(
        "https://rpc.example/secret", httpx.Client(transport=httpx.MockTransport(timeout))
    )
    with pytest.raises(ChainUnavailable) as caught:
        reader.lookup(TXID)
    assert "secret" not in str(caught.value)


@pytest.mark.parametrize("value", ["", "0x12", "0x" + "zz" * 32, "0x" + "a" * 65])
def test_invalid_txid_never_calls_rpc(value):
    reader, calls = rpc_reader()
    with pytest.raises(InvalidTxID):
        reader.lookup(value)
    assert not calls


def test_contract_interaction_with_zero_native_value_is_not_no_transfer_claim():
    tx = {"hash": TXID, "from": FROM, "to": TO, "value": "0x0", "blockNumber": None, "input": "0xa9059cbb"}
    reader, _ = rpc_reader(transaction=tx)
    result = reader.lookup(TXID)
    assert result["interaction_kind"] == "contract_interaction"
    assert result["native_value_bnb"] == "0"
    assert "0 BNB 不代表沒有資產移動" in result["value_notice"]


def test_native_value_keeps_decimal_precision():
    tx = {"hash": TXID, "from": FROM, "to": TO, "value": "0x1", "blockNumber": None, "input": "0x"}
    reader, _ = rpc_reader(transaction=tx)
    assert reader.lookup(TXID)["native_value_bnb"] == "0.000000000000000001"


def test_block_time_failure_keeps_verified_transaction():
    reader, _ = rpc_reader(fail="eth_getBlockByNumber")
    result = reader.lookup(TXID)
    assert result["execution_status"] == "success"
    assert result["block_time"] is None


def public_client(tmp_path, reader):
    pytest.importorskip("fcntl")  # The existing public service uses POSIX file locks.
    from fastapi.testclient import TestClient

    from sentinel.public_app import create_public_app

    class FakeIntelligence:
        configured = False
        store = None

    config = {
        "PUBLIC_COOKIE_PATH": "/",
        "ANALYSIS_DB_PATH": str(tmp_path / "analysis.sqlite3"),
        "COMMUNITY_DB_PATH": str(tmp_path / "community.sqlite3"),
        "HANDOFF_DB_PATH": str(tmp_path / "handoffs.sqlite3"),
    }
    app = create_public_app(config, intelligence=FakeIntelligence(), tx_reader=reader)
    return TestClient(
        app,
        base_url="https://panoviz.xyz",
        headers={"Origin": "https://panoviz.xyz", "X-ChainGuard-Request": "1"},
    )


def test_public_api_success_and_invalid_format(tmp_path):
    reader, calls = rpc_reader()
    with public_client(tmp_path, reader) as client:
        assert client.post("/api/tx/lookup", json={"txid": TXID}).status_code == 401
        assert client.post("/api/session").status_code == 200
        bad = client.post("/api/tx/lookup", json={"txid": "bad"})
        assert bad.status_code == 422
        assert calls == []
        good = client.post("/api/tx/lookup", json={"txid": TXID})
        assert good.status_code == 200
        assert good.json()["chain"] == "BNB Chain"


@pytest.mark.parametrize("failure,code", [("missing", 404), ("unavailable", 503)])
def test_public_api_distinguishes_missing_from_unavailable(tmp_path, failure, code):
    class Reader:
        def lookup(self, txid):
            if failure == "missing":
                raise TransactionNotFound("missing")
            raise ChainUnavailable("https://rpc.example/secret")

    with public_client(tmp_path, Reader()) as client:
        client.post("/api/session")
        response = client.post("/api/tx/lookup", json={"txid": TXID})
        assert response.status_code == code
        assert "secret" not in response.text


def test_public_api_origin_and_shared_rate_limit(tmp_path):
    class Reader:
        def lookup(self, txid):
            return {"txid": txid}

    with public_client(tmp_path, Reader()) as client:
        assert client.post(
            "/api/tx/lookup", json={"txid": TXID}, headers={"Origin": "https://evil.example"}
        ).status_code == 403
        client.post("/api/session")
        for _ in range(40):
            assert client.post("/api/tx/lookup", json={"txid": TXID}).status_code == 200
        assert client.post("/api/lookup", json={"query": FROM, "type": "wallet"}).status_code == 429


def test_public_api_shared_capacity_returns_429(tmp_path):
    class Reader:
        def lookup(self, txid):
            return {"txid": txid}

    with public_client(tmp_path, Reader()) as client:
        client.post("/api/session")
        capacity = client.app.state.lookup_capacity
        for _ in range(3):
            assert capacity.acquire(blocking=False)
        try:
            assert client.post("/api/tx/lookup", json={"txid": TXID}).status_code == 429
        finally:
            for _ in range(3):
                capacity.release()


def test_public_api_rejects_extra_request_field(tmp_path):
    reader, calls = rpc_reader()
    with public_client(tmp_path, reader) as client:
        client.post("/api/session")
        response = client.post("/api/tx/lookup", json={"txid": TXID, "unexpected": 1})
        assert response.status_code == 422
        assert calls == []
