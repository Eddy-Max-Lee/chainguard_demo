"use strict";
const $ = (id) => document.getElementById(id);
const base = new URL("./api/", window.location.href);
let activeMode = "emotional",
  busy = false,
  analysis = null,
  transcript = [],
  verifiedTx = null,
  autoFilledPolice = {},
  evidenceImages = [],
  reportRendering = false,
  evidencePending = Promise.resolve(),
  evidenceGeneration = 0;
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
// 錯誤顯示在使用者剛操作的位置旁邊，而不是頁面最上方
function showError(action, text) {
  if (action === "check") {
    $("form-error").textContent = text;
    $("form-error").hidden = false;
    $("form-error").scrollIntoView({ behavior: "smooth", block: "center" });
  } else if (action === "ocr") {
    $("image-ocr-status").textContent = "";
    $("ocr-error").textContent = text;
    $("ocr-error").hidden = false;
  } else if (action === "chat") {
    $("chat-status").textContent = text;
    $("chat-status").classList.add("is-error");
  } else if (["lookup", "tx", "flag", "appeal", "appeal-status"].includes(action)) {
    const target = $(action + "-error");
    target.textContent = text;
    target.hidden = false;
  } else {
    notice(text);
  }
}
function clearErrors() {
  notice("");
  for (const id of [
    "ocr-error",
    "lookup-error",
    "tx-error",
    "flag-error",
    "appeal-error",
    "appeal-status-error",
  ])
    $(id).hidden = true;
  $("form-error").hidden = true;
  $("chat-status").classList.remove("is-error");
}
function setBusy(value, action) {
  busy = value;
  for (const id of [
    "image-input",
    "image-add",
    "image-ocr-button",
    "image-remove",
    "lookup-button",
    "tx-button",
    "tx-example",
    "flag-button",
    "appeal-button",
    "appeal-status-button",
  ])
    $(id).disabled = value;
  $("lookup-button").textContent =
    value && action === "lookup" ? "查詢中…" : "查詢";
  $("tx-button").textContent =
    value && action === "tx" ? "查證中…" : "查證並帶入";
  $("check-button").disabled = value;
  $("send").disabled = value;
  $("clear").disabled = value;
  $("example").disabled = value;
  $("check-button").textContent =
    value && action === "check" ? "正在查詢與分析，請稍候…" : "開始查核";
  $("send").textContent = value && action === "chat" ? "…" : "↑";
  if (!$("chat-status").classList.contains("is-error"))
    $("chat-status").textContent = value
      ? action === "ocr" ? "正在辨識圖片文字…" : "正在處理，AI 回覆通常需要 10–40 秒…"
      : "訊息會傳送至 AI 服務。";
  document.body.classList.toggle("is-busy", value);
}
async function api(path, body, method, timeoutMs = 110000) {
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
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(
      new URL(path.replace(/^\//, ""), base),
      options,
    );
    if (!response.headers.get("content-type")?.includes("application/json")) {
      throw new Error(
        response.status === 429
          ? "使用較頻繁，請稍後再試；你仍可查看下方官方求助資源。"
          : "服務暫時無法回應，請稍後重試。",
      );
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
  clearErrors();
  try {
    await work();
  } catch (error) {
    showError(action, error.message || "連線暫時中斷，請稍後重試。");
  } finally {
    setBusy(false);
  }
}
// ── 殺豬盤階段進度條 ─────────────────────────────
// 若後端回傳 data.scam_stages（建議做法，見 HANDOFF.md），直接使用；
// 否則前端用關鍵字從「訊號＋原文」推測，作為備援。
// 文案（label / caption / headline / advice / action）都在這裡改。
const SCAM_STAGES = [
  {
    id: "trust",
    label: "先交朋友",
    caption: "老師・群組・網戀",
    keywords: ["帶單", "免費課程", "請保密", "不要告訴親友"],
    headline: "內容可能涉及建立信任的模式，請先核對對方身分。",
    advice:
      "這是最容易抽身的時候。先別加入私人群組、別下載對方給的 App，也別讓「保密」把你和家人隔開。",
    // 感情詐騙（網戀）套路：命中這組關鍵字時，改用這段文案
    romance: {
      tag: "感情詐騙",
      keywords: [
        "交友軟體",
        "交友",
        "網戀",
        "寶貝",
        "親愛的",
        "老公",
        "老婆",
        "愛你",
        "想你",
        "喜歡你",
        "喜歡我",
        "交往",
        "在一起",
        "早安",
        "晚安",
        "報備",
        "自拍",
        "生活照",
        "視訊",
        "見面",
        "結婚",
        "我們的未來",
        "一起規劃",
        "國外工作",
        "外派",
        "軍醫",
        "維和",
        "鑽油",
        "叔叔",
        "內線",
      ],
      headline: "內容可能與感情詐騙的建立信任模式相似，仍需查證。",
      advice:
        "感情詐騙常和投資詐騙接在一起。愛情和投資一扯在一起，就是該停下來的時候。",
      signs: [
        "在交友軟體、社群或「傳錯訊息」認識",
        "很快就叫你寶貝、說很喜歡你、想跟你交往或結婚",
        "很積極主動報備行程、常傳自拍或生活照，讓你覺得很熟",
        "說自己在國外工作，一直有理由不能視訊或見面",
        "聊著聊著，提到有內線、想帶你一起投資",
        "照片或視訊也可能經過偽造，無法單靠畫面確認身分",
        "以感情承諾催促匯款，或要求對資金往來保密",
      ],
      todo: "透過獨立管道核對身分；照片、視訊及任何特定動作都不能保證真實。不要因感情承諾匯款或跟著投資，向信任的人或 165 求助。",
    },
  },
  {
    id: "profit",
    label: "讓你嚐甜頭",
    caption: "穩賺・獲利截圖",
    keywords: [
      "穩定收益",
      "保證獲利",
      "穩賺",
      "本金安全",
      "零風險",
      "獲利截圖",
    ],
    headline: "保證獲利或小額收益，可能是誘導投入的訊號。",
    advice:
      "畫面上的獲利數字，不等於領得出來的錢。先停止投入，用金管會或 165 獨立查證這個平台。",
  },
  {
    id: "topup",
    label: "催你加碼",
    caption: "限時・最後名額",
    keywords: ["加碼", "追加投資", "最後名額", "只剩最後", "限時入金"],
    headline: "催促加碼或限時名額，值得暫停查證。",
    advice:
      "任何轉帳先停 24 小時。真正的機會不會因為你想一想就消失，把這件事說給一個你信任的人聽。",
  },
  {
    id: "locked",
    label: "錢領不出來",
    caption: "先繳稅・保證金",
    keywords: [
      "先繳稅才能出金",
      "先繳費才能出金",
      "無法出金",
      "不能提領",
      "解凍費",
      "出金前",
      "錢領不出",
    ],
    headline: "先付費才能領錢，可能涉及阻止出金的高風險模式。",
    advice:
      "正規平台不會這樣做。不要再付任何稅金、保證金或解凍費，付了也不會讓錢回來。現在保存對話與交易紀錄。",
  },
];

function detectStages(data) {
  const original =
    typeof data.analyzed_text === "string" ? data.analyzed_text : "";
  const quotes = (data.signals || [])
    .map((s) => s.quote)
    .filter((q) => typeof q === "string" && q.trim());
  if (Array.isArray(data.scam_stages)) {
    return SCAM_STAGES.map((stage) => {
      const entry = data.scam_stages.find(
        (s) =>
          s &&
          s.id === stage.id &&
          typeof s.quote === "string" &&
          s.quote.trim() &&
          (original
            ? original.includes(s.quote)
            : quotes.some((q) => q.includes(s.quote))),
      );
      return {
        ...stage,
        hit: !!entry,
        quote: entry?.quote || "",
        isRomance: stage.id === "trust" && entry?.variant === "romance",
      };
    });
  }
  const sources = [...quotes, ...original.split(/\n|[。！？]/).filter(Boolean)];
  const find = (keywords) =>
    sources.find((q) => keywords.some((k) => q.toLowerCase().includes(k))) ||
    "";
  // Romance needs both relationship context and a suspicious avoidance/investment pattern.
  const romanceContext = sources.find(
    (q) =>
      /交友軟體|網戀|寶貝|結婚/.test(q) &&
      /不能視訊|無法視訊|鏡頭壞|內線|投資|匯款/.test(q),
  );
  return SCAM_STAGES.map((stage) => {
    const romance = stage.id === "trust" && !!romanceContext;
    const quote = romance ? romanceContext : find(stage.keywords);
    return { ...stage, hit: !!quote, quote, isRomance: romance };
  });
}

function renderStages(data) {
  const stages = detectStages(data);
  const lastHit = stages.map((s) => s.hit).lastIndexOf(true);
  $("stage-section").hidden = lastHit < 0;
  if (lastHit < 0) return null;
  $("stage-section").dataset.stage = stages[lastHit].id;
  // 進度線：從第 1 個點填到目前這一步的點
  $("stage-fill").style.width = `${(lastHit / (stages.length - 1)) * 100}%`;
  $("stage-track").replaceChildren(
    ...stages.map((s, i) => {
      const li = node("li", undefined, "stage-step");
      if (s.hit) li.classList.add("hit");
      if (s.hit && i < lastHit) li.classList.add("passed");
      if (i === lastHit) {
        li.classList.add("current");
        li.setAttribute("aria-current", "step");
      }
      li.append(
        node("span", s.hit ? "✓" : String(i + 1), "stage-dot"),
        node("span", s.label, "stage-label"),
        node(
          "span",
          s.isRomance ? "網戀・交友軟體" : s.caption,
          "stage-caption",
        ),
      );
      if (i === lastHit) li.querySelector(".stage-dot").textContent = "!";
      if (s.quote) li.title = `依據：「${s.quote}」`;
      return li;
    }),
  );
  const cur = stages[lastHit];
  const romance = stages[0].isRomance ? stages[0].romance : null;
  $("stage-section").classList.toggle("is-romance", !!romance);
  const tagText = `你可能在第 ${lastHit + 1} 步・${cur.label}${romance && lastHit === 0 ? `（${romance.tag}）` : ""}`;
  const tag = node("span", tagText, "stage-now-tag");
  let parts;
  if (romance && lastHit === 0) {
    // 第 1 步就是感情詐騙：顯示常見套路清單
    const list = node("ul", undefined, "romance-signs");
    romance.signs.forEach((t) => list.append(node("li", t)));
    parts = [
      tag,
      node("strong", romance.headline, "stage-now-headline"),
      node("p", romance.advice),
      node("span", "感情詐騙常見套路", "romance-title"),
      list,
      node("p", romance.todo, "romance-todo"),
    ];
  } else {
    parts = [
      tag,
      node("strong", cur.headline, "stage-now-headline"),
      node("p", cur.advice),
    ];
    if (romance)
      parts.push(
        node(
          "p",
          "原文同時出現感情與投資相關訊號，可能與「感情＋投資」詐騙模式相似，仍需獨立查證。",
          "romance-note",
        ),
      );
  }
  if (cur.quote) {
    const q = node("blockquote", undefined, "stage-quote");
    q.append(node("span", "判斷依據"), node("p", `「${cur.quote}」`));
    parts.push(q);
  }
  for (const evidence of stages.filter((s) => s.hit && s !== cur))
    parts.push(
      node("p", `${evidence.label}依據：「${evidence.quote}」`, "stage-quote"),
    );
  $("stage-now").replaceChildren(...parts);
  return cur.id;
}

const RISK_LEVELS = {
  high: { name: "風險高", hint: "建議立刻暫停並查證", bars: 3 },
  medium: { name: "風險中", hint: "需要進一步查證", bars: 2 },
  unknown: { name: "資訊不足", hint: "目前還無法判斷", bars: 1 },
};

function renderAnalysis(data) {
  analysis = data;
  renderKnown(data);
  renderFlag(data);
  $("analysis-details").open = false;
  $("result-empty").hidden = true;
  $("result").hidden = false;
  $("result-mode").textContent =
    data.mode === "cached_intelligence"
      ? "歷史情報 · 本次未呼叫 AI"
      : data.mode === "llm"
        ? `${data.cache?.hit ? "沿用 " : ""}AI 分析 · ${data.model}`
        : "規則式備援 · 非 AI";
  const level = RISK_LEVELS[data.level] || RISK_LEVELS.unknown;
  const meter = node("span", undefined, "risk-meter");
  meter.setAttribute("aria-hidden", "true");
  for (let i = 0; i < 3; i++)
    meter.append(node("i", undefined, i < level.bars ? "on" : ""));
  $("result-badge").replaceChildren(
    meter,
    node("strong", level.name),
    node("span", level.hint),
  );
  $("result-badge").className = `result-badge ${data.level}`;
  document.querySelector(".result-panel").dataset.level = data.level;
  $("result-title").textContent = data.title;
  $("result-summary").textContent = data.summary;
  const dateLabel = (value) => {
    if (value === undefined || value === null || value === "") return "";
    const numeric =
      typeof value === "number" || /^\d+(\.\d+)?$/.test(String(value));
    const date = new Date(
      numeric
        ? Number(value) < 1e12
          ? Number(value) * 1000
          : Number(value)
        : value,
    );
    return Number.isNaN(date.getTime())
      ? ""
      : date.toLocaleString("zh-TW", { hour12: false });
  };
  $("cache-notice").hidden = !data.cache;
  const checked = dateLabel(data.cache?.checked_at);
  const expires = dateLabel(data.cache?.expires_at);
  $("cache-notice").textContent = data.cache
    ? `${data.cache.hit ? "重用先前查核結果" : "本次整理查核結果"}${checked ? `；查核時間：${checked}` : ""}${expires ? `；保留至：${expires}` : ""}。情報可能已變動，結果不代表安全保證。`
    : "";

  $("result-notice").textContent = data.notice || "";
  $("content-note").textContent = {
    pasted_text: "分析範圍：你送出的文字（可能包含經你核對的 OCR 文字）；未判斷圖片真偽。",
    image_ocr_text: "分析範圍：圖片 OCR 辨識文字；可能有誤字或遺漏，未判斷圖片真偽。",
    text_and_image_ocr: "分析範圍：貼文文字與圖片 OCR 辨識文字；可能有誤字或遺漏，未判斷圖片真偽。",
    link_only: "分析範圍：僅查詢連結標籤，未讀取原文。",
    public_threads_metadata:
      "分析範圍：Threads 公開描述；可能不含全文、圖片或留言。",
    original_unavailable:
      "尚未取得原文；目前只能接續待查線索，請補上公開貼文內容。",
    cached_entity: "分析範圍：先前查核情報；本次未重新查詢或執行新的事實查核。",
  }[data.content_status];
  const ocr = data.ocr;
  $("image-ocr-provenance").hidden = !ocr;
  if (ocr) {
    const count = value => Number.isSafeInteger(value) && value >= 0 ? value : "未提供";
    const incomplete = ocr.status === "partial" || ocr.status === "unavailable"
      ? "部分或全部圖片未取得文字，不能據此排除風險。"
      : "辨識文字仍可能有誤字或遺漏。";
    $("image-ocr-provenance").textContent = `圖片文字來源：Tesseract；共 ${count(ocr.total)} 張圖片，已嘗試 ${count(ocr.attempted)} 張、成功辨識 ${count(ocr.completed)} 張。${incomplete}請對照原圖核對錢包地址、帳號與數字；這不代表已查證圖片真偽。${ocr.notice || ""}`;
  } else {
    $("image-ocr-provenance").textContent = "";
  }
  const stage = renderStages(data);
  $("urgent").hidden = !(data.level === "high" || stage === "locked");
  setPaidTab(false);
  $("signals").replaceChildren();
  for (const signal of data.signals || []) {
    const row = node("div", undefined, "signal");
    const content = node("div", undefined, "signal-content");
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
    if (link.format_label)
      row.append(node("p", link.format_label, "small-note"));
    const providerTime = dateLabel(link.cache?.checked_at || link.retrieved_at);
    if (providerTime)
      row.append(
        node(
          "p",
          `${link.cache?.hit ? "沿用情報" : "情報紀錄"}｜供應商查詢時間：${providerTime}`,
          "small-note",
        ),
      );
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
    const verdicts = {
      supported: "證據支持",
      mostly_supported: "證據大致支持",
      mixed: "證據並存",
      mostly_refuted: "證據大致反駁",
      refuted: "證據反駁",
      insufficient_evidence: "證據不足",
    };
    $("fact-status").textContent =
      fact.notice ||
      (fact.status === "completed"
        ? `vTaiwan 服務判斷：${verdicts[fact.verdict] || "證據不足"}。`
        : "事實查核尚未完成。");
    if (fact.status === "completed") {
      $("fact-scores").textContent =
        `證據支持分數：${fact.factuality ?? "未知"}（不是真實機率）；信心分數：${fact.confidence ?? "未知"}。`;
      if (fact.reported_verdict && fact.reported_verdict !== fact.verdict)
        $("fact-scores").textContent +=
          `服務原判：${verdicts[fact.reported_verdict] || "未分類"}；因證據或信心不足，仍列為證據不足。`;
    }
    for (const source of fact.sources || []) {
      try {
        const u = new URL(source.url);
        if (u.protocol !== "https:" || u.username || u.password) continue;
        const label =
          source.type === "cofacts_human"
            ? "人工查核／引用來源"
            : "AI 查核／引用來源";
        const a = node("a", `${label} · ${u.hostname} ↗`);
        a.href = u.href;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        $("fact-sources").append(a);
      } catch (_) {
        /* Invalid external evidence URLs are never rendered. */
      }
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
        ? role === "user"
          ? "Threads 上的提問"
          : "ChainGuard · Threads 公開回覆"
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
let loadingTimers = [];
function showLoading(on) {
  loadingTimers.forEach(clearTimeout);
  loadingTimers = [];
  $("result-loading").hidden = !on;
  document.querySelector(".result-panel").setAttribute("aria-busy", String(on));
  if (on) {
    $("result-empty").hidden = true;
    $("result").hidden = true;
    const steps = [...document.querySelectorAll(".loading-steps li")];
    const mark = (n) =>
      steps.forEach((li, i) => {
        li.classList.remove("done");
        li.classList.toggle("active", i === n);
      });
    mark(0);
    [3000, 8000, 18000].forEach((ms, i) =>
      loadingTimers.push(setTimeout(() => mark(i + 1), ms)),
    );
    if (matchMedia("(max-width: 780px)").matches)
      $("result-loading").scrollIntoView({
        behavior: "smooth",
        block: "start",
      });
  } else if ($("result").hidden) {
    $("result").hidden = !analysis;
    $("result-empty").hidden = !!analysis;
  }
}

// 圖片原始資料只留在目前頁面的記憶體，辨識必須另外送出。
let selectedImage = "", imageReadVersion = 0;
function resetImage() {
  imageReadVersion++;
  selectedImage = "";
  $("image-input").value = "";
  $("image-preview").removeAttribute("src");
  $("image-preview-wrap").hidden = true;
  $("image-ocr-copy").hidden = true;
  $("image-ocr-text").value = "";
  $("image-ocr-status").textContent = "";
  $("ocr-error").textContent = "";
  $("ocr-error").hidden = true;
}
function selectImage(file) {
  if (busy || !file) return;
  resetImage();
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type))
    return showError("ocr", "請選擇 JPEG、PNG 或 WEBP 圖片，一次一張。");
  if (!file.size || file.size > 4 * 1024 * 1024)
    return showError("ocr", "圖片上限為 4 MiB，請縮小後再選擇。");
  const version = imageReadVersion;
  const reader = new FileReader();
  reader.onload = () => {
    if (version !== imageReadVersion) return;
    selectedImage = String(reader.result);
    $("image-preview").src = selectedImage;
    $("image-preview-wrap").hidden = false;
    $("image-ocr-status").textContent = "圖片已備妥，尚未上傳。勾選同意後，按「辨識圖片文字」。";
  };
  reader.onerror = () => {
    if (version === imageReadVersion) showError("ocr", "圖片讀取失敗，請重新選擇。");
  };
  reader.readAsDataURL(file);
}
$("image-input").addEventListener("change", e => {
  const files = e.target.files;
  if (files.length > 1) return showError("ocr", "一次只能辨識一張圖片。");
  selectImage(files[0]);
});
$("post").addEventListener("paste", e => {
  const images = [...(e.clipboardData?.items || [])].filter(item => item.kind === "file" && item.type.startsWith("image/"));
  if (!images.length) return;
  e.preventDefault();
  if (busy) return;
  if (images.length > 1) return showError("ocr", "一次只能辨識一張圖片。");
  selectImage(images[0].getAsFile());
});
$("image-add").addEventListener("click", () => { if (!busy) $("image-input").click(); });
$("image-remove").addEventListener("click", () => { if (!busy) resetImage(); });
$("image-ocr-button").addEventListener("click", () => {
  if (busy || !selectedImage) return;
  if (!$("consent").checked) {
    $("consent").focus();
    return showError("ocr", "請先勾選下方的同意說明，才能送出圖片辨識。");
  }
  task("ocr", async () => {
    $("image-ocr-status").textContent = "正在辨識圖片文字，請稍候…";
    const result = await api("ocr", { image: selectedImage, consent: true });
    if (result.status !== "completed" || typeof result.text !== "string" || !result.text.trim())
      throw new Error(result.status === "empty" ? "未辨識出文字；這不代表安全。請換一張清晰圖片，或手動輸入內容。" : "圖片辨識暫時無法完成；這不代表安全。請稍後再試，或手動輸入內容。");
    const text = result.text.trim();
    $("image-ocr-text").value = text;
    const current = $("post").value;
    const combined = current + (current ? "\n\n" : "") + "【圖片 OCR 辨識文字，請核對】\n" + text;
    if (combined.length > 8000) {
      $("image-ocr-copy").hidden = false;
      throw new Error("加上辨識文字後超過 8,000 字，未加入內容欄。請從下方複製需要的文字，核對並縮短後再查核。");
    }
    $("post").value = combined;
    $("post").dispatchEvent(new Event("input"));
    $("image-ocr-copy").hidden = true;
    $("image-ocr-status").textContent = "辨識文字已加入內容欄，可自行修改。請核對文字與地址，再送出查核。" + (result.truncated ? " 注意：辨識文字已截短，請拆圖補查剩餘內容。" : "");
  });
});

// 8 自訂表單驗證：錯誤寫在欄位旁邊
function validateCheckForm() {
  const text = $("post").value.trim();
  let msg = "";
  if (text.length < 4) {
    msg = "請先貼上想查的內容或連結（至少 4 個字）。";
    $("post").focus();
  } else if (text.length > 8000) {
    msg = "內容超過 8,000 字，請縮短後再送出。";
    $("post").focus();
  } else if (!$("consent").checked) {
    msg = "請先勾選上方的同意說明，我們才能幫你送出查核。";
    $("consent").focus();
  }
  $("post").setAttribute(
    "aria-invalid",
    String(text.length < 4 || text.length > 8000),
  );
  $("consent").setAttribute(
    "aria-invalid",
    String(
      !!msg && text.length >= 4 && text.length <= 8000 && !$("consent").checked,
    ),
  );
  document
    .querySelector(".consent-row")
    .classList.toggle(
      "invalid",
      !!msg && !$("consent").checked && text.length >= 4 && text.length <= 8000,
    );
  $("form-error").textContent = msg;
  $("form-error").hidden = !msg;
  return !msg;
}
$("consent").addEventListener("change", () => {
  if ($("consent").checked) {
    document.querySelector(".consent-row").classList.remove("invalid");
    $("form-error").hidden = true;
  }
});

$("check-form").addEventListener("submit", (e) => {
  e.preventDefault();
  if (busy || !validateCheckForm()) return;
  task("check", async () => {
    showLoading(true);
    let result;
    try {
      result = await api("analyze", { content: $("post").value.trim() });
    } finally {
      showLoading(false);
    }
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
// 每個模式各有自己的開場白、提示詞和輸入框提示
const MODE_COPY = {
  emotional: {
    welcome: "嗨，我在這裡。發生什麼事都可以慢慢說，不用整理好，也不怕說錯。",
    placeholder: "想說什麼都可以…",
    suggestions: [
      ["我好像被騙了，很自責", "我好像被騙了，現在很自責，覺得自己很笨。"],
      ["不敢跟家人說", "我被騙了，不敢跟家人說，怕被罵。"],
      ["睡不著，一直在想", "我這幾天都睡不著，一直在想被騙的事。"],
    ],
  },
  general: {
    welcome: "跟我說說現在的狀況，我們一起想下一步要做什麼。",
    placeholder: "例如：我已經轉帳了，現在要先做什麼？",
    suggestions: [
      ["已經轉帳，先做什麼？", "我已經轉帳給對方了，現在最先要做什麼？"],
      ["對方還在傳訊息，要回嗎？", "對方還一直傳訊息給我，我要回嗎？還是直接封鎖？"],
      ["怎麼跟家人開口？", "我想跟家人說我被騙了，該怎麼開口？"],
    ],
  },
  legal: {
    welcome: "報案流程、要準備的證據、銀行能不能先止付，都可以問。我會照你選的地區回答；我不是律師，重要的事請再跟警察或律師確認。",
    placeholder: "例如：去報案要帶哪些東西？",
    suggestions: [
      ["報案要帶什麼？", "我要去報案，需要準備哪些資料和證據？"],
      ["銀行能先止付嗎？", "我剛匯款到詐騙帳戶，可以請銀行先止付或圈存嗎？"],
      ["錢有機會拿回來嗎？", "被騙的錢有機會拿回來嗎？要走什麼程序？"],
    ],
  },
};
function applyMode(mode) {
  const copy = MODE_COPY[mode];
  if (!copy) return;
  const box = $("chat-suggestions");
  box.replaceChildren(
    ...copy.suggestions.map(([label, text]) => {
      const b = node("button", label);
      b.type = "button";
      b.dataset.suggestion = text;
      return b;
    }),
  );
  box.classList.remove("is-switching");
  void box.offsetWidth;
  box.classList.add("is-switching");
  // 還沒開始對話時，才換開場白
  const msgs = $("messages").querySelectorAll(".message");
  const welcome = $("messages").querySelector(".welcome-text");
  if (msgs.length === 1 && welcome) welcome.textContent = copy.welcome;
  // 從查核連結接續時，保留「接著問這次查核」的提示
  if ($("continuation-note").hidden) $("chat-input").placeholder = copy.placeholder;
}
document.querySelectorAll("[data-mode]").forEach((button) =>
  button.addEventListener("click", () => {
    activeMode = button.dataset.mode;
    document.querySelectorAll("[data-mode]").forEach((b) => {
      b.classList.toggle("active", b === button);
      b.setAttribute("aria-pressed", String(b === button));
    });
    applyMode(activeMode);
  }),
);
$("chat-suggestions").addEventListener("click", (e) => {
  const button = e.target.closest("[data-suggestion]");
  if (!button) return;
  $("chat-input").value = button.dataset.suggestion;
  $("chat-input").focus();
});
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
// 6 在瀏覽器製作報案資料 PDF；表單內容不送往伺服器。
function buildReport() {
  const now = new Date();
  const time = now.toLocaleString("zh-TW", { hour12: false });
  const H = (t) => `\n【${t}】`;
  const out = [
    "ChainGuard | 報案資料整理",
    `檔案產生時間：${time}`,
    "使用者自行整理，非警察機關正式筆錄；送交前請核對內容。",
  ];

  const field = (id) => $(id).value.trim() || "未填寫，請本人補充";
  const sourcedField = (id) => {
    const value = field(id);
    return autoFilledPolice[id] === $(id).value && value !== "未填寫，請本人補充"
      ? `${value}〔鏈上自動帶入，待本人核對〕`
      : value;
  };
  out.push(
    H("本人提供與鏈上帶入資料（請核對來源）"),
    `報案人姓名：${field("police-name")}`,
    `聯絡方式：${field("police-contact")}`,
    `轉帳時間（若自動帶入為鏈上確認時間）：${sourcedField("police-when")}`,
    `接觸管道與對方帳號：${field("police-channel")}`,
    `付款方式、金額與幣別：${sourcedField("police-payment")}`,
    `收款帳號、錢包地址或交易所：${sourcedField("police-recipient")}`,
    `TxID、付款憑證或交易所序號：${sourcedField("police-reference")}`,
    `事件經過：\n${field("police-timeline")}`,
  );
  const otherEvidence = $("police-evidence").value.trim();
  if (otherEvidence) out.push(`其他證據或原始資料的位置：\n${otherEvidence}`);
  const enteredTxid = $("tx-input").value.trim();
  if (verifiedTx?.txid && verifiedTx.txid.toLowerCase() === enteredTxid.toLowerCase()) {
    const tx = verifiedTx;
    const status = {
      success: "鏈上執行成功",
      failed: "鏈上執行失敗",
      unavailable: "收據尚未取得，無法判定",
    }[tx.execution_status] || "狀態未取得";
    out.push(
      H("BNB Chain 鏈上查證（外部資料，非收款安全證明）"),
      `TxID：${tx.txid}`,
      `轉出地址：${tx.from_address || "未取得"}`,
      `接收地址：${tx.to_address || "未取得"}`,
      `交易 value：${tx.native_value_bnb} BNB（不含未解析的代幣轉帳）`,
      `執行狀態：${status}`,
      `區塊號碼：${tx.block_number ?? "未取得"}`,
      `鏈上時間：${tx.block_time || "未取得"}`,
      `查詢時間：${tx.checked_at || "未取得"}`,
      `核對網址：https://bscscan.com/tx/${tx.txid}`,
    );
  } else if (/^0x[0-9a-fA-F]{64}$/.test(enteredTxid)) {
    out.push(
      H("BNB Chain 鏈上查證（外部資料，非收款安全證明）"),
      `使用者提供的 TxID：${enteredTxid}（尚未完成鏈上查證）`,
    );
  } else {
    out.push(H("BNB Chain 鏈上查證（外部資料，非收款安全證明）"), "本次未提供已查證的 BNB Chain 交易。");
  }

  out.push(
    H("報案時請準備"),
    "☐ 本人身分證明文件與這份資料整理檔",
    "☐ 轉帳或交易紀錄（時間、金額、對方帳號）",
    "☐ 若是加密貨幣：TxID 或交易所序號、雙方錢包地址、使用的交易所及提領紀錄",
    "☐ 和對方的完整對話截圖（包含對方的帳號頁面）",
    "☐ 對方給的網址、App 名稱、群組名稱及交易頁面截圖",
    "☐ 核對本檔的時間、金額、地址、帳號與事件經過；保留未修改的原始資料",
    "本 PDF 只附上你主動選取的圖片；原始截圖、付款憑證或裝置請另外攜帶。",
    "請依承辦人員指示提供原始資料；產生本檔不等於完成報案。",
  );
  return { text: out.join("\n"), now };
}
function renderEvidenceList() {
  const list = $("evidence-list");
  list.replaceChildren();
  for (const item of evidenceImages) {
    const row = node("li");
    const preview = node("img");
    preview.src = item.preview;
    preview.alt = `附件預覽：${item.file.name}`;
    const remove = node("button", "移除");
    remove.type = "button";
    remove.className = "btn btn-outline";
    remove.setAttribute("aria-label", `移除附件 ${item.file.name}`);
    remove.addEventListener("click", () => {
      evidenceGeneration += 1;
      evidenceImages = evidenceImages.filter(entry => entry !== item);
      renderEvidenceList();
    });
    row.append(preview, node("span", item.file.name), remove);
    list.append(row);
  }
}
function clearEvidenceImages() {
  evidenceGeneration += 1;
  evidenceImages = [];
  $("evidence-files").value = "";
  $("evidence-error").hidden = true;
  renderEvidenceList();
}
$("evidence-files").addEventListener("change", (event) => {
  const error = $("evidence-error");
  error.hidden = true;
  const files = [...event.target.files];
  event.target.value = "";
  const generation = evidenceGeneration;
  evidencePending = evidencePending.then(async () => {
    for (const file of files) {
      if (generation !== evidenceGeneration) break;
      if (evidenceImages.length >= 6) {
        error.textContent = "最多只能附上 6 張圖片。";
        error.hidden = false;
        break;
      }
      if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 4 * 1024 * 1024 || !file.size) {
        error.textContent = `${file.name} 不是支援的圖片，或超過 4 MiB。`;
        error.hidden = false;
        continue;
      }
      let pixels;
      let preview;
      let bitmap;
      try {
        bitmap = await createImageBitmap(file);
        pixels = bitmap.width * bitmap.height;
        const currentPixels = evidenceImages.reduce((sum, item) => sum + item.pixels, 0);
        if (!pixels || pixels > 12_000_000 || currentPixels + pixels > 36_000_000) {
          error.textContent = `${file.name} 解析度過大，請改用較小的圖片。`;
          error.hidden = false;
          continue;
        }
        const thumbnail = document.createElement("canvas");
        const scale = Math.min(1, 80 / bitmap.width, 80 / bitmap.height);
        thumbnail.width = Math.max(1, Math.round(bitmap.width * scale));
        thumbnail.height = Math.max(1, Math.round(bitmap.height * scale));
        thumbnail.getContext("2d").drawImage(bitmap, 0, 0, thumbnail.width, thumbnail.height);
        preview = thumbnail.toDataURL("image/png");
      } catch {
        error.textContent = `${file.name} 無法讀取，請換一張圖片。`;
        error.hidden = false;
        continue;
      } finally {
        bitmap?.close();
      }
      if (generation !== evidenceGeneration) break;
      evidenceImages.push({ file, preview, pixels });
    }
    renderEvidenceList();
  }).catch(() => {
    error.textContent = "圖片處理失敗，請重新選取。";
    error.hidden = false;
  });
});
async function downloadReport() {
  if (reportRendering) return;
  reportRendering = true;
  const generation = evidenceGeneration;
  const buttons = [...document.querySelectorAll("[data-download]")];
  buttons.forEach(button => { button.disabled = true; });
  $("evidence-files").disabled = true;
  const error = $("evidence-error");
  error.hidden = true;
  try {
    await evidencePending;
    const { text, now } = buildReport();
    const pad = (n) => String(n).padStart(2, "0");
    const stamp = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`;
    const pdf = await window.createReportPdf(text, evidenceImages.map(item => item.file));
    if (generation !== evidenceGeneration) return;
    const url = URL.createObjectURL(pdf);
    const a = node("a");
    a.href = url;
    a.download = `ChainGuard報案資料整理-${stamp}.pdf`;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch {
    error.textContent = "PDF 製作失敗，請確認圖片可以開啟後再試一次。";
    error.hidden = false;
  } finally {
    reportRendering = false;
    buttons.forEach(button => { button.disabled = false; });
    $("evidence-files").disabled = false;
  }
}
document
  .querySelectorAll("[data-download]")
  .forEach((b) => b.addEventListener("click", downloadReport));

// 10 未付款／已付款分流
function setPaidTab(paid) {
  [
    ["tab-unpaid", "steps-unpaid", !paid],
    ["tab-paid", "steps-paid", paid],
  ].forEach(([tab, panel, on]) => {
    $(tab).setAttribute("aria-selected", String(on));
    $(tab).tabIndex = on ? 0 : -1;
    $(panel).hidden = !on;
  });
}
$("tab-unpaid").addEventListener("click", () => setPaidTab(false));
$("tab-paid").addEventListener("click", () => setPaidTab(true));
document.querySelector(".paid-switch").addEventListener("keydown", (e) => {
  if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
  const toPaid = $("tab-unpaid").getAttribute("aria-selected") === "true";
  setPaidTab(toPaid);
  $(toPaid ? "tab-paid" : "tab-unpaid").focus();
});
$("urgent-paid").addEventListener("click", () => {
  setPaidTab(true);
  $("next-step").scrollIntoView({ behavior: "smooth", block: "start" });
  $("tab-paid").focus({ preventScroll: true });
});

// 11 清除前先確認
let clearTimer;
function askClear(on) {
  clearTimeout(clearTimer);
  $("clear").hidden = on;
  $("clear-confirm").hidden = !on;
  if (!on && $("clear-confirm").contains(document.activeElement))
    $("clear").focus({ preventScroll: true });
  if (on) {
    $("clear-no").focus();
    clearTimer = setTimeout(() => askClear(false), 8000);
  }
}
$("clear").addEventListener("click", () => askClear(true));
$("clear-no").addEventListener("click", () => {
  askClear(false);
  $("clear").focus();
});
$("clear-yes").addEventListener("click", () =>
  task("clear", async () => {
    askClear(false);
    await api("session", undefined, "DELETE");
    leaveCase();
    analysis = null;
    transcript = [];
    resetImage();
    $("post").value = "";
    $("consent").checked = false;
    $("post").dispatchEvent(new Event("input"));
    $("chat-input").value = "";
    resetCommunity();
    $("result").hidden = true;
    $("result-empty").hidden = false;
    $("messages").replaceChildren();
    message(
      "assistant",
      "已清除本次私人會話。查核輸入、結果與公開快照仍依七天期限保留。你可以重新貼上內容，或從現在最擔心的事開始。",
      "scripted",
    );
    try {
      await api("session", {});
    } catch (_) {
      notice("內容已清除；新會話暫時無法建立，請稍後重新整理頁面。");
    }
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
    $("chat-input").placeholder =
      "接著問這次查核，例如：這個地址的風險是什麼？";
    $("continuation-note").scrollIntoView({ block: "start" });
  }
});

// Community records are distinct from private analysis and official announcements.
const TYPE_LABELS = {
  social: "社群帳號",
  line: "LINE ID",
  phone: "電話",
  bank: "銀行帳號",
  wallet: "錢包地址",
  url: "網址",
};
function detectType(raw) {
  const v = raw.trim();
  if (/^https?:\/\//i.test(v) || /^(?:[\w-]+\.)+[a-z]{2,}(?:[/?#]\S*)?$/i.test(v)) return "url";
  if (
    /^(0x(?:[\da-f]{40}|[\da-f]{64})|T[1-9A-HJ-NP-Za-km-z]{33}|bc1[a-z0-9]{25,60}|[13][1-9A-HJ-NP-Za-km-z]{25,34})$/i.test(
      v,
    )
  )
    return "wallet";
  if (/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(v)) return "wallet";
  if (/^(?:LINE)\s*(?:ID)?\s*[:：]/i.test(v)) return "line";
  if (/^@/.test(v)) return "social";
  const digits = v.replace(/[\s()-]/g, "");
  if (/^(?:\+8869\d{8}|09\d{8}|0\d{8,9})$/.test(digits)) return "phone";
  if (/^\d{10,16}$/.test(digits)) return "bank";
  return null;
}
function reportCount(k) {
  return typeof k.reports === "number" ? k.reports : k.reports?.count || 0;
}
function renderKnown(data) {
  const list = (data.known_accounts || []).filter(
    (k) =>
      reportCount(k) >= 3 || (Array.isArray(k.official) && k.official.length),
  );
  $("known-section").hidden = !list.length;
  $("known-list").replaceChildren(
    ...list.map((k) => {
      const li = node("li");
      const info = node("div", undefined, "known-info");
      info.append(
        node("code", k.value),
        node("p", `${reportCount(k)} 則有效回報（未經官方查證）`),
      );
      if (k.last_at || k.reports?.last_at)
        info.append(
          node(
            "p",
            `最近回報：${k.last_at || k.reports.last_at}`,
            "known-meta",
          ),
        );
      li.append(info);
      return li;
    }),
  );
}
function renderFlag(data) {
  const accounts = Array.isArray(data.accounts) ? data.accounts : [];
  $("flag-section").hidden = !(
    data.level === "high" &&
    data.case_id &&
    accounts.length
  );
  $("flag-form").hidden = false;
  $("flag-done").hidden = true;
  $("flag-error").hidden = true;
  $("flag-consent").checked = false;
  $("flag-accounts").replaceChildren(
    ...accounts.map((a, i) => {
      const row = node("label", undefined, "flag-account");
      const box = node("input");
      box.type = "checkbox";
      box.checked = true;
      box.value = String(i);
      row.append(
        box,
        node("span", TYPE_LABELS[a.type] || "帳號", "known-type"),
        node("code", a.value),
      );
      return row;
    }),
  );
  $("flag-form").accounts = accounts;
}
$("flag-form").addEventListener("submit", (e) => {
  e.preventDefault();
  if (busy) return;
  clearErrors();
  const picked = [...$("flag-accounts").querySelectorAll("input:checked")].map(
    (b) => $("flag-form").accounts[Number(b.value)],
  );
  if (!picked.length) return showError("flag", "請至少選擇一個帳號。");
  if (!$("flag-consent").checked) {
    $("flag-consent").focus();
    return showError("flag", "請先勾選確認，才能回報。");
  }
  task("flag", async () => {
    const result = await api("report", {
      accounts: picked,
      case_id: analysis.case_id,
      level: analysis.level,
    });
    $("flag-form").hidden = true;
    $("flag-done").hidden = false;
    $("flag-done").textContent =
      result.notice ||
      `已收到 ${result.added ?? 0} 則有效回報；未經官方查證，達公開門檻才會顯示。`;
  });
});
function lookupType() {
  return $("lookup-kind").value || detectType($("lookup-input").value);
}
function updateLookupType() {
  const type = lookupType();
  $("lookup-type").hidden = !type;
  $("lookup-type").textContent = TYPE_LABELS[type] || "";
  $("lookup-error").hidden = true;
}
$("lookup-input").addEventListener("input", updateLookupType);
$("lookup-kind").addEventListener("change", updateLookupType);
function sourceDate(value) {
  if (!value) return "";
  const d = new Date(typeof value === "number" ? value * 1000 : value);
  return Number.isNaN(d.getTime())
    ? String(value)
    : d.toLocaleString("zh-TW", { hour12: false });
}
function renderLookup(data, query) {
  const count = data.reports?.count || 0;
  const official = data.official || [];
  $("lookup-result").dataset.level =
    count || official.length ? "medium" : "clear";
  $("lookup-result").dataset.type = data.type || lookupType() || "";
  $("lookup-kicker").textContent = "沒有紀錄不代表安全";
  $("lookup-title").textContent = count
    ? `${count} 則有效回報（使用者提供，未經官方查證）`
    : official.length
      ? "有官方公告資料"
      : "目前沒有可公開的回報紀錄";
  $("lookup-type-label").textContent = TYPE_LABELS[data.type] || "帳號";
  $("lookup-value").textContent = data.value || query;
  const sources = official.map((o) =>
    node(
      "li",
      `${o.source || "官方公告"}：${[o.date, o.note].filter(Boolean).join("・")}`,
    ),
  );
  if (!official.length)
    sources.push(
      node(
        "li",
        data.official_status === "not_connected"
          ? "官方公告資料：尚未串接，未查詢官方紀錄。"
          : data.official_status === "unavailable"
            ? "官方公告資料：來源暫時不可用。"
            : "目前沒有可提供的官方公告資料；不代表官方查無紀錄。",
      ),
    );
  const reportStatus = {
    below_threshold: "未達公開門檻，不顯示未公開則數",
    not_reported: "目前沒有可公開的回報",
    reported: "未經官方查證",
    suppressed: "資料已暫停公開，等待復核",
  };
  sources.push(
    node(
      "li",
      `使用者回報：${count} 則有效回報。${reportStatus[data.reports?.status] || "未經官方查證"}${data.reports?.last_at ? `；最近回報：${sourceDate(data.reports.last_at)}` : ""}`,
    ),
  );
  const intel = data.chain_risk || data.url_risk || data.intelligence;
  $("chain-block").hidden = !intel;
  if (intel) {
    const status = {
      unsupported: "此類型不在供應商支援範圍",
      unavailable: "供應商情報暫時無法取得",
      not_configured: "供應商尚未設定",
      ok: "未命中已知標籤，不代表安全",
      flagged: "命中風險標籤",
      cached: "歷史情報，本次未重新查詢",
    };
    $("chain-level").textContent = intel.flags?.length
      ? "命中供應商風險標籤"
      : status[intel.status] || intel.notice || "請依下方標籤與來源查證";
    $("chain-num").textContent = "";
    const lines = [
      ...(intel.reasons || intel.flags || []),
      ...(intel.scope ? [intel.scope] : []),
      `來源：${intel.provider || "未提供"}；${intel.cache?.hit || data.intelligence ? "歷史情報，未重新查詢" : "本次供應商查詢"}${intel.checked_at || intel.cache?.checked_at || intel.retrieved_at ? `；查詢時間：${sourceDate(intel.checked_at || intel.cache?.checked_at || intel.retrieved_at)}` : ""}`,
    ];
    $("chain-reasons").replaceChildren(...lines.map((t) => node("li", t)));
  }
  $("lookup-sources").replaceChildren(...sources);
  $("lookup-result").hidden = false;
  $("appeal-form").hidden = false;
  $("appeal-done").hidden = true;
  $("appeal-text").value = "";
  $("appeal-contact").value = "";
  document.querySelector(".appeal").open = false;
}
$("lookup-form").addEventListener("submit", (e) => {
  e.preventDefault();
  if (busy) return;
  clearErrors();
  const query = $("lookup-input").value.trim();
  const type = lookupType();
  if (!query) {
    $("lookup-input").focus();
    return showError("lookup", "請先貼上要查的帳號。");
  }
  if (!type) {
    $("lookup-kind").focus();
    return showError("lookup", "請選擇帳號類型，一次查詢一個帳號。");
  }
  task("lookup", async () => {
    renderLookup(await api("lookup", { query, type }), query);
    $("lookup-result").scrollIntoView({ behavior: "smooth", block: "nearest" });
  });
});
$("lookup-to-check").addEventListener("click", () =>
  setTimeout(() => $("post").focus(), 300),
);
function clearAutoTransaction() {
  for (const [id, value] of Object.entries(autoFilledPolice)) {
    if ($(id).value === value) $(id).value = "";
  }
  autoFilledPolice = {};
  verifiedTx = null;
}
function fillReportFromTransaction(data) {
  const fields = {
    "police-payment": `BNB Chain 交易 value ${data.native_value_bnb} BNB（請核對是否為本人付款；不含代幣）`,
    "police-recipient": data.to_address || "",
    "police-reference": data.txid,
  };
  if (data.block_time) {
    const date = new Date(data.block_time);
    if (!Number.isNaN(date.getTime())) {
      const pad = (value) => String(value).padStart(2, "0");
      fields["police-when"] = `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
    }
  }
  for (const [id, value] of Object.entries(fields)) {
    if (value && !$(id).value) {
      $(id).value = value;
      autoFilledPolice[id] = value;
    }
  }
}
function renderTransaction(data) {
  verifiedTx = data;
  const status = {
    success: "鏈上執行成功",
    failed: "鏈上執行失敗",
    unavailable: "收據尚未取得，不能判定成功",
  }[data.execution_status] || "收據狀態暫無資料";
  const kind = {
    native_transfer: "原生 BNB 轉帳",
    contract_interaction: "合約互動（代幣數量未解析）",
    contract_creation: "建立合約（代幣數量未解析）",
  }[data.interaction_kind] || "交易類型暫無資料";
  const values = [
    ["來源", data.chain === "BNB Chain" ? "BNB Chain" : "暫無資料"],
    ["交易編號", data.txid],
    ["轉出地址", data.from_address || "暫無資料"],
    ["接收地址", data.to_address || "暫無資料"],
    ["原生 BNB 金額", `${data.native_value_bnb} BNB`],
    ["交易類型", kind],
    ["區塊號碼", data.block_number == null ? "暫無資料" : String(data.block_number)],
    ["交易時間", data.block_time ? sourceDate(data.block_time) : "暫無資料"],
    ["收據狀態", status],
    ["查詢時間", data.checked_at ? sourceDate(data.checked_at) : "暫無資料"],
  ];
  const details = node("dl");
  for (const [label, value] of values) {
    details.append(node("dt", label), node("dd", value));
  }
  const evidence = node("p", data.evidence_notice || "鏈上交易狀態不代表收款者安全、詐騙認定或資金可追回。");
  const valueNotice = node("p", data.value_notice || "金額僅為原生 BNB；代幣轉帳未解析。");
  const children = [details, valueNotice, evidence];
  if (/^0x[0-9a-f]{64}$/.test(data.txid) &&
      data.bscscan_url === `https://bscscan.com/tx/${data.txid}`) {
    const link = node("a", "在 BscScan 核對交易");
    link.href = data.bscscan_url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    children.push(link);
  }
  $("tx-result").replaceChildren(...children);
  $("tx-result").hidden = false;
  fillReportFromTransaction(data);
}
$("tx-example").addEventListener("click", () => {
  $("tx-input").value = "0x0cdafbade31be8d0ad1532fed6cfcf72533f68d462969881f9788ef74c3ace35";
  $("tx-input").dispatchEvent(new Event("input", { bubbles: true }));
  $("tx-error").hidden = true;
  $("tx-input").focus();
});
$("tx-input").addEventListener("input", () => {
  if (verifiedTx && $("tx-input").value.trim().toLowerCase() !== verifiedTx.txid.toLowerCase()) {
    clearAutoTransaction();
    $("tx-result").replaceChildren();
    $("tx-result").hidden = true;
  }
});
$("tx-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (busy) return;
  clearErrors();
  clearAutoTransaction();
  $("tx-result").replaceChildren();
  $("tx-result").hidden = true;
  const txid = $("tx-input").value.trim();
  if (!/^0x[0-9a-fA-F]{64}$/.test(txid)) {
    $("tx-input").focus();
    return showError("tx", "請輸入 0x 開頭、共 66 字元的 BNB Chain 交易編號。");
  }
  task("tx", async () => {
    $("tx-status").textContent = "正在查證 BNB Chain 交易…";
    $("tx-status").hidden = false;
    try {
      renderTransaction(await api("tx/lookup", { txid }, "POST", 30000));
      $("tx-result").scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (error) {
      if (error.message?.startsWith("等待逾時"))
        throw new Error("鏈上服務暫不可用，請稍後再試。");
      throw error;
    } finally {
      $("tx-status").hidden = true;
    }
  });
});
$("appeal-form").addEventListener("submit", (e) => {
  e.preventDefault();
  if (busy) return;
  clearErrors();
  const text = $("appeal-text").value.trim(),
    contact = $("appeal-contact").value.trim();
  if (!text) {
    $("appeal-text").focus();
    return showError("appeal", "請說明申訴原因。");
  }
  if (contact && !$("appeal-contact").checkValidity())
    return showError("appeal", "請填寫有效的 Email，或留空。");
  task("appeal", async () => {
    const result = await api("appeal", {
      value: $("lookup-value").textContent,
      type: $("lookup-result").dataset.type,
      text,
      contact,
    });
    $("appeal-form").hidden = true;
    $("appeal-done").hidden = false;
    $("appeal-done").textContent =
      `已收到申訴，等待人工復核。請保存追蹤碼：${result.ticket}。${result.notice || ""}`;
    $("appeal-ticket").value = result.ticket;
  });
});
$("appeal-status-form").addEventListener("submit", (e) => {
  e.preventDefault();
  if (busy) return;
  const ticket = $("appeal-ticket").value.trim();
  if (!ticket) return showError("appeal-status", "請輸入追蹤碼。");
  task("appeal-status", async () => {
    const result = await api("appeal/status", { ticket });
    const names = {
      pending: "等待人工復核",
      reviewed: "已復核",
      accepted: "申訴成立",
      rejected: "申訴未成立",
      resolved: "已處理",
      approved: "申訴成立",
    };
    $("appeal-status-result").textContent =
      `${names[result.status] || result.status}${result.created_at ? `；建立時間：${sourceDate(result.created_at)}` : ""}${result.reviewed_at ? `；復核時間：${sourceDate(result.reviewed_at)}` : ""}`;
    $("appeal-status-result").hidden = false;
  });
});
function resetCommunity() {
  clearAutoTransaction();
  clearEvidenceImages();
  for (const id of [
    "lookup-input",
    "tx-input",
    "appeal-text",
    "appeal-contact",
    "appeal-ticket",
  ])
    $(id).value = "";
  for (const id of ["police-name", "police-contact", "police-when", "police-channel", "police-payment", "police-recipient", "police-reference", "police-timeline", "police-evidence"])
    $(id).value = "";
  $("lookup-kind").value = "";
  $("lookup-type").hidden = true;
  $("lookup-result").hidden = true;
  $("tx-result").replaceChildren();
  $("tx-result").hidden = true;
  $("tx-status").textContent = "";
  $("tx-status").hidden = true;
  $("appeal-done").hidden = true;
  $("appeal-status-result").hidden = true;
  $("flag-consent").checked = false;
  $("analysis-details").open = false;
}
