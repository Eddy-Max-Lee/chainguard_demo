"use strict";
const $ = (id) => document.getElementById(id);
const base = new URL("./api/", window.location.href);
let activeMode = "general",
  busy = false,
  analysis = null,
  transcript = [];
const example =
  "【防詐 Demo｜純屬虛構】\nAI 量化套利，每日穩定收益 3%，保證獲利、本金安全！\n今天只剩最後 10 個名額，網路投資老師提供專屬收款地址，要求先繳稅才能出金。請保密，不要告訴親友。\n測試連結：https://example.com/demo-investment";

function node(tag, text, className) {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (className) e.className = className;
  return e;
}
function notice(text) {
  $("notice").hidden = !text;
  $("notice").textContent = text;
}
function setBusy(value, action) {
  busy = value;
  $("check-button").disabled = value;
  $("send").disabled = value;
  $("clear").disabled = value;
  $("example").disabled = value;
  $("check-button").textContent =
    value && action === "check" ? "正在查詢與分析，請稍候…" : "幫我看一下 ↗";
  $("send").textContent = value && action === "chat" ? "…" : "↑";
  $("chat-status").textContent = value
    ? "正在處理，AI 回覆通常需要 10–40 秒…"
    : "訊息會傳送至 AI 服務。請勿提供帳密、OTP 或私鑰。";
  document.body.classList.toggle("is-busy", value);
}
async function api(path, body, method) {
  const options = {
    method: method || (body === undefined ? "GET" : "POST"),
    headers: { "X-ChainGuard-Request": "1" },
    credentials: "same-origin",
  };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const controller = new AbortController();
  options.signal = controller.signal;
  const timeout = setTimeout(() => controller.abort(), 110000);
  try {
    const response = await fetch(
      new URL(path.replace(/^\//, ""), base),
      options,
    );
    if (!response.headers.get("content-type")?.includes("application/json")) {
      throw new Error(response.status === 429
        ? "使用較頻繁，請稍後再試；你仍可查看下方官方求助資源。"
        : "服務暫時無法回應，請稍後重試。");
    }
    const data = await response.json();
    if (!response.ok)
      throw new Error(
        typeof data.detail === "string"
          ? data.detail
          : "請檢查輸入長度與必填欄位，再重新送出。",
      );
    return data;
  } catch (error) {
    if (error.name === "AbortError")
      throw new Error("等待逾時，請稍後重試；不需要重複連續送出。");
    if (error instanceof TypeError || error instanceof SyntaxError)
      throw new Error("連線暫時中斷，請稍後再試。");
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}
async function task(action, work) {
  if (busy) return;
  setBusy(true, action);
  notice("");
  try {
    await work();
  } catch (error) {
    notice(error.message || "連線暫時中斷，請稍後重試。");
  } finally {
    setBusy(false);
  }
}
function renderAnalysis(data) {
  analysis = data;
  $("result-empty").hidden = true;
  $("result").hidden = false;
  $("result-mode").textContent =
    data.mode === "llm" ? `AI 分析 · ${data.model}` : "規則式備援 · 非 AI";
  $("result-badge").textContent = {
    high: "建議暫停並查證",
    medium: "需要進一步查證",
    unknown: "資訊尚不足",
  }[data.level];
  $("result-badge").className = `result-badge ${data.level}`;
  $("result-title").textContent = data.title;
  $("result-summary").textContent = data.summary;
  $("result-notice").textContent = data.notice;
  $("content-note").textContent = {
    pasted_text: "分析範圍：你貼上的文字；未分析圖片。",
    link_only: "分析範圍：僅查詢連結標籤，未讀取原文。",
    public_threads_metadata:
      "分析範圍：Threads 公開描述；可能不含全文、圖片或留言。",
    original_unavailable: "尚未取得原文；目前只能接續待查線索，請補上公開貼文內容。",
  }[data.content_status];
  $("signals").replaceChildren();
  for (const signal of data.signals || []) {
    const row = node("div", undefined, "signal");
    row.append(node("span", "!", "signal-icon"));
    const content = node("div");
    content.append(
      node("strong", signal.label),
      node("p", `「${signal.quote}」`),
    );
    row.append(content);
    $("signals").append(row);
  }
  if (!data.signals?.length)
    $("signals").append(
      node(
        "p",
        "目前沒有足夠的文字依據可列出訊號；這不代表安全。",
        "no-signal",
      ),
    );
  $("links").replaceChildren();
  $("links-section").hidden = !(data.links?.length || data.addresses?.length);
  for (const link of [...(data.links || []), ...(data.addresses || [])]) {
    const row = node("div", undefined, "link-result");
    row.append(
      node("code", link.url || link.address),
      node("span", link.provider || "GoPlus", "provider"),
    );
    if (link.format_label) row.append(node("p", link.format_label, "small-note"));
    row.append(
      node(
        "p",
        link.notice ||
          (link.flags?.length
            ? `命中地址風險標籤：${link.flags.join(", ")}`
            : link.status === "ok"
              ? "未命中已知地址標籤，不代表安全。"
              : "地址情報未取得。"),
      ),
    );
    if (link.status === "flagged" || link.flags?.length)
      row.classList.add("flagged");
    $("links").append(row);
  }
  $("gaps").replaceChildren(
    ...(data.data_gaps || []).map((text) => node("p", `ℹ ${text}`, "data-gap")),
  );
  $("pending-section").hidden = !data.pending_checks?.length;
  $("pending-checks").replaceChildren(
    ...(data.pending_checks || []).map((text) => node("li", text)),
  );
  $("final-summary-section").hidden = !data.final_summary;
  $("final-summary").textContent = data.final_summary || "";
  const fact = data.fact_check;
  $("fact-section").hidden = !fact;
  $("fact-sources").replaceChildren();
  $("fact-feedback").textContent = fact?.feedback || "";
  $("fact-scores").textContent = "";
  if (fact) {
    const verdicts = {supported:"證據支持", mostly_supported:"證據大致支持", mixed:"證據並存",
      mostly_refuted:"證據大致反駁", refuted:"證據反駁", insufficient_evidence:"證據不足"};
    $("fact-status").textContent = fact.notice || (fact.status === "completed"
      ? `vTaiwan 服務判斷：${verdicts[fact.verdict] || "證據不足"}。`
      : "事實查核尚未完成。");
    if (fact.status === "completed") {
      $("fact-scores").textContent =
        `證據支持分數：${fact.factuality ?? "未知"}（不是真實機率）；信心分數：${fact.confidence ?? "未知"}。`;
      if (fact.reported_verdict && fact.reported_verdict !== fact.verdict)
        $("fact-scores").textContent += `服務原判：${verdicts[fact.reported_verdict] || "未分類"}；因證據或信心不足，仍列為證據不足。`;
    }
    for (const source of fact.sources || []) {
      try {
        const u = new URL(source.url);
        if (u.protocol !== "https:" || u.username || u.password) continue;
        const label = source.type === "cofacts_human" ? "人工查核／引用來源" : "AI 查核／引用來源";
        const a = node("a", `${label} · ${u.hostname} ↗`);
        a.href = u.href; a.target = "_blank"; a.rel = "noopener noreferrer";
        $("fact-sources").append(a);
      } catch (_) { /* Invalid external evidence URLs are never rendered. */ }
    }
  }
}

function leaveCase() {
  $("continuation-note").hidden = true;
  if (new URLSearchParams(location.hash.slice(1)).has("case")) {
    history.replaceState(null, "", location.pathname + location.search);
  }
}

function restoreState(state) {
  if (state.analysis) {
    renderAnalysis(state.analysis);
    $("post").value = state.original_text ?? state.analysis.analyzed_text ?? "";
    $("post").dispatchEvent(new Event("input"));
  }
  transcript = state.messages || [];
  renderHistory(transcript);
}
function message(role, content, mode, source) {
  const e = node("div", undefined, `message ${role}`);
  e.append(
    node(
      "span",
      source === "threads"
        ? (role === "user" ? "Threads 上的提問" : "ChainGuard · Threads 公開回覆")
        : role === "user"
        ? "你"
        : mode === "rules_fallback"
          ? "一般支持資訊 · 非 AI"
          : mode === "safety_response"
            ? "安全支持"
            : mode === "grounded_information"
              ? "已核對的法律求助資訊"
              : mode === "scripted"
                ? "ChainGuard"
                : "ChainGuard · AI",
    ),
  );
  e.append(node("p", content));
  $("messages").append(e);
  $("messages").scrollTop = $("messages").scrollHeight;
}
function renderHistory(messages) {
  if (!messages?.length) return;
  $("messages").replaceChildren();
  for (const m of messages) message(m.role, m.content, m.mode, m.source);
}
function addSources(sources) {
  if (!sources?.length) return;
  const list = node("div", undefined, "message-sources");
  list.append(node("span", "可自行查證的官方資源："));
  for (const source of sources) {
    // Links only originate from our curated resource register, never model-generated text.
    const u = new URL(source.url);
    if (
      !["www.npa.gov.tw", "www.laf.org.tw", "wellbeing.mohw.gov.tw"].includes(
        u.hostname,
      )
    )
      continue;
    const a = node("a", source.title + " ↗");
    a.href = source.url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    list.append(a);
  }
  $("messages").append(list);
  $("messages").scrollTop = $("messages").scrollHeight;
}
$("post").addEventListener("input", () => {
  $("count").textContent = `${$("post").value.length.toLocaleString()} / 8,000`;
});
$("example").addEventListener("click", () => {
  $("post").value = example;
  $("post").dispatchEvent(new Event("input"));
  $("post").focus();
});
$("check-form").addEventListener("submit", (e) => {
  e.preventDefault();
  task("check", async () => {
    const result = await api("analyze", { content: $("post").value.trim() });
    leaveCase();
    renderAnalysis(result);
    transcript = [];
    $("messages").replaceChildren();
    message(
      "assistant",
      "我已看過這次查核的風險摘要。你可以問我哪一點需要查證，也可以直接聊聊現在的感受，或一起整理求助步驟。",
      "scripted",
    );
    if (matchMedia("(max-width: 780px)").matches)
      $("result").scrollIntoView({ behavior: "smooth", block: "start" });
  });
});
document.querySelectorAll("[data-mode]").forEach((button) =>
  button.addEventListener("click", () => {
    activeMode = button.dataset.mode;
    document.querySelectorAll("[data-mode]").forEach((b) => {
      b.classList.toggle("active", b === button);
      b.setAttribute("aria-pressed", String(b === button));
    });
  }),
);
document.querySelectorAll("[data-suggestion]").forEach((button) =>
  button.addEventListener("click", () => {
    $("chat-input").value = button.dataset.suggestion;
    $("chat-input").focus();
  }),
);
$("chat-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const content = $("chat-input").value.trim();
  if (!content) return;
  task("chat", async () => {
    const reply = await api("chat", {
      message: content,
      mode: activeMode,
      region: $("region").value,
    });
    message("user", content);
    message("assistant", reply.reply, reply.mode);
    addSources(reply.sources);
    transcript.push(
      { role: "user", content },
      {
        role: "assistant",
        content: reply.reply,
        mode: reply.mode,
        model: reply.model,
      },
    );
    $("chat-input").value = "";
  });
});
$("download").addEventListener("click", () => {
  const data = {
    exported_at: new Date().toISOString(),
    notice: "本紀錄為風險初篩與 AI／一般支持資訊，不是律師意見或犯罪認定。",
    analysis,
    messages: transcript,
  };
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
  );
  const a = node("a");
  a.href = url;
  a.download = "chainguard-private-conversation.json";
  a.click();
  URL.revokeObjectURL(url);
});
$("clear").addEventListener("click", () =>
  task("clear", async () => {
    await api("session", undefined, "DELETE");
    leaveCase();
    analysis = null;
    transcript = [];
    $("post").value = "";
    $("post").dispatchEvent(new Event("input"));
    $("chat-input").value = "";
    $("result").hidden = true;
    $("result-empty").hidden = false;
    $("messages").replaceChildren();
    message(
      "assistant",
      "已清除本次私人會話。公開查核快照仍依七天期限保留。你可以重新貼上內容，或從現在最擔心的事開始。",
      "scripted",
    );
    try { await api("session", {}); }
    catch (_) { notice("內容已清除；新會話暫時無法建立，請稍後重新整理頁面。"); }
  }),
);
task("start", async () => {
  await api("session", {});
  const state = await api("session");
  restoreState(state);
  const caseId = new URLSearchParams(location.hash.slice(1)).get("case");
  if (caseId) {
    const resumed = await api("continue", { case_id: caseId });
    restoreState(resumed);
    $("continuation-note").hidden = false;
    $("continuation-time").textContent =
      `查核快照：${new Date(resumed.created_at * 1000).toLocaleString("zh-TW")}；連結有效至 ${new Date(resumed.expires_at * 1000).toLocaleString("zh-TW")}。情報可能已變動。`;
    $("chat-input").placeholder = "接著問這次查核，例如：這個地址的風險是什麼？";
    $("continuation-note").scrollIntoView({ block: "start" });
  }
});
