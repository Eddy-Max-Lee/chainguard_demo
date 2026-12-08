from sentinel.intelligence_store import IntelligenceStore
from sentinel.repost_check import check_repost, register_notice

POST = "megstock2023\n台股\n1天\n台股盤前零股下週一改9點開盤，制度調整五個重點。"
SOURCE = {
    "platform": "threads",
    "permalink": "https://www.threads.com/@andregodoy251/post/DgmsQmNmrCB",
}
NOTICE_URL = "https://www.threads.com/@megstock2023/post/Dgo57I4GFiv"
NOTICE = "防詐提醒，請認明本人帳號 @megstock2023\n最近冒用我名義的假帳號越來越多。\n目前發現的假帳號：\n❌ @andregodoy251"


def test_header_mismatch_without_blacklist_or_crime_inference():
    r = check_repost(POST, SOURCE)
    assert r["status"] == "author_mismatch"
    assert r["source_author"] == "@andregodoy251"
    assert r["claimed_author"] == "@megstock2023"
    assert r["evidence"] == []
    assert (
        check_repost(POST, {"permalink": "https://www.threads.com/@megstock2023/post/abc"})[
            "status"
        ]
        == "own_header"
    )
    assert (
        check_repost("股市資訊，提到 @megstock2023 1天後會更新", SOURCE)["status"] == "not_detected"
    )


def test_ocr_preserves_ambiguity_and_matches_expiring_public_notice(tmp_path):
    now = [1000]
    store = IntelligenceStore(tmp_path / "i.db", clock=lambda: now[0])
    register_notice(store, NOTICE_URL, NOTICE)
    text = "【圖片 OCR 辨識文字，請核對】\n@  andregodoy251 1%\n\n" + POST
    r = check_repost(text, store=store)
    assert r["status"] == "author_notice"
    assert r["author_source"] == "text_candidate"
    assert r["evidence"][0]["url"] == NOTICE_URL
    assert "原作者聲明" in r["notice"]
    now[0] += 86401
    assert check_repost(text, store=store)["status"] == "author_mismatch"


def test_notice_requires_threads_author_and_explicit_negative_line(tmp_path):
    import pytest

    store = IntelligenceStore(tmp_path / "i.db")
    with pytest.raises(ValueError):
        register_notice(store, "https://example.com/@meg/post/x", NOTICE)
    with pytest.raises(ValueError):
        register_notice(store, NOTICE_URL, "我不是假帳號。感謝 @someone 分享")


def test_link_and_ocr_analysis_surface_source_notice_without_llm(tmp_path):
    import httpx

    from sentinel.public_intelligence import PublicIntelligence

    store = IntelligenceStore(tmp_path / "i.db")
    register_notice(store, NOTICE_URL, NOTICE)

    def response(request):
        if request.url.host == "www.threads.com":
            return httpx.Response(
                200,
                text='<meta property="og:description" content="' + POST + '">',
                headers={"content-type": "text/html"},
            )
        return httpx.Response(200, json={"code": 1, "result": {"phishing_site": "0"}})

    engine = PublicIntelligence(
        {}, client=httpx.Client(transport=httpx.MockTransport(response)), store=store
    )
    linked = engine.analyze(SOURCE["permalink"])
    assert linked["level"] == "high"
    assert linked["repost_check"]["status"] == "author_notice"
    assert (
        next(a for a in linked["account_entities"] if a["handle"] == "megstock2023")["role"]
        == "quoted_author"
    )
    assert NOTICE_URL in str(linked["repost_check"]["evidence"])
    ocr = engine.analyze("@ andregodoy251 1%\n" + POST)
    assert ocr["level"] == "medium"
    assert ocr["repost_check"]["author_source"] == "text_candidate"
    assert "不能只靠截圖" in ocr["summary"]
