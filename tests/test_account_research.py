import json

import httpx

from sentinel.account_research import AccountResearch, extract_accounts

TEXT = "andregodoy251\n1天\nmegstock2023\n台股\n1天\n制度調整資訊"


def test_accounts_are_literal_typed_role_candidates_not_fixed_case_list():
    result = extract_accounts(
        [
            {
                "handle": "andregodoy251",
                "platform": "threads",
                "display_name": "偽造名稱",
                "role": "source_author",
                "quote": "andregodoy251",
            },
            {
                "handle": "megstock2023",
                "platform": "unknown",
                "role": "quoted_author",
                "quote": "megstock2023",
            },
            {"handle": "invented", "platform": "threads", "role": "mentioned", "quote": "不存在"},
        ],
        TEXT,
    )
    assert [a["handle"] for a in result] == ["andregodoy251", "megstock2023"]
    assert result[0]["platform"] == "unknown"
    assert result[0]["display_name"] == ""
    assert result[0]["verification"] == "unverified"
    assert result[1]["role"] == "quoted_author"
    source = {"permalink": "https://www.threads.com/@another_account/post/ABC"}
    grounded = extract_accounts([], "沒有帳號的文章", source)
    assert grounded[0]["handle"] == "another_account"
    assert grounded[0]["platform"] == "threads"
    assert grounded[0]["role"] == "source_author"
    assert extract_accounts([], "LINE ID: private_friend\n電話 0912345678") == []


def test_account_names_drive_live_retrieval_not_local_notice_table():
    calls = []
    accounts = extract_accounts(
        [
            {"handle": "alpha_user", "role": "source_author", "quote": "@alpha_user"},
            {"handle": "original_user", "role": "quoted_author", "quote": "@original_user"},
        ],
        "@alpha_user\n@original_user",
    )

    def vendor(request):
        payload = json.loads(request.content)
        calls.append(payload)
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "原作者聲明",
                        "url": "https://example.com/notice",
                        "content": "@original_user 聲明 @alpha_user 冒用其身分。",
                    },
                    {
                        "title": "無關",
                        "url": "https://example.com/unrelated",
                        "content": "不相關的詐騙新聞",
                    },
                ]
            },
        )

    def model(prompt, messages):
        return {
            "assessments": [
                {
                    "account_id": "a1",
                    "verdict": "impersonation_reported",
                    "summary": "來源中有冒用指稱，仍需核對本人身分。",
                    "evidence": [
                        {"source_id": "s1", "quote": "@original_user 聲明 @alpha_user 冒用其身分。"}
                    ],
                },
                {
                    "account_id": "a2",
                    "verdict": "scam_association_reported",
                    "summary": "虛構引文",
                    "evidence": [{"source_id": "s1", "quote": "編造"}],
                },
            ]
        }

    research = AccountResearch(
        {"TAVILY_API_KEY": "test"}, httpx.Client(transport=httpx.MockTransport(vendor))
    )
    result = research.check(accounts, model)
    assert len(calls) <= 3 and any("alpha_user" in c["query"] for c in calls)
    assert any("original_user" in c["query"] for c in calls)
    assert any("impersonation" in c["query"] for c in calls)
    assert len(result["sources"]) == 1
    assert result["assessments"][0]["verdict"] == "impersonation_reported"
    assert result["assessments"][1]["verdict"] == "identity_unverified"
    assert "沒有" not in result["assessments"][1]["summary"]


def test_missing_evidence_is_never_clear_or_authentic():
    accounts = extract_accounts([], "@some_user")
    result = AccountResearch({}).check(accounts, None)
    assert result["status"] == "not_configured"
    assert result["assessments"][0]["verdict"] == "identity_unverified"


def test_wrong_platform_same_handle_is_not_evidence_for_this_account():
    accounts = extract_accounts(
        [], "", {"permalink": "https://www.threads.com/@same_user/post/ABC"}
    )
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "@same_user scam report",
                            "url": "https://x.com/same_user/status/1",
                            "content": "@same_user was reported for a scam on X.",
                        }
                    ]
                },
            )
        )
    )
    result = AccountResearch({"TAVILY_API_KEY": "test"}, client).check(accounts, None)
    assert result["sources"] == []
    assert result["assessments"][0]["verdict"] == "identity_unverified"


def test_digit_and_underscore_leading_public_handles_and_bad_model_verdict():
    accounts = extract_accounts([], "Threads @123alice 與 @_official")
    assert [a["handle"] for a in accounts] == ["123alice", "_official"]
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "@123alice",
                            "url": "https://example.com/notice",
                            "content": "@123alice is mentioned.",
                        }
                    ]
                },
            )
        )
    )
    result = AccountResearch({"TAVILY_API_KEY": "x"}, client).check(
        accounts,
        lambda *a: {"assessments": [{"account_id": "a1", "verdict": [], "summary": "invalid"}]},
    )
    assert result["assessments"][0]["verdict"] == "identity_unverified"


def test_known_platform_and_fallback_do_not_duplicate_account():
    accounts = extract_accounts(
        [{"handle": "alice", "platform": "threads", "role": "source_author", "quote": "@alice"}],
        "Threads @alice 引用 @bob",
    )
    assert [a["handle"] for a in accounts] == ["alice", "bob"]


def test_mobile_social_subdomain_is_not_other_platform_evidence():
    accounts = extract_accounts([], "", {"permalink": "https://www.threads.com/@alice/post/ABC"})
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "alice",
                            "url": "https://m.facebook.com/alice",
                            "content": "@alice scam report",
                        }
                    ]
                },
            )
        )
    )
    assert AccountResearch({"TAVILY_API_KEY": "x"}, client).check(accounts, None)["sources"] == []
