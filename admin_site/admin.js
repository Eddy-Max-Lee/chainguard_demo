"use strict";
const $ = (id) => document.getElementById(id);
const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const base = new URL(
  location.pathname.endsWith("/") ? "../" : "./",
  location.href,
);
const labels = {
  high: "高風險",
  medium: "待確認",
  low: "低風險訊號",
  unknown: "未確認",
};
const stateLabels = {
  done: "已完成",
  error: "部分失敗",
  unknown: "僅留存摘要",
};
let tasks = [],
  graph = null,
  opened = new Set(),
  details = new Map(),
  selectedSteps = new Map();
let sharedOnly = false,
  riskOnly = false,
  view = "tasks",
  requestVersion = 0,
  graphVersion = 0;
async function api(path, options = {}) {
  const response = await fetch(new URL(`api/admin/${path}`, base), {
    ...options,
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      "X-ChainGuard-Request": "1",
      ...options.headers,
    },
  });
  const data = await response.json();
  if (response.status === 401 && path !== "login") showLogin();
  if (!response.ok)
    throw new Error(
      typeof data.detail === "string" ? data.detail : "請確認輸入資料後重試",
    );
  return data;
}
function showLogin() {
  $("workspace").hidden = true;
  $("loginpanel").hidden = false;
  tasks = [];
  graph = null;
  opened.clear();
  details.clear();
  selectedSteps.clear();
  $("tasks").replaceChildren();
  $("nodes").replaceChildren();
  $("edges").replaceChildren();
  $("graphdetail").replaceChildren();
  $("analysisresult").replaceChildren();
  $("dialog").close();
}
function notice(error) {
  $("notice").textContent = error?.message || error || "";
}
function date(value) {
  return value
    ? new Date(value).toLocaleString("zh-TW", { hour12: false })
    : "未留存";
}
async function enter() {
  $("loginpanel").hidden = true;
  $("workspace").hidden = false;
  $("loginerror").textContent = "";
  notice("");
  await loadTasks();
}
$("loginform").onsubmit = async (event) => {
  event.preventDefault();
  $("loginbutton").disabled = true;
  $("loginerror").textContent = "";
  try {
    await api("login", {
      method: "POST",
      body: JSON.stringify({ password: $("password").value }),
    });
    $("password").value = "";
    await enter();
  } catch (error) {
    $("loginerror").textContent = error.message;
  } finally {
    $("loginbutton").disabled = false;
  }
};
$("logout").onclick = async () => {
  try {
    await api("logout", { method: "POST" });
    showLogin();
  } catch (error) {
    notice(error);
  }
};
function navigate(id) {
  view = id === "navgraph" ? "graph" : "tasks";
  document
    .querySelectorAll("nav button")
    .forEach((b) => b.classList.toggle("active", b.id === id));
  $("operations").hidden = view !== "tasks";
  $("intel").hidden = view !== "graph";
  document.querySelector("header h2").textContent =
    view === "graph" ? "威脅情報中心" : "辨識任務工作台";
  $("newtask").hidden = view === "graph";
  notice("");
}
async function loadTasks() {
  const version = ++requestVersion;
  const params = new URLSearchParams({
    query: $("search").value,
    risk: $("risk").value,
    status: $("status").value,
  });
  try {
    const data = await api(`tasks?${params}`);
    if (version !== requestVersion || $("workspace").hidden) return;
    tasks = data.tasks;
    $("stats").innerHTML = [
      ["辨識任務", data.stats.total, "七天內資料庫紀錄", ""],
      ["高風險", data.stats.high, "最近 200 筆紀錄", "red"],
      ["已完成", data.stats.done, "最近 200 筆紀錄", "green"],
      ["部分失敗", data.stats.error, "最近 200 筆紀錄", "amber"],
    ]
      .map(
        ([title, n, note, c]) =>
          `<div class="stat"><small>${title}</small><strong class="${c}">${n}</strong><small>${note}</small></div>`,
      )
      .join("");
    $("count").textContent =
      `顯示 ${tasks.length} 筆${data.truncated ? " · 僅載入最近 200 筆" : ""} · 實際歷史紀錄`;
    renderTasks();
  } catch (error) {
    notice(error);
  }
}
function steps(task) {
  const r = task.result || {};
  return [
    [
      "接收辨識請求",
      "歷史原文與公開來源",
      { content: task.content, sources: task.sources },
    ],
    [
      "實體抽取",
      "網址、錢包與帳號",
      { links: r.links, addresses: r.addresses, accounts: r.accounts },
    ],
    [
      "工具與執行模式",
      "實際回傳模式",
      {
        mode: r.mode,
        model: r.model,
        cache: r.cache,
        content_status: r.content_status,
      },
    ],
    [
      "安全情資查詢",
      "網址與錢包安全查核",
      { links: r.links, addresses: r.addresses },
    ],
    [
      "話術與事實查核",
      "語意訊號及查證結果",
      { signals: r.signals, fact_check: r.fact_check },
    ],
    [
      "公開情資比對",
      "實體、帳號與轉貼查證",
      {
        search_check: r.search_check,
        account_check: r.account_check,
        repost_check: r.repost_check,
      },
    ],
    [
      "風險融合",
      "歷史風險與不確定資訊",
      {
        level: r.level || task.level || task.status,
        summary: r.summary || task.summary,
      },
    ],
    [
      "結果與下一步",
      "已保存的查核結論",
      {
        final_summary: r.final_summary || task.final_summary,
        recommendations: r.recommendations,
      },
    ],
  ];
}
function detailHTML(task) {
  const list = steps(task),
    index = selectedSteps.get(task.value) ?? 3,
    step = list[index];
  const payload = JSON.stringify(step[2], null, 2);
  return `<div class="detailhead"><div><h3>查核證據流程 <span class="pill">8 STEPS</span></h3><small>依留存結果呈現；沒有留存的步驟不推定已執行</small></div><button class="secondary" data-action="graph" data-key="${esc(task.value)}">查看關聯圖譜 ↗</button></div><div class="details"><div class="canvas"><div class="flow">${list.map((s, i) => `<button class="node ${i === index ? "selected" : ""}" data-action="step" data-key="${esc(task.value)}" data-step="${i}"><span class="num">${String(i + 1).padStart(2, "0")} / EVIDENCE</span><b>${s[0]}</b><small>${s[1]}</small></button>`).join("")}</div></div><div class="evidence"><div class="eyebrow">STEP ${index + 1} / RETAINED EVIDENCE</div><h3>${step[0]}</h3><p class="sub">${step[1]}</p><pre>${esc(payload === "{}" ? "此步驟沒有留存詳細資料。" : payload)}</pre><small>查核時間：${esc(date(task.last_checked))}</small></div></div><p class="note">原始內容：${esc(task.content || "未留存")}</p>`;
}
function renderTasks() {
  $("tasks").innerHTML =
    tasks
      .map((task) => {
        const key = task.value,
          risk = task.level || task.status,
          source = task.sources?.[0]?.source || {};
        return `<button class="task ${opened.has(key) ? "open" : ""}" data-action="toggle" data-key="${esc(key)}" aria-expanded="${opened.has(key)}"><span><strong>${esc((task.content || task.summary || key).slice(0, 65))}</strong><small>${esc(key.slice(0, 16))} · ${esc(source.username || source.platform || "公開內容查核")}</small></span><span class="risk ${["high", "medium", "low"].includes(risk) ? risk : ""}">${esc(labels[risk] || "未確認")}</span><span class="${task.execution_status === "error" ? "amber" : "green"}">${stateLabels[task.execution_status]}</span><span class="hide-mobile">未留存</span><span class="hide-mobile muted">${esc(date(task.last_checked))}</span><span>${opened.has(key) ? "⌃" : "⌄"}</span></button>${opened.has(key) ? `<div class="detail">${details.has(key) ? detailHTML(details.get(key)) : "正在讀取證據…"}</div>` : ""}`;
      })
      .join("") || '<div class="empty">沒有符合條件的辨識紀錄。</div>';
}
$("tasks").onclick = async (event) => {
  const b = event.target.closest("button[data-action]");
  if (!b) return;
  const key = b.dataset.key;
  if (b.dataset.action === "toggle") {
    if (opened.has(key)) opened.delete(key);
    else {
      opened.add(key);
      renderTasks();
      try {
        details.set(key, await api(`tasks/${encodeURIComponent(key)}`));
      } catch (error) {
        opened.delete(key);
        notice(error);
      }
    }
    renderTasks();
  } else if (b.dataset.action === "step") {
    selectedSteps.set(key, Number(b.dataset.step));
    renderTasks();
  } else if (b.dataset.action === "graph") {
    const task = details.get(key),
      source = task.sources?.[0]?.source || {};
    $("graphquery").value = source.username
      ? "@" + source.username.replace(/^@/, "")
      : task.result?.addresses?.[0]?.address ||
        task.result?.links?.[0]?.url ||
        "";
    navigate("navgraph");
    await loadGraph();
  }
};
let searchTimer;
$("search").oninput = () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadTasks, 250);
};
["risk", "status"].forEach((id) => ($(id).onchange = loadTasks));
["navall", "navrisk", "naverror"].forEach(
  (id) =>
    ($(id).onclick = () => {
      navigate(id);
      $("search").value = "";
      $("risk").value = id === "navrisk" ? "high" : "all";
      $("status").value = id === "naverror" ? "error" : "all";
      loadTasks();
    }),
);
$("navgraph").onclick = () => {
  navigate("navgraph");
  loadGraph();
};
$("backtasks").onclick = () => {
  navigate("navall");
  loadTasks();
};
$("refresh").onclick = () => {
  details.clear();
  view === "graph" ? loadGraph() : loadTasks();
};
$("newtask").onclick = () => {
  $("analysiserror").textContent = "";
  $("analysisresult").hidden = true;
  $("dialog").showModal();
};
$("cancel").onclick = () => $("dialog").close();
$("start").onclick = async () => {
  const content = $("sample").value.trim();
  if (content.length < 4) {
    $("analysiserror").textContent = "請輸入至少 4 個字。";
    return;
  }
  $("start").disabled = true;
  $("start").textContent = "查核中…";
  $("analysiserror").textContent = "";
  try {
    const result = await api("analyze", {
      method: "POST",
      body: JSON.stringify({ content }),
    });
    $("analysisresult").textContent = JSON.stringify(result, null, 2);
    $("analysisresult").hidden = false;
    $("search").value = "";
    $("risk").value = "all";
    $("status").value = "all";
    details.clear();
    await loadTasks();
  } catch (error) {
    $("analysiserror").textContent = error.message;
  } finally {
    $("start").disabled = false;
    $("start").textContent = "開始查核";
  }
};
async function loadGraph() {
  const version = ++graphVersion;
  const params = new URLSearchParams({
    query: $("graphquery").value,
    shared_only: sharedOnly,
    risk_only: riskOnly,
    limit: 200,
  });
  try {
    const result = await api(`graph?${params}`);
    if (version !== graphVersion || $("workspace").hidden) return;
    graph = result;
    $("graphcount").textContent =
      `${graph.stats.accounts} 個帳號 · ${graph.stats.shared_indicators} 個共同指標 · ${graph.stats.links} 條關聯${graph.truncated ? " · 已達顯示上限" : ""}`;
    $("logs").textContent =
      `資料來源：專案威脅資料庫\n已載入 ${graph.stats.posts} 篇公開貼文的觀察證據。\n${graph.notice}`;
    drawGraph();
  } catch (error) {
    notice(error);
  }
}
function svgElement(tag, attributes, parent, text) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  Object.entries(attributes).forEach(([k, v]) => el.setAttribute(k, v));
  if (text != null) el.textContent = text;
  parent.append(el);
  return el;
}
function drawGraph() {
  $("edges").replaceChildren();
  $("nodes").replaceChildren();
  $("graphdetail").replaceChildren();
  const accounts = graph.nodes.filter((n) => n.kind === "account"),
    indicators = graph.nodes.filter((n) => n.kind !== "account");
  const positions = new Map(),
    height = Math.max(
      470,
      Math.max(accounts.length, indicators.length) * 85 + 50,
    );
  document
    .querySelector("#intel svg")
    .setAttribute("viewBox", `0 0 840 ${height}`);
  for (const [column, list] of [
    [0, accounts],
    [1, indicators],
  ])
    list.forEach((n, i) =>
      positions.set(n.id, {
        x: column ? 625 : 190,
        y: 55 + (i * (height - 80)) / Math.max(1, list.length),
      }),
    );
  graph.edges.forEach((edge) => {
    const a = positions.get(edge.source),
      b = positions.get(edge.target);
    svgElement(
      "path",
      {
        d: `M${a.x} ${a.y} C420 ${a.y},420 ${b.y},${b.x} ${b.y}`,
        class: `edge ${edge.risk === "flagged" ? "hot" : ""}`,
      },
      $("edges"),
    );
  });
  graph.nodes.forEach((node) => {
    const p = positions.get(node.id),
      g = svgElement(
        "g",
        {
          class: `node ${node.kind === "account" ? "account" : "indicator"} ${node.risk === "flagged" ? "flagged" : ""}`,
          tabindex: 0,
          role: "button",
          "aria-label": node.value,
          "data-id": node.id,
        },
        $("nodes"),
      );
    svgElement("circle", { cx: p.x, cy: p.y, r: 25, "stroke-width": 1.5 }, g);
    svgElement(
      "text",
      { x: p.x, y: p.y + 7, class: "symbol" },
      g,
      node.kind === "account"
        ? "@"
        : node.kind === "wallet"
          ? "₿"
          : node.kind === "channel"
            ? "◇"
            : "◎",
    );
    svgElement(
      "text",
      { x: p.x, y: p.y + 42 },
      g,
      node.value.length > 38 ? node.value.slice(0, 35) + "…" : node.value,
    );
    g.onclick = () => selectNode(node);
    g.onkeydown = (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        selectNode(node);
      }
    };
  });
  if (graph.nodes.length)
    selectNode(graph.nodes.find((n) => n.risk === "flagged") || graph.nodes[0]);
  else
    $("graphdetail").textContent =
      "沒有符合條件的關聯。圖譜需要已保存的公開貼文作者與錢包／網址觀察證據；手動文字紀錄不會被推定為帳號所有權。";
}
function selectNode(node) {
  document
    .querySelectorAll("#nodes .node")
    .forEach((g) => g.classList.toggle("selected", g.dataset.id === node.id));
  const evidence = node.evidence || [],
    keys = [...new Set(evidence.map((e) => e.analysis_key).filter(Boolean))];
  $("graphdetail").innerHTML =
    `<div class="risk ${node.risk === "flagged" ? "high" : ""}">${node.risk === "flagged" ? "歷史風險標記" : "未確認風險"}</div><small>${esc(node.kind)}</small><h2>${esc(node.value)}</h2><p>來源帳號數：${esc(node.account_count)} · 證據 ${evidence.length} 筆</p><h3>公開觀察證據</h3>${evidence.map((e) => `<div class="evidence"><b>${esc(e.account || "")}</b><small>${esc(e.post_id || "")}</small><pre>${esc(JSON.stringify(e, null, 2))}</pre></div>`).join("")}<h3>關聯辨識任務</h3>${keys.map((key, i) => `<button class="casejump" data-key="${esc(key)}">${i + 1} · ${esc(key.slice(0, 20))} ↗</button>`).join("")}`;
  $("graphdetail")
    .querySelectorAll("[data-key]")
    .forEach(
      (b) =>
        (b.onclick = async () => {
          const key = b.dataset.key;
          try {
            const task = await api(`tasks/${encodeURIComponent(key)}`);
            navigate("navall");
            $("search").value = key;
            $("risk").value = "all";
            $("status").value = "all";
            details.set(key, task);
            opened.add(key);
            await loadTasks();
          } catch (error) {
            notice(error);
          }
        }),
    );
}
$("graphsearch").onclick = loadGraph;
$("graphquery").onkeydown = (e) => {
  if (e.key === "Enter") loadGraph();
};
$("shared").onclick = () => {
  sharedOnly = !sharedOnly;
  $("shared").textContent = sharedOnly ? "顯示全部指標" : "只看共同指標";
  loadGraph();
};
$("filter").onclick = () => {
  riskOnly = !riskOnly;
  $("filter").textContent = riskOnly ? "顯示全部風險" : "只看高風險連線";
  loadGraph();
};
$("reset").onclick = () => {
  sharedOnly = riskOnly = false;
  $("graphquery").value = "";
  $("shared").textContent = "只看共同指標";
  $("filter").textContent = "只看高風險連線";
  loadGraph();
};
$("scan").onclick = loadGraph;
api("session")
  .then(enter)
  .catch((error) => {
    if (error.message !== "請先登入管理後台")
      $("loginerror").textContent = error.message;
  });
