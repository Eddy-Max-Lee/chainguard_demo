import json

import httpx
import pytest

from sentinel.account_research import AccountResearch, extract_accounts
from sentinel.entity_search import EntitySearch

CONFIG = {"TAVILY_API_KEY": "primary", "TAVILY_API_KEY_BACKUP": "backup"}
ROW = {"title": "Tavily", "url": "https://example.com", "content": "Tavily evidence"}


@pytest.mark.parametrize(
    "failure",
    [400, 401, 402, 403, 429, 432, 433, 500, "timeout", "network", "json", "schema", "oversized"],
)
def test_failed_primary_retries_same_request_with_backup(failure):
    requests = []

    def vendor(request):
        requests.append(request)
        if request.headers["Authorization"] == "Bearer primary":
            if failure == "timeout":
                raise httpx.ReadTimeout("timeout", request=request)
            if failure == "network":
                raise httpx.ConnectError("connection failed", request=request)
            if failure == "json":
                return httpx.Response(200, content=b"not json")
            if failure == "schema":
                return httpx.Response(200, json={"results": {}})
            if failure == "oversized":
                return httpx.Response(200, content=b"x" * 1_000_001)
            return httpx.Response(failure)
        return httpx.Response(200, json={"results": [ROW]})

    with httpx.Client(transport=httpx.MockTransport(vendor)) as client:
        search = EntitySearch(CONFIG, client)
        assert search._query_vendor('"Tavily"') == ("ok", [ROW])
        assert search.key == "primary"
    assert [r.headers["Authorization"] for r in requests] == ["Bearer primary", "Bearer backup"]
    assert requests[0].content == requests[1].content


@pytest.mark.parametrize("rows", [[], [ROW]])
def test_successful_primary_does_not_use_backup(rows):
    calls = []

    def vendor(request):
        calls.append(request.headers["Authorization"])
        return httpx.Response(200, json={"results": rows})

    with httpx.Client(transport=httpx.MockTransport(vendor)) as client:
        assert EntitySearch(CONFIG, client)._query_vendor('"Tavily"') == ("ok", rows)
    assert calls == ["Bearer primary"]


@pytest.mark.parametrize(
    "code,status", [(401, "unauthorized"), (429, "rate_limited"), (500, "unavailable")]
)
def test_both_keys_fail_once_and_return_backup_failure(code, status):
    calls = []

    def vendor(request):
        calls.append(request.headers["Authorization"])
        return httpx.Response(401 if len(calls) == 1 else code)

    with httpx.Client(transport=httpx.MockTransport(vendor)) as client:
        assert EntitySearch(CONFIG, client)._query_vendor('"Tavily"') == (status, [])
    assert calls == ["Bearer primary", "Bearer backup"]


@pytest.mark.parametrize("backup", [None, "", "primary"])
def test_absent_or_duplicate_backup_does_not_repeat_request(backup):
    calls = []

    def vendor(request):
        calls.append(request.headers["Authorization"])
        return httpx.Response(429)

    with httpx.Client(transport=httpx.MockTransport(vendor)) as client:
        config = {"TAVILY_API_KEY": "primary", "TAVILY_API_KEY_BACKUP": backup}
        assert EntitySearch(config, client)._query_vendor('"Tavily"') == ("rate_limited", [])
    assert calls == ["Bearer primary"]


def test_each_new_query_starts_with_primary_after_fallback():
    calls = []

    def vendor(request):
        auth = request.headers["Authorization"]
        calls.append(auth)
        return (
            httpx.Response(429)
            if auth == "Bearer primary"
            else httpx.Response(200, json={"results": []})
        )

    with httpx.Client(transport=httpx.MockTransport(vendor)) as client:
        search = EntitySearch(CONFIG, client)
        assert search._query_vendor("first") == ("ok", [])
        assert search._query_vendor("second") == ("ok", [])
    assert calls == ["Bearer primary", "Bearer backup"] * 2


def test_backup_alone_enables_search_and_disabled_search_makes_no_requests():
    calls = []

    def vendor(request):
        calls.append(request.headers["Authorization"])
        return httpx.Response(200, json={"results": [ROW]})

    entities = [{"id": "e1", "type": "organization", "mention": "Tavily"}]
    with httpx.Client(transport=httpx.MockTransport(vendor)) as client:
        config = {"TAVILY_API_KEY_BACKUP": "backup"}
        search = EntitySearch(config, client)
        assert search.configured
        assert search.check(entities, None)["status"] == "sources_only"
        disabled = EntitySearch({**config, "AI_SEARCH_ENABLED": "false"}, client)
        assert disabled.check(entities, None)["status"] == "disabled"
    assert calls == ["Bearer backup"]


def test_account_research_uses_shared_backup_search():
    calls = []

    def vendor(request):
        auth = request.headers["Authorization"]
        calls.append(auth)
        if auth == "Bearer primary":
            return httpx.Response(429)
        query = json.loads(request.content)["query"]
        return httpx.Response(200, json={"results": [{**ROW, "content": query}]})

    with httpx.Client(transport=httpx.MockTransport(vendor)) as client:
        accounts = extract_accounts([], "@some_user")
        result = AccountResearch(CONFIG, client).check(accounts, None)
    assert result["sources"]
    assert calls.count("Bearer primary") == calls.count("Bearer backup") > 0
