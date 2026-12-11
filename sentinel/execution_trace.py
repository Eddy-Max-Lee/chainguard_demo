"""Reconstruct an evidence data-flow DAG; never pretend historical results are timing logs."""

from .intelligence_store import canonical_url


def build_execution_trace(task, observations=()):
    result = task.get("result") or {}
    nodes, edges = [], []

    def node(identity, title, kind, column, value="", status="recorded", data=None):
        nodes.append(
            {
                "id": identity,
                "title": title,
                "kind": kind,
                "column": column,
                "value": str(value or ""),
                "status": status,
                "data": data or {},
            }
        )
        return identity

    def edge(source, target, label=""):
        if source and target:
            edges.append({"source": source, "target": target, "label": label})

    evidence = result.get("input_evidence") or {}
    ocr = result.get("ocr") or {}
    images = evidence.get("images") or []
    # Threads observations retain an OCR/vision summary even without an upload receipt.
    if not images and ocr:
        images = [
            {
                "status": ocr.get("status", "not_recorded"),
                "engine": ocr.get("engine"),
                "summary": ocr,
                "text": ocr.get("text", ""),
            }
        ]
    content = task.get("content", "")
    text = evidence.get("submitted_text", content)
    root = node(
        "input",
        "查核輸入",
        "input",
        0,
        task.get("value"),
        data={"sources": task.get("sources", []), "content_status": result.get("content_status")},
    )
    merged = node(
        "input:merged",
        "整合文字／圖片辨識結果",
        "merge",
        3,
        result.get("analyzed_text") or evidence.get("analyzed_text") or content,
        data={
            "analyzed_text": result.get("analyzed_text") or evidence.get("analyzed_text") or content
        },
    )
    if text:
        text_id = node(
            "input:text",
            "文字輸入／公開貼文",
            "input",
            1,
            text,
            data={"text": text, "provenance": "saved_input" if evidence else "historical_content"},
        )
        edge(root, text_id, "文字分支")
        edge(text_id, merged, "保留原文")
    if evidence.get("additional_text"):
        followup = node(
            "input:additional",
            "公開追問補充文字",
            "input",
            1,
            evidence["additional_text"],
            data={"text": evidence["additional_text"]},
        )
        edge(root, followup, "補充文字分支")
        edge(followup, merged)
    for index, image in enumerate(images):
        image_id = node(
            f"input:image:{index}",
            f"圖片輸入 {index + 1}",
            "image",
            1,
            "已保存辨識證據；未保存原圖",
            image.get("status", "not_recorded"),
            {"included": image.get("included"), "source": "saved_image_evidence"},
        )
        read_id = node(
            f"image:read:{index}",
            image.get("engine") or ocr.get("engine") or "圖片辨識（引擎未留存）",
            "gap"
            if not image.get("engine") and not ocr.get("engine")
            else "tool"
            if "tesseract" in str(image.get("engine") or ocr.get("engine")).lower()
            else "model",
            2,
            image.get("text") or ocr.get("notice"),
            image.get("status", "not_recorded"),
            {"input": {"image_index": index + 1}, "output": image, "summary": ocr},
        )
        edge(root, image_id, "圖片分支")
        edge(image_id, read_id, "視覺／OCR")
        if image.get("included") is not False:
            edge(read_id, merged, "納入辨識結果" if image.get("text") else "僅有辨識摘要")
        else:
            edge(read_id, "integration", "圖片未納入文字；保留限制")
    if not text and not images:
        edge(root, merged, "未留存輸入模態")

    extraction = node(
        "extraction",
        "實體抽取清單",
        "extract",
        4,
        "逐一展開網址、錢包、名稱、帳號與話術",
        data={"provenance": "retained_result" if result else "historical_observations"},
    )
    edge(merged, extraction)
    integration = node(
        "integration",
        "規則融合／模型與工具結果整合",
        "integration",
        9,
        result.get("summary") or task.get("summary"),
        "recorded" if result else "not_recorded",
        {
            "method": "規則式風險融合；接收已留存的模型與工具輸出，非額外 LLM 呼叫",
            "level": result.get("level", task.get("level", task.get("status"))),
            "summary": result.get("summary") or task.get("summary"),
            "data_gaps": result.get("data_gaps", []),
        },
    )
    output = node(
        "output",
        "最終結論與建議",
        "output",
        10,
        result.get("final_summary")
        or task.get("final_summary")
        or result.get("summary")
        or task.get("summary"),
        "recorded" if result else "not_recorded",
        {
            "final_summary": result.get("final_summary") or task.get("final_summary"),
            "notice": result.get("notice"),
        },
    )
    edge(integration, output)

    semantic = None
    if result.get("mode") or result.get("model"):
        semantic = node(
            "model:semantic",
            "語意分析模型"
            if result.get("mode") == "llm"
            else "歷史情報快取復用"
            if result.get("mode") == "cached_intelligence"
            else "語意規則備援",
            "model"
            if result.get("mode") == "llm"
            else "cache"
            if result.get("mode") == "cached_intelligence"
            else "rule",
            4,
            result.get("model") or result.get("mode"),
            result.get("mode", "not_recorded"),
            {
                "model": result.get("model"),
                "mode": result.get("mode"),
                "input": merged,
                "output": result.get("semantic_analysis")
                or {"notice": "舊紀錄未獨立保存原始分析輸出；最終摘要與合併訊號不可歸因於此模型。"},
                "cache": result.get("cache"),
            },
        )
        edge(merged, semantic, "分析整合內容")
        edge(semantic, integration, "已保存分析輸出／模式")

    links = list(result.get("links") or [])
    wallets = list(result.get("addresses") or [])

    def identity(kind, value):
        if kind == "url":
            return kind, canonical_url(value) or value
        return kind, value.lower() if isinstance(value, str) and value.startswith("0x") else value

    seen = {identity("url", link.get("url")) for link in links} | {
        identity("wallet", wallet.get("address")) for wallet in wallets
    }
    for observed in observations:
        pair = (observed.get("kind"), observed.get("value"))
        normalized = identity(*pair)
        if normalized in seen:
            continue
        seen.add(normalized)
        if pair[0] == "url":
            links.append({"url": pair[1], "_observation": observed})
        elif pair[0] == "wallet":
            wallets.append({"address": pair[1], "_observation": observed})

    for index, link in enumerate(links):
        entity = node(
            f"entity:url:{index}",
            "網址／網域",
            "entity",
            5,
            link.get("url"),
            data={"extracted": link.get("url"), "observed": link.get("_observation")},
        )
        edge(extraction, entity, "抽取網址")
        local = link.get("tw_lists")
        provider = link.get("provider", "")
        # Local-only domain rows did not call GoPlus; provider identifies this route.
        has_vendor = not link.get("_observation") and ("GoPlus" in provider or not local)
        if has_vendor:
            check = node(
                f"check:url:{index}:goplus",
                provider or "網址安全查核",
                "tool",
                6,
                link.get("url"),
                link.get("status", "not_recorded"),
                {
                    "input": {"url": link.get("url")},
                    "output": {k: v for k, v in link.items() if k != "tw_lists"},
                },
            )
            edge(entity, check, "網址安全求證")
            edge(check, integration)
        if local:
            check = node(
                f"check:url:{index}:local",
                local.get("provider") or "台灣涉詐網址清單",
                "tool",
                6,
                link.get("url"),
                local.get("status", "not_recorded"),
                {"input": {"url": link.get("url")}, "output": local},
            )
            edge(entity, check, "本機清單比對")
            edge(check, integration)
        if not has_vendor and not local:
            missing = node(
                f"check:url:{index}:missing",
                "求證結果未留存",
                "gap",
                6,
                link.get("url"),
                "not_recorded",
                {"observation": link.get("_observation")},
            )
            edge(entity, missing)
            edge(missing, integration)

    for index, wallet in enumerate(wallets):
        entity = node(
            f"entity:wallet:{index}",
            "錢包地址",
            "entity",
            5,
            wallet.get("address"),
            data={
                "extracted": wallet.get("address"),
                "chain": wallet.get("kind"),
                "observed": wallet.get("_observation"),
            },
        )
        edge(extraction, entity, "抽取地址")
        status = (
            "not_recorded" if wallet.get("_observation") else wallet.get("status", "not_recorded")
        )
        check = node(
            f"check:wallet:{index}",
            "求證結果未留存"
            if wallet.get("_observation")
            else wallet.get("provider") or "錢包格式／安全查核",
            "gap" if wallet.get("_observation") else "tool",
            6,
            wallet.get("address"),
            status,
            {
                "input": {"address": wallet.get("address"), "kind": wallet.get("kind")},
                "output": wallet,
            },
        )
        edge(entity, check, "個別地址求證")
        edge(check, integration)

    def search_branch(group, entities, check, query_ids_field, source_ids_field, findings_field):
        entity_nodes = {}
        for index, item in enumerate(entities):
            entity = node(
                f"entity:{group}:{index}",
                "公開帳號" if group == "account" else "名稱／機構／專有名詞",
                "entity",
                5,
                item.get("handle") or item.get("mention") or item.get("name") or item.get("value"),
                data={"extracted": item},
            )
            entity_nodes[item.get("id")] = entity
            edge(extraction, entity, "抽取帳號" if group == "account" else "抽取名稱")
            raw_entities = (result.get("semantic_analysis") or {}).get(
                "account_entities" if group == "account" else "named_entities", []
            )
            if semantic and any(
                (raw.get("handle") or raw.get("mention") or raw.get("name"))
                == (item.get("handle") or item.get("mention") or item.get("name"))
                for raw in raw_entities
            ):
                edge(semantic, entity, "已保存的模型抽取結果")
        queries = check.get("queries") or []
        used = set()
        source_links = {}
        for index, query in enumerate(queries):
            ids = query.get(query_ids_field, [])
            ids = ids if isinstance(ids, list) else [ids]
            parents = [entity_nodes[i] for i in ids if i in entity_nodes]
            if not parents:
                continue
            used.update(ids)
            query_node = node(
                f"query:{group}:{index}",
                f"{check.get('provider') or 'Tavily'} 搜尋",
                "tool",
                6,
                query.get("query"),
                query.get("status", "not_recorded"),
                {"input": query, "provider": check.get("provider"), "cache": check.get("cache")},
            )
            for parent in parents:
                edge(parent, query_node, "此實體的搜尋詞")
            for source_index, source in enumerate(check.get("sources") or []):
                if set(source.get(source_ids_field) or []) & set(ids):
                    source_links.setdefault(source_index, []).append(query_node)
            edge(query_node, integration, "搜尋狀態")
        evidence_nodes = []
        for index, parents in source_links.items():
            source = check["sources"][index]
            source_node = node(
                f"source:{group}:{index}",
                "搜尋來源證據",
                "evidence",
                7,
                source.get("title") or source.get("url"),
                data={"output": source},
            )
            evidence_nodes.append(source_node)
            for parent in parents:
                edge(parent, source_node, "同實體來源；未留存逐查詢歸屬")
        if evidence_nodes:
            synth = node(
                f"model:{'search' if group == 'name' else 'account'}",
                "名稱證據綜整／模型或備援" if group == "name" else "帳號證據綜整／模型或備援",
                "model",
                8,
                check.get("notice"),
                "recorded",
                {
                    "model_execution": "未留存獨立模型呼叫日誌，不推定使用模型或備援",
                    "output": check.get(findings_field, []),
                    "status": check.get("status"),
                    "inference": check.get("inference"),
                    "cached": check.get("cached", False),
                    "cache": check.get("cache", {}),
                },
            )
            for parent in evidence_nodes:
                edge(parent, synth, "來源交叉比對")
            edge(synth, integration, "已保存綜整結果")
        for index, item in enumerate(entities):
            if item.get("id") in used:
                continue
            unqueried = node(
                f"check:{group}:{index}:skipped",
                "此實體未留存搜尋請求",
                "gap",
                6,
                item.get("handle") or item.get("mention") or item.get("name"),
                check.get("status", "not_recorded") if not queries else "not_checked",
                {
                    "extracted": item,
                    "search_status": check.get("status"),
                    "notice": check.get("notice"),
                },
            )
            edge(entity_nodes[item.get("id")], unqueried)
            edge(unqueried, integration)

    search_branch(
        "name",
        result.get("named_entities") or [],
        result.get("search_check") or {},
        "entity_id",
        "entity_ids",
        "findings",
    )
    search_branch(
        "account",
        result.get("account_entities") or (result.get("account_check") or {}).get("accounts") or [],
        result.get("account_check") or {},
        "account_ids",
        "account_ids",
        "assessments",
    )

    for index, signal in enumerate(result.get("signals") or []):
        entity = node(
            f"entity:signal:{index}",
            signal.get("label") or signal.get("name") or "風險話術",
            "signal",
            5,
            signal.get("quote"),
            data={"output": signal},
        )
        if signal.get("name") == "account_provenance" and result.get("repost_check"):
            # Source provenance is computed after semantic analysis.
            for saved_node in nodes:
                if saved_node["id"] == entity:
                    saved_node["column"] = 7
            edge("check:repost", entity, "原作者查證訊號")
        elif result.get("semantic_analysis"):
            edge(semantic or extraction, entity, "已保存分析訊號")
        else:
            edge(extraction, entity, "已保存訊號；產生階段未留存")
        edge(entity, integration, "風險訊號")
    if result.get("fact_check"):
        fact = result["fact_check"]
        check = node(
            "check:fact",
            fact.get("provider") or "事實查核",
            "tool",
            6,
            fact.get("notice") or fact.get("verdict"),
            fact.get("status", "not_recorded"),
            {"input": {"text": result.get("analyzed_text") or content}, "output": fact},
        )
        edge(merged, check, "整體主張求證；非逐網址")
        edge(check, integration)
    if result.get("repost_check"):
        check = node(
            "check:repost",
            "原作者／轉貼來源查證",
            "tool",
            6,
            result["repost_check"].get("notice"),
            result["repost_check"].get("status", "not_recorded"),
            {"input": result.get("public_source"), "output": result["repost_check"]},
        )
        edge(merged, check, "來源與署名核對")
        edge(check, integration)
    if (
        not links
        and not wallets
        and not result.get("named_entities")
        and not result.get("account_entities")
        and not (result.get("account_check") or {}).get("accounts")
        and not result.get("signals")
    ):
        empty = node(
            "extraction:empty",
            "未留存抽取項目" if not result else "無已保存抽取實體",
            "gap",
            5,
            status="not_recorded" if not result else "empty",
        )
        edge(extraction, empty)
        edge(empty, integration)
    next(n for n in nodes if n["id"] == "extraction")["data"]["output"] = {
        "entities": [
            {"id": n["id"], "type": n["title"], "value": n["value"]}
            for n in nodes
            if n["kind"] in {"entity", "signal"}
        ]
    }
    return {
        "nodes": nodes,
        "edges": edges,
        "notice": "依已保存證據重建的資料流；分支表示資料依賴，非執行時間或並行排程紀錄。沒有留存的求證與模型呼叫不推定已執行。",
    }
