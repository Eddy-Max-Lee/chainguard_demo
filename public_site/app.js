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
  } else if (["lookup", "flag", "appeal", "appeal-status"].includes(action)) {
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
    "image-remove",
    "lookup-button",
    "flag-button",
    "appeal-button",
    "appeal-status-button",
  ])
    $(id).disabled = value;
  $("lookup-button").textContent =
    value && action === "lookup" ? "查詢中…" : "查詢";
  $("check-button").disabled = value;
  $("post").disabled = value;
  $("consent").disabled = value;
  $("send").disabled = value;
  $("clear").disabled = value;
  $("example").disabled = value;
  $("check-button").textContent =
    value && action === "check" ? "正在查詢與分析，請稍候…" : "開始審查";
  $("send").textContent = value && action === "chat" ? "…" : "↑";
  if (!$("chat-status").classList.contains("is-error"))
    $("chat-status").textContent = value
      ? action === "ocr" ? "正在辨識圖片文字…" : "正在處理，AI 回覆通常需要 10–40 秒…"
      : "訊息會傳送至 AI 服務。";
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
        "早安",
        "晚安",
        "報備",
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
        "很快就叫你寶貝、說想跟你結婚",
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

const entityLabels = {
  exchange: "交易所候選",
  organization: "機構",
  person: "人物",
  project: "專案",
  token: "代幣",
  product: "產品",
  campaign: "活動／計畫",
};
function renderSearchEvidence(data) {
  const entities = data.named_entities || [];
  $("names-section").hidden = !entities.length;
  $("named-entities").replaceChildren(
    ...entities.map((e) => {
      const card = node("article", undefined, "name-evidence");
      card.append(
        node("h4", `${entityLabels[e.type] || "名稱"} · ${e.mention}`),
      );
      if (e.canonical_name && e.canonical_name !== e.mention)
        card.append(node("p", `候選正式名稱：${e.canonical_name}`));
      card.append(
        node("p", `原文描述：${e.context_role || "待確認"}`),
        node("blockquote", e.quote),
      );
      return card;
    }),
  );
  const search = data.search_check;
  $("search-section").hidden = !search;
  $("search-status").textContent = search?.notice || "搜尋尚未執行。";
  $("search-time").textContent = search?.checked_at
    ? `${search.provider || "搜尋服務"} · ${search.cache?.hit ? "重用歷史搜尋" : "查詢時間"}：${search.checked_at}`
    : "";
  $("search-queries").replaceChildren(
    ...(search?.queries || []).map((q) =>
      node("li", `${q.query}（${q.status === "ok" ? "已搜尋" : "尚未完成"}）`),
    ),
  );
  $("search-findings").replaceChildren(
    ...(search?.findings || []).map((f) => {
      const name =
        entities.find((e) => e.id === f.entity_id)?.mention || "名稱";
      return node(
        "p",
        `${name}：${f.summary}［${(f.source_ids || []).join("、")}］`,
      );
    }),
  );
  $("search-sources").replaceChildren();
  for (const s of search?.sources || []) {
    try {
      const url = new URL(s.url);
      if (url.protocol !== "https:" || url.username || url.password) continue;
      const card = node("article", undefined, "name-evidence");
      const a = node("a", `${s.id} · ${s.title || url.hostname} ↗`);
      a.href = url.href;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      card.append(a, node("p", s.content || "未提供摘要", "small-note"));
      $("search-sources").append(card);
    } catch (_) {
      /* Invalid evidence URLs are omitted. */
    }
  }
}
function renderInputEvidence(data) {
  const evidence = data.input_evidence;
  const images = evidence?.images || [];
  const panel = $("input-evidence-body");
  panel.replaceChildren();
  $("input-evidence").open = false;
  $("input-evidence-summary").textContent = `本次查核輸入${images.length ? `（圖片 ${images.length} 張${evidence.submitted_text ? "、文字／連結" : ""}）` : ""}`;
  if (evidence) {
    panel.append(node("h4", "你送出的文字／連結"), node("pre", evidence.submitted_text || "未輸入文字（僅圖片）"));
  } else {
    panel.append(node("p", "原始送出內容未另外保留；以下列出此案件可確認的分析資料。"));
  }
  if (images.length) {
    for (const [i, image] of images.entries()) {
      panel.append(node("h4", `圖片 ${i + 1}：${image.included ? "辨識文字已納入查核" : "未納入查核"}`),
        node("p", `辨識狀態：${image.status === "completed" ? "完成" : image.status} · ${image.engine || "OCR"}`),
        node("pre", image.text || "未取得辨識文字"));
    }
  } else if (data.ocr) {
    panel.append(node("p", `貼文圖片：共 ${data.ocr.total ?? "未知"} 張，嘗試 ${data.ocr.attempted ?? "未知"} 張，成功辨識 ${data.ocr.completed ?? "未知"} 張。`));
  } else {
    panel.append(node("p", evidence ? "未附加圖片；未執行附加圖片 OCR。" : "沒有可確認的圖片辨識紀錄。"));
  }
  if (data.content_status === "public_threads_metadata")
    panel.append(node("p", "連結只取得 Threads 公開描述，未取得貼文圖片；如需查核圖片內容，請附加圖片。"));
  panel.append(node("h4", "實際送入分析的內容"), node("pre", evidence?.analyzed_text || data.analyzed_text || "未取得分析原文"));
  panel.append(node("p", "OCR 可能誤讀或遺漏；圖片納入表示已分析辨識文字，不代表已確認圖片真偽。", "small-note"));
}
function renderAccountResearch(data) {
  const accounts = data.account_entities || [];
  const research = data.account_check;
  $("account-research-section").hidden = !accounts.length;
  const roles = {source_author:"發文者",quoted_author:"被引用／原作者",mentioned:"文中提及",unknown:"角色未確認"};
  $("account-entities").replaceChildren(...accounts.map(a => {
    const card = node("article",undefined,"name-evidence");
    card.append(node("h4",`@${a.handle}${a.display_name ? ` · ${a.display_name}` : ""}`),
      node("p",`平台：${a.platform === "unknown" ? "尚未確認" : a.platform}；${roles[a.role] || "角色未確認"}${a.origin === "source_url" ? "（依來源網址）" : "（文字／OCR語境候選）"}；身分尚未核驗。`),
      node("blockquote",a.quote));
    return card;
  }));
  $("account-search-status").textContent = research
    ? `${research.notice}${research.checked_at ? ` ${research.cache?.hit ? "歷史搜尋" : "查詢時間"}：${research.checked_at}` : ""}`
    : "帳號搜尋尚未執行。";
  const verdicts = {impersonation_reported:"來源有冒用指稱",scam_association_reported:"來源有涉詐關聯指稱",identity_unverified:"證據不足／身分未確認"};
  $("account-assessments").replaceChildren(...(research?.assessments || []).map(a => {
    const handle = accounts.find(e => e.id === a.account_id)?.handle || a.account_id;
    const card = node("article",undefined,"name-evidence");
    card.append(node("h4",`@${handle}：${a.searched === false ? "本次未檢索" : verdicts[a.verdict] || "待查證"}`),node("p",a.summary));
    for (const e of a.evidence || []) {
      card.append(node("blockquote",`${e.quote}［${e.source_id}］`));
    }
    return card;
  }));
  $("account-queries").replaceChildren(...(research?.queries || []).map(q => node("li",q.query)));
  $("account-sources").replaceChildren();
  for (const s of research?.sources || []) {
    try {
      const url = new URL(s.url);
      if (url.protocol !== "https:" || url.username || url.password) continue;
      const a = node("a",`${s.id} · ${s.title || url.hostname} ↗`);
      a.href = url.href; a.target = "_blank"; a.rel = "noopener noreferrer";
      const card = node("article",undefined,"name-evidence");
      card.append(a,node("p",s.content,"small-note"));
      $("account-sources").append(card);
    } catch (_) { /* Invalid references are not rendered. */ }
  }
}
function renderAnalysis(data) {
  renderAccountResearch(data);
  const repost = data.repost_check;
  $("repost-section").hidden = !repost || repost.status === "not_detected";
  $("repost-status").textContent = repost?.notice || "";
  $("repost-accounts").textContent = repost ? `來源帳號：${repost.source_author || "未確認"}；內容標頭：${repost.claimed_author || "未確認"}。${repost.author_source === "text_candidate" ? "帳號來自文字／OCR候選，須核對完整網址。" : "依公開貼文網址比對。"}` : "";
  $("repost-evidence").replaceChildren();
  for (const evidence of repost?.evidence || []) {
    try {
      const url = new URL(evidence.url);
      if (url.protocol !== "https:" || url.hostname !== "www.threads.com" || url.username || url.password) continue;
      const a = node("a", "查看原作者公開聲明 ↗");
      a.href = url.href; a.target = "_blank"; a.rel = "noopener noreferrer";
      $("repost-evidence").append(a, node("blockquote", evidence.quote), node("p", `來源核對時間：${evidence.checked_at || "未提供"}`, "small-note"));
    } catch (_) { /* Invalid references are not rendered. */ }
  }
  renderInputEvidence(data);
  renderSearchEvidence(data);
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
    $("image-ocr-provenance").textContent = `圖片文字來源：${ocr.engine || "未提供"}；共 ${count(ocr.total)} 張圖片，已嘗試 ${count(ocr.attempted)} 張、成功辨識 ${count(ocr.completed)} 張。${incomplete}請對照原圖核對錢包地址、帳號與數字；這不代表已查證圖片真偽。${ocr.notice || ""}`;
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
    const tw = link.tw_lists;
    if (tw && link.provider !== tw.provider)
      row.append(node("p", `${tw.provider}：${tw.notice || "未比對"}`));
    if (link.detected_from)
      row.append(
        node(
          "p",
          link.detected_from === "model"
            ? "由 AI 從變形寫法還原的網域，請核對原文"
            : "從文字辨識的網域（原文未附連結）",
          "small-note",
        ),
      );
    for (const m of tw?.matches?.slice(0, 3) || [])
      row.append(
        node(
          "p",
          `${m.title}｜${m.matched}${m.label ? `｜${m.label}` : ""}${m.last_seen ? `｜最近 ${m.last_seen}` : ""}`,
          "small-note",
        ),
      );
    if (
      link.status === "flagged" ||
      link.flags?.length ||
      tw?.status === "listed"
    )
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

// 圖片只留在頁面記憶體，開始審查後才自動上傳辨識。
let selectedImage = "", imageReadVersion = 0, imageReading = false;
function resetImage() {
  imageReadVersion++;
  selectedImage = "";
  imageReading = false;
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
  imageReading = true;
  const reader = new FileReader();
  reader.onload = () => {
    if (version !== imageReadVersion) return;
    imageReading = false;
    selectedImage = String(reader.result);
    $("image-preview").src = selectedImage;
    $("image-preview-wrap").hidden = false;
    $("image-ocr-status").textContent = "圖片已附加，按「開始審查」後會自動辨識，並與文字一起查核。";
  };
  reader.onerror = () => {
    if (version === imageReadVersion) { imageReading = false; showError("ocr", "圖片讀取失敗，請重新選擇。"); }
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
async function recognizeForCheck(content) {
  try {
    $("image-ocr-status").textContent = "正在辨識圖片文字，完成後會自動整合查核…";
    const result = await api("ocr", { image: selectedImage, consent: true });
    const text = typeof result.text === "string" ? result.text.trim() : "";
    $("image-ocr-text").value = text;
    if (result.status !== "completed" || !text)
      throw new Error("圖片未取得可用文字，本次未送出查核；這不代表安全。請換清晰圖片或移除圖片後重試。");
    if (result.truncated || content.length + text.length + 30 > 8000) {
      $("image-ocr-copy").hidden = false;
      throw new Error("圖片文字截短或整合後超過 8,000 字，本次未送出查核。請拆圖或複製下方文字、縮短並移除圖片後重試。");
    }
    if (!result.ocr_id) throw new Error("圖片辨識紀錄未取得，本次未送出查核，請重試。");
    $("image-ocr-status").textContent = "圖片文字已辨識，正在與輸入內容一起查核。";
    return result.ocr_id;
  } catch (error) {
    showError("ocr", error.message);
    throw error;
  }
}

// 8 自訂表單驗證：錯誤寫在欄位旁邊
function validateCheckForm() {
  const text = $("post").value.trim();
  let msg = "";
  if (imageReading) {
    msg = "圖片仍在讀取，請稍候再開始審查。";
  } else if (text.length < 4 && !selectedImage) {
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
    String((text.length < 4 && !selectedImage) || text.length > 8000),
  );
  $("consent").setAttribute(
    "aria-invalid",
    String(
      !!msg && (text.length >= 4 || !!selectedImage) && text.length <= 8000 && !$("consent").checked,
    ),
  );
  document
    .querySelector(".consent-row")
    .classList.toggle(
      "invalid",
      !!msg && !$("consent").checked && (text.length >= 4 || !!selectedImage) && text.length <= 8000,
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
      const content = $("post").value.trim();
      const payload = { content };
      if (selectedImage) payload.ocr_id = await recognizeForCheck(content);
      result = await api("analyze", payload);
      if (selectedImage) $("image-ocr-status").textContent = "圖片辨識文字已納入本次查核，請展開結果的「本次查核輸入」核對。";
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
// 6 下載「人看得懂」的查核報告（純文字），可直接提供給 165 或銀行
function buildReport() {
  const now = new Date();
  const time = now.toLocaleString("zh-TW", { hour12: false });
  const H = (t) => `\n【${t}】`;
  const out = ["ChainGuard 查核報告", `產生時間：${time}`];
  const links = analysis
    ? [...(analysis.links || []), ...(analysis.addresses || [])]
    : [];

  // 1. 重點摘要：承辦人員或家人只看這段也能懂
  out.push(H("重點摘要"));
  if (analysis) {
    const level = RISK_LEVELS[analysis.level] || RISK_LEVELS.unknown;
    out.push(`・風險等級：${level.name}（${level.hint}）`);
    if (analysis.cache)
      out.push(
        `・情報來源：${analysis.cache.hit ? "沿用先前結果" : "本次整理（部分情報可能沿用快取）"}；查核時間：${analysis.cache.checked_at || "未提供"}；有效至：${analysis.cache.expires_at || "僅供歷史紀錄"}`,
      );
    const stages = detectStages(analysis);
    const last = stages.map((s) => s.hit).lastIndexOf(true);
    if (last >= 0) {
      const kind = stages[0].isRomance ? "，可能與感情＋投資詐騙手法相似" : "";
      out.push(
        `・可能階段：殺豬盤第 ${last + 1} 步「${stages[last].label}」${kind}（依內容推測，非認定）`,
      );
    }
    const quotes = (analysis.signals || [])
      .slice(0, 3)
      .map((s) => `「${s.quote}」`);
    if (quotes.length) out.push(`・關鍵話術：${quotes.join("、")}`);
    if (links.length)
      out.push(
        `・涉及網址／地址：${links.map((l) => l.url || l.address).join("、")}`,
      );
    out.push(`・結論：${analysis.title || ""}。${analysis.summary || ""}`);
  } else {
    out.push("・這次還沒有查核結果。");
  }

  // 2. 報案清單
  out.push(
    H("報案時請準備"),
    "☐ 這份報告",
    "☐ 轉帳或交易紀錄（時間、金額、對方帳號）",
    "☐ 若是加密貨幣：交易編號（TxID）、對方錢包地址、使用的交易所",
    "☐ 和對方的完整對話截圖（包含對方的帳號頁面）",
    "☐ 對方給的網址、App 名稱或群組名稱",
    "撥打 165 反詐騙諮詢專線，或到最近的警察局報案。",
  );

  // 3. 詳細內容
  if (analysis) {
    out.push(H("詳細內容"));
    if (analysis.account_entities?.length) {
      out.push("結構化帳號：");
      for (const a of analysis.account_entities) out.push(`@${a.handle}；平台：${a.platform}；角色候選：${a.role}`,a.quote);
      out.push("帳號檢索：",analysis.account_check?.notice || "尚未搜尋");
      for (const a of analysis.account_check?.assessments || []) out.push(`${a.account_id}：${a.verdict}；${a.summary}`,...(a.evidence || []).map(e => `${e.source_id}：${e.quote}`));
      for (const s of analysis.account_check?.sources || []) out.push(`${s.id} · ${s.title}：${s.url}`);
    }
    if (analysis.repost_check) {
      out.push("帳號與內容來源：", analysis.repost_check.notice || "");
      for (const e of analysis.repost_check.evidence || []) out.push(e.url, e.quote);
    }
    if (analysis.input_evidence) {
      const e = analysis.input_evidence;
      out.push("本次查核輸入：", e.submitted_text || "僅圖片、無手動文字");
      for (const [i, image] of (e.images || []).entries())
        out.push(`圖片 ${i + 1}：${image.included ? "辨識文字已納入" : "未納入"}；${image.status}`, image.text || "");
      if (!e.images?.length) out.push("未附加圖片");
    }
    const nums = ["一", "二", "三", "四"];
    let n = 0;
    if (analysis.signals?.length) {
      out.push(`${nums[n++]}、值得注意的訊號`);
      analysis.signals.forEach((s, i) =>
        out.push(`  ${i + 1}. ${s.label}`, `     原文：「${s.quote}」`),
      );
    }
    if (links.length) {
      out.push(`${nums[n++]}、連結與地址查詢`);
      links.forEach((l) => {
        const flags = l.flags?.length
          ? `命中風險標籤：${l.flags.join("、")}`
          : l.status === "ok"
            ? "未命中已知標籤（不代表安全）"
            : "情報未取得";
        out.push(
          `  - ${l.url || l.address}（${l.provider || "GoPlus"}：${l.notice || flags}）`,
        );
        if (l.tw_lists && l.provider !== l.tw_lists.provider)
          out.push(`    ${l.tw_lists.provider}：${l.tw_lists.notice || "未比對"}`);
      });
    }
    if (analysis.named_entities?.length) {
      out.push("辨識出的名稱（原文描述，尚待查證）：");
      for (const e of analysis.named_entities)
        out.push(
          `${entityLabels[e.type] || "名稱"}：${e.mention}；候選正式名稱：${e.canonical_name || e.mention}`,
          `原文描述：${e.context_role || "待確認"}；原文證據：${e.quote}`,
        );
    }
    if (analysis.search_check) {
      const s = analysis.search_check;
      out.push(
        "搜尋查證：",
        `${s.provider} · ${s.checked_at || "未搜尋"}`,
        s.notice || s.status,
      );
      for (const q of s.queries || [])
        out.push(`查詢：${q.query}（${q.status}）`);
      for (const f of s.findings || [])
        out.push(`${f.entity_id}：${f.summary}［${f.source_ids.join("、")}］`);
      for (const source of s.sources || [])
        out.push(
          `${source.id} · ${source.title}：${source.url}`,
          source.content,
        );
    }
    if (analysis.final_summary) out.push("綜合總結：", analysis.final_summary);
    if (analysis.fact_check)
      out.push(
        "事實查核：",
        analysis.fact_check.notice || analysis.fact_check.status || "",
        analysis.fact_check.feedback || "",
        ...(analysis.fact_check.sources || []).map((s) => s.url || ""),
      );
    out.push(
      `${nums[n++]}、查核的原文`,
      analysis.analyzed_text || "（未保留已查核的原文）",
    );
  }
  if (transcript.length) {
    out.push(H("聊天紀錄"));
    transcript.forEach((m) =>
      out.push(
        `${m.source === "threads" ? (m.role === "user" ? "Threads 上的提問" : "ChainGuard · Threads 公開回覆") : m.role === "user" ? "我" : "ChainGuard"}：${m.content}`,
      ),
    );
  }
  out.push(
    "",
    "說明：本報告為風險初篩與一般支持資訊，不是律師意見或犯罪認定。",
  );
  return { text: out.join("\n"), now };
}
function downloadReport() {
  const { text, now } = buildReport();
  const pad = (n) => String(n).padStart(2, "0");
  const stamp = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`;
  const url = URL.createObjectURL(
    new Blob(["\ufeff" + text], { type: "text/plain;charset=utf-8" }),
  );
  const a = node("a");
  a.href = url;
  a.download = `ChainGuard查核報告-${stamp}.txt`;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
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
  for (const id of [
    "lookup-input",
    "appeal-text",
    "appeal-contact",
    "appeal-ticket",
  ])
    $(id).value = "";
  $("lookup-kind").value = "";
  $("lookup-type").hidden = true;
  $("lookup-result").hidden = true;
  $("appeal-done").hidden = true;
  $("appeal-status-result").hidden = true;
  $("flag-consent").checked = false;
  $("analysis-details").open = false;
}
