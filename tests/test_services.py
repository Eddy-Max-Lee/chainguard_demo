import copy

import httpx
import pytest

from sentinel.audit import AuditSigner
from sentinel.providers import BNBChain, CareAgent, GoPlus


def rpc_client(wrong_chain=False, error=False):
    import json

    def respond(request):
        body = json.loads(request.content)
        if error:
            return httpx.Response(200, json={"error": {"message": "unavailable"}})
        values = {
            "eth_chainId": "0x1" if wrong_chain else "0x38",
            "eth_blockNumber": "0x10",
            "eth_getBalance": "0xa",
            "eth_getTransactionCount": "0x2",
        }
        return httpx.Response(200, json={"result": values[body["method"]]})

    return httpx.Client(transport=httpx.MockTransport(respond))


def test_rpc_success_wrong_chain_and_error():
    address = "0x" + "1" * 40
    result = BNBChain(client=rpc_client()).lookup(address)
    assert result["balance_wei"] == "10"
    assert result["block_number"] == 16
    assert BNBChain(client=rpc_client(wrong_chain=True)).lookup(address)["status"] == "unavailable"
    assert BNBChain(client=rpc_client(error=True)).lookup(address)["status"] == "unavailable"


def test_care_validates_quotes_and_ignores_unknown_signals():
    result = {
        "reply": "您是否被要求先繳費？",
        "signals": [
            {"name": "advance_fee", "quote": "先繳費"},
            {"name": "secrecy", "quote": "捏造內容"},
            {"name": "approve", "quote": "先繳費"},
        ],
    }
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200, json={"choices": [{"message": {"content": __import__("json").dumps(result)}}]}
            )
        )
    )
    agent = CareAgent({"AGICTO_API_KEY": "test", "AGICTO_CHAT_MODEL": "demo"}, client)
    response = agent.respond([{"role": "user", "content": "有人要求先繳費"}], [])
    assert response["mode"] == "llm"
    assert response["signals"] == ["advance_fee"]


def test_model_can_reject_regex_false_positives_in_negative_context():
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": '{"reply":"請再次核對您的收款地址。","signals":[]}'
                            }
                        }
                    ]
                },
            )
        )
    )
    agent = CareAgent({"AGICTO_API_KEY": "test", "AGICTO_CHAT_MODEL": "demo"}, client)
    response = agent.respond(
        [
            {
                "role": "user",
                "content": "這是我自己的錢包，不是陌生人提供，沒有催促，也沒有要求保密。",
            }
        ],
        [],
    )
    assert response["mode"] == "llm"
    assert response["signals"] == []


@pytest.mark.parametrize(
    "body",
    [
        {"choices": []},
        {"choices": [{"message": {"content": "bad json"}}]},
        {"choices": [{"message": {"content": '{"reply":null}'}}]},
    ],
)
def test_care_invalid_model_reply_preserves_fallback_signals(body):
    client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body)))
    agent = CareAgent({"AGICTO_API_KEY": "test", "AGICTO_CHAT_MODEL": "demo"}, client)
    result = agent.respond([{"role": "user", "content": "這是自己的錢包"}], ["stranger"])
    assert result["mode"] == "rules_fallback"
    assert result["signals"] == ["stranger"]


def test_goplus_cached_token_no_extra_auth_and_raw_prefix():
    calls = []

    def respond(request):
        calls.append(request.url.path)
        if request.url.path.endswith("/token"):
            return httpx.Response(
                200, json={"code": 1, "result": {"access_token": "test", "expires_in": 100}}
            )
        assert request.headers["Authorization"] == "Bearer test"
        return httpx.Response(
            200, json={"code": 1, "result": {"number_of_malicious_contracts_created": "2"}}
        )

    provider = GoPlus("key", "secret", httpx.Client(transport=httpx.MockTransport(respond)))
    for _ in range(2):
        assert "number_of_malicious_contracts_created" in provider.lookup("0x" + "1" * 40)["flags"]
    assert calls.count("/api/v1/token") == 1


def test_malformed_report_and_recomputed_chain_rejected(tmp_path):
    signer = AuditSigner(tmp_path / "key.pem")
    assert not signer.verify({})["valid"]
    assert not signer.verify({"events": [], "case": {}, "receipt": {}})["valid"]
    events = []
    case = {"id": "test", "amount": "5000"}
    signer.append(events, "snapshot", {"case": case}, "test")
    receipt = signer.seal(events, "test")
    bundle = copy.deepcopy({"case": case, "events": events, "receipt": receipt})
    bundle["receipt"]["signature"] = "invalid!"
    assert not signer.verify(bundle)["valid"]
