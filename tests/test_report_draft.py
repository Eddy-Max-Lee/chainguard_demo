from sentinel.report_draft import sources_for, support_reply, update_draft


def user(text):
    return {"role": "user", "content": text}


def test_complete_private_story_ready_without_personal_data():
    draft = update_draft(None, None, [user("我在LINE認識網友，對方要求解凍費，後來失聯。我已經銀行轉帳30000元。")])
    assert draft["ready"]
    assert not any(name in draft["missing_fields"] for name in ("name", "phone"))


def test_original_post_does_not_prove_user_paid():
    draft = update_draft(None, {"analyzed_text": "朋友在LINE遇到網友，已經轉帳30000元，對方要求解凍費。"}, [])
    assert "payment_status" in draft["missing_fields"]
    assert "payment_status" not in draft["fields"]


def test_no_payment_does_not_require_transaction():
    draft = update_draft(None, None, [user("我在LINE遇到網友要求解凍費，我還沒付款。")])
    assert draft["ready"]
    assert "payment" not in draft["missing_fields"]


def test_unknown_response_is_bound_to_pending_field():
    first = update_draft(None, None, [])
    next_draft = update_draft(first, None, [user("不知道")])
    assert next_draft["fields"]["contact"]["unknown"]
    assert next_draft["next_field"] != "contact"


def test_unknown_payment_status_not_asked_forever():
    first = update_draft(None, None, [user("我在LINE收到對方要求解凍費。")])
    second = update_draft(first, None, [user("我在LINE收到對方要求解凍費。"), user("不知道是否扣款")])
    assert second["fields"]["payment_status"]["unknown"]
    assert second["next_field"] != "payment_status"


def test_fabricated_value_is_rejected_even_with_real_quote():
    selection = {"fields": {"payment": {"value": "99999元", "quote": "我匯款30000元", "source": "user:0"}}}
    draft = update_draft(None, None, [user("我匯款30000元")], selection)
    assert "99999" not in str(draft)


def test_fabricated_quote_and_assistant_evidence_rejected():
    selection = {"fields": {"recipient": {"value": "詐騙帳號", "quote": "詐騙帳號", "source": "user:0"}}}
    draft = update_draft(None, None, [user("我很難過"), {"role": "assistant", "content": "詐騙帳號"}], selection)
    assert "recipient" not in draft["fields"]


def test_conflicting_payment_is_marked():
    first = update_draft(None, None, [user("我匯款30000元")])
    selection = {"fields": {"payment": {"value": "更正我匯款50000元", "quote": "更正我匯款50000元", "source": "user:1"}}}
    draft = update_draft(first, None, [user("我匯款30000元"), user("更正我匯款50000元")], selection)
    assert draft["fields"]["payment"]["conflict"]
    assert "30000" in draft["fields"]["payment"]["previous"]


def test_invalid_model_shape_is_safe_and_cache_idempotent():
    draft = update_draft(None, None, [user("我很難過")], {"fields": ["bad"]})
    assert not draft["ready"]
    assert update_draft(draft, None, [user("我很難過")], None) == draft


def test_sources_exclude_assistant_threads_and_personal_fields():
    sources = sources_for(None, [user("姓名：測試姓名"), {"role": "assistant", "content": "assistant secret"}, {"role": "user", "source": "threads", "content": "public story"}])
    assert "測試姓名" not in str(sources)
    assert "assistant secret" not in str(sources)
    assert "public story" not in str(sources)


def test_support_has_one_question_and_keeps_emotional_priority():
    draft = update_draft(None, None, [])
    result = support_reply({"reply": "先保存資料。你付款了嗎？", "mode": "llm"}, draft, "接下來呢", "general")
    assert result["reply"].count("？") == 1
    emotional = {"reply": "先讓自己休息一下。", "mode": "llm"}
    assert support_reply(emotional, draft, "我很自責", "emotional") == emotional


def test_ready_notice_is_a_draft_not_official_filing():
    draft = update_draft(None, None, [user("我在LINE遇到網友要求解凍費，我還沒付款。")])
    result = support_reply({"reply": "可以保存紀錄。", "mode": "grounded_information"}, draft, "怎麼報案", "legal")
    assert "生成報案查核報告" in result["reply"]
    assert "草稿" in result["reply"]


