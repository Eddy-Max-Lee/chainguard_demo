import httpx

from sentinel.inference_trace import capture_inference
from sentinel.public_intelligence import PublicIntelligence


def test_real_model_request_is_recorded_but_cache_and_unconfigured_are_not(tmp_path):
    from sentinel.intelligence_store import IntelligenceStore

    calls = []

    def vendor(request):
        calls.append(request)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"summary":"請獨立查證","signals":[]}'}}]},
        )

    engine = PublicIntelligence(
        {"AGICTO_API_KEY": "test", "AGICTO_CHAT_MODEL": "test"},
        client=httpx.Client(transport=httpx.MockTransport(vendor)),
        store=IntelligenceStore(tmp_path / "i.db"),
    )
    _, event = capture_inference(engine._text_analysis, "prompt", "公開內容")
    assert event["attempted"] is True
    assert event["model"] == "test"
    assert event["status"] == "completed"
    _, cached = capture_inference(engine._text_analysis, "prompt", "公開內容")
    assert cached["attempted"] is False
    assert len(calls) == 1
    empty = PublicIntelligence({})
    _, event = capture_inference(empty.model_json, "prompt", [])
    assert event["attempted"] is False
