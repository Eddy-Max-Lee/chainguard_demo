import httpx

from sentinel.providers import GoPlus


def test_goplus_bearer_normalization_and_flags():
    def handler(request):
        if request.url.path.endswith("/token"):
            return httpx.Response(
                200, json={"code": 1, "result": {"access_token": "Bearer demo", "expires_in": 7200}}
            )
        assert request.headers["Authorization"] == "Bearer demo"
        assert request.url.params["chain_id"] == "56"
        return httpx.Response(
            200,
            json={
                "code": 1,
                "result": {"phishing_activities": "1", "contract_address": "1", "mixer": "0"},
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = GoPlus("key", "secret", client).lookup("0x" + "1" * 40)
    assert result["status"] == "ok"
    assert result["flags"] == ["phishing_activities"]


def test_goplus_http_200_error_is_not_safe():
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json={"code": 4012, "message": "failure"})
        )
    )
    assert GoPlus("key", "secret", client).lookup("0x" + "1" * 40)["status"] == "unavailable"


def test_missing_goplus_key_is_unknown():
    assert GoPlus("", "").lookup("0x" + "1" * 40)["status"] == "unavailable"


def test_malformed_vendor_response_is_unknown():
    for body in ([], None, "bad", {"code": 1, "result": []}):
        client = httpx.Client(
            transport=httpx.MockTransport(lambda _, body=body: httpx.Response(200, json=body))
        )
        assert GoPlus("key", "secret", client).lookup("0x" + "1" * 40)["status"] == "unavailable"