def test_unrelated_negation_does_not_change_paid_status():
    draft = update_draft(None, None, [user("我在LINE遇到網友要求解凍費。我已經轉帳30000元，但對方沒有回覆。")])
    assert draft["ready"]
    assert draft["fields"]["payment_status"]["value"] == "已付款"
    assert "payment" in draft["fields"]


def test_third_party_and_hypothetical_status_not_personal_payment():
    for text in ("朋友已經轉帳30000元", "如果我已經轉帳30000元怎麼辦"):
        selected = {"fields": {"payment_status": {"value": text, "quote": text, "source": "user:0"}}}
        draft = update_draft(None, None, [user(text)], selected)
        assert "payment_status" not in draft["fields"]


def test_same_amount_wider_quote_not_a_conflict():
    first = update_draft(None, None, [user("我匯款30000元")])
    text = "我透過銀行匯款30000元"
    draft = update_draft(first, None, [user("我匯款30000元"), user(text)], {"fields": {"payment": {"value": text, "quote": text, "source": "user:1"}}})
    assert not draft["fields"]["payment"].get("conflict")


def test_marketing_deadline_never_becomes_incident_time_or_field_copy():
    text = "今天只剩最後10個名額，保證獲利！LINE帳號：teacher123，對方要求先繳稅才能出金。"
    draft = update_draft(None, {"analyzed_text": text}, [])
    assert "occurred_at" not in draft["fields"]
    assert draft["fields"]["contact"]["value"] == "LINE；teacher123"
    assert "10個名額" not in draft["fields"]["incident"]["value"]
    assert "保證獲利" not in draft["fields"]["contact"]["value"]
    assert "稅金" in draft["fields"]["incident"]["value"]
    assert draft["fields"]["incident"]["quote"] == text


def test_fields_are_neutral_type_specific_facts_with_separate_quotes():
    text = "我昨天透過LINE認識對方，帳號是abc_teacher。我今天透過銀行轉帳30000元，對方要求解凍費，後來失聯。我保留對話截圖和付款憑證。"
    fields = update_draft(None, None, [user(text)])["fields"]
    assert fields["contact"]["value"] == "LINE；abc_teacher"
    assert fields["occurred_at"]["value"] == "昨天；今天"
    assert fields["payment_status"]["value"] == "已付款"
    assert fields["payment"]["value"] == "銀行轉帳；30000元"
    assert fields["evidence"]["value"] == "對話截圖、付款憑證／明細"
    assert "我今天透過" not in fields["payment"]["value"]
    assert fields["payment"]["quote"] == text
    assert "已付款，付款資料：銀行轉帳；30000元。" in fields["incident"]["value"]


def test_model_rephrasing_cannot_invent_amount_or_promote_marketing_date():
    text = "今天只剩10個名額。我昨天銀行轉帳30000元。"
    chosen = {"fields": {"payment": {"value": "銀行轉帳99999元", "quote": text, "source": "user:0"}, "occurred_at": {"value": "今天", "quote": text, "source": "user:0"}}}
    fields = update_draft(None, None, [user(text)], chosen)["fields"]
    assert fields["payment"]["value"] == "銀行轉帳；30000元"
    assert fields["occurred_at"]["value"] == "昨天"


def test_receiving_information_identifiers_only_and_missing_stays_blank():
    address = "0x" + "12" * 20
    txid = "0x" + "ab" * 32
    text = f"對方給的收款地址是{address}，交易編號：{txid}，很急很害怕。"
    fields = update_draft(None, None, [user(text)])["fields"]
    assert fields["recipient"]["value"] == address
    assert fields["reference"]["value"] == txid
    assert "occurred_at" not in fields
    assert "payment_status" not in fields


def test_original_incident_keeps_third_party_qualification_in_merged_sources():
    draft = update_draft(None, {"analyzed_text": "朋友被要求先繳稅才能出金。"}, [user("我還沒付款。")])
    incident = draft["fields"]["incident"]
    assert incident["source"] == "multiple"
    assert "原文描述" in incident["value"]
    assert "使用者補充" in incident["value"]
    assert "我被要求" not in incident["value"]


def test_comma_amount_is_not_split_and_future_evidence_not_inventoried():
    fields = update_draft(None, None, [user("我昨天銀行轉帳30,000元。我打算保留對話截圖，但還沒有截圖。")])["fields"]
    assert fields["payment"]["value"] == "銀行轉帳；30,000元"
    assert "evidence" not in fields
