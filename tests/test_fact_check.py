import httpx

from sentinel.fact_check import FactChecker


def service(body=None, status=200):
    def respond(request):
        assert request.url.host == "check.vtaiwan.tw"
        assert request.headers["origin"] == "https://panoviz.xyz"
        return httpx.Response(status, json=body or {"error": "blocked"})

    return httpx.Client(transport=httpx.MockTransport(respond))


def test_disabled_never_calls_remote():
    def fail(_):
        raise AssertionError("Unapproved integration must stay offline")

    result = FactChecker({}, httpx.Client(transport=httpx.MockTransport(fail))).check("測試主張")
    assert result["status"] == "not_configured"


def test_missing_evidence_is_not_converted_to_supported_claim():
    result = FactChecker(
        {"FACT_CHECK_ENABLED": "1"},
        service(
            {
                "status": "completed",
                "verdict": "mostly_supported",
                "factuality": 0.7,
                "confidence": 0.4,
                "related_checks": [],
                "feedback": "常識推估",
                "meta": {"no_relevant_evidence": True},
            }
        ),
    ).check("測試主張")
    assert result["status"] == "completed"
    assert result["verdict"] == "insufficient_evidence"
    assert result["reported_verdict"] == "mostly_supported"
    assert result["evidence_available"] is False


def test_valid_evidence_and_safe_sources_are_preserved():
    result = FactChecker(
        {"FACT_CHECK_ENABLED": "1"},
        service(
            {
                "status": "completed",
                "verdict": "refuted",
                "factuality": 0.1,
                "confidence": 0.9,
                "related_checks": [
                    {
                        "type": "cofacts_human",
                        "text": "查核說明",
                        "url": "https://cofacts.tw/article/test",
                        "reference_urls": ["javascript:alert(1)", "http://127.0.0.1/internal"],
                    }
                ],
                "feedback": "有反駁證據",
                "meta": {"no_relevant_evidence": False},
            }
        ),
    ).check("測試主張")
    assert result["verdict"] == "refuted"
    assert result["sources"] == [
        {"url": "https://cofacts.tw/article/test", "type": "cofacts_human"}
    ]


def test_access_errors_and_malformed_payload_fail_closed():
    for code, expected in [
        (402, "payment_required"),
        (403, "forbidden"),
        (429, "rate_limited"),
        (503, "unavailable"),
    ]:
        assert (
            FactChecker({"FACT_CHECK_ENABLED": "1"}, service(status=code)).check("測試主張")[
                "status"
            ]
            == expected
        )
    assert (
        FactChecker(
            {"FACT_CHECK_ENABLED": "1"}, service({"status": "completed", "verdict": "supported"})
        ).check("測試主張")["status"]
        == "unavailable"
    )


def test_cooldown_shared_between_service_processes(tmp_path):
    config = {"FACT_CHECK_ENABLED": "1", "HANDOFF_DB_PATH": str(tmp_path / "cases.sqlite3")}
    first = FactChecker(config, service(status=403))
    assert first.check("主張一")["status"] == "forbidden"
    second = FactChecker(config, service(status=403))
    assert second.check("主張二")["status"] == "rate_limited"


def test_malformed_or_missing_evidence_flag_never_becomes_supported():
    for meta in [{}, {"no_relevant_evidence": "true"}]:
        result = FactChecker(
            {"FACT_CHECK_ENABLED": "1"},
            service(
                {
                    "status": "completed",
                    "verdict": "supported",
                    "factuality": 0.9,
                    "confidence": 0.9,
                    "related_checks": [
                        {"type": "cofacts_human", "url": "https://cofacts.tw/article/test"}
                    ],
                    "meta": meta,
                }
            ),
        ).check("測試主張")
        assert result["status"] == "unavailable"
        assert result["evidence_available"] is False


def test_low_confidence_result_keeps_sources_but_does_not_assert_support():
    result = FactChecker(
        {"FACT_CHECK_ENABLED": "1"},
        service(
            {
                "status": "completed",
                "verdict": "supported",
                "factuality": 0.9,
                "confidence": 0.2,
                "related_checks": [
                    {"type": "cofacts_ai", "url": "https://cofacts.tw/article/test"}
                ],
                "meta": {"no_relevant_evidence": False},
            }
        ),
    ).check("測試主張")
    assert result["reported_verdict"] == "supported"
    assert result["verdict"] == "insufficient_evidence"
    assert result["sources"]
