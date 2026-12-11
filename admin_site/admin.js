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
  running: "執行中",
  failed: "執行失敗",
  done: "已完成",
  error: "部分失敗",
  unknown: "僅留存摘要",
};
let historyTasks = [],
  liveRuns = new Map(),
  pollBusy = false,
  pinnedRun = null;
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
  historyTasks = [];
  liveRuns.clear();
  pinnedRun = null;
  graph = null;
  opened.clear();
  details.clear();
  selectedSteps.clear();
  $("tasks").replaceChildren();
  $("nodes").replaceChildren();
  $("edges").replaceChildren();
  $("graphdetail").replaceChildren();
  $("community-items").replaceChildren();
  $("community-count").textContent = "";
  $("community-status").textContent = "";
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
  await pollRuns();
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
  view = id === "navgraph" ? "graph" : id === "navcommunity" ? "community" : "tasks";
  document
    .querySelectorAll("nav button")
    .forEach((b) => b.classList.toggle("active", b.id === id));
  $("operations").hidden = view !== "tasks";
  $("intel").hidden = view !== "graph";
  $("community").hidden = view !== "community";
  $("stats").hidden = view === "community";
  document.querySelector("header h2").textContent =
    view === "graph" ? "威脅情報中心" : view === "community" ? "回報與申訴工作台" : "辨識任務工作台";
  $("newtask").hidden = view !== "tasks";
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
    historyTasks = data.tasks;
    mergeLiveTasks();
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
function detailHTML(task) {
  return window.executionTraceHTML(task, selectedSteps.get(task.value));
}
function mergeLiveTasks() {
  const rows = [...liveRuns.values()].filter(
    (run) =>
      run.status === "running" ||
      opened.has("run:" + run.id) ||
      pinnedRun === run.id ||
      !historyTasks.some((t) => t.value === run.analysis_key),
  );
  const hiddenKeys = new Set(
    rows.map((run) => run.analysis_key).filter(Boolean),
  );
  const live = rows.map((run) => ({
    value: "run:" + run.id,
    content: run.content,
    level: run.result?.level || "unknown",
    execution_status:
      run.status === "running"
        ? "running"
        : run.status === "failed"
          ? "failed"
          : "done",
    last_checked: run.started_at,
    elapsed: Math.max(0, Date.now() - Date.parse(run.started_at)),
    sources: [{ source: run.source || {} }],
  }));
  tasks = [
    ...live,
    ...historyTasks.filter((task) => !hiddenKeys.has(task.value)),
  ];
}
function renderTasks() {
  const viewState = new Map();
  $("tasks")
    .querySelectorAll(".task.open")
    .forEach((row) => {
      const viewport = row.nextElementSibling?.querySelector(".trace-viewport"),
        svg = viewport?.querySelector("svg");
      if (viewport && svg)
        viewState.set(row.dataset.key, {
          x: viewport.scrollLeft,
          y: viewport.scrollTop,
          zoom: Number(svg.getAttribute("width")) / Number(svg.dataset.width),
        });
    });
  $("tasks").innerHTML =
    tasks
      .map((task) => {
        const key = task.value,
          risk = task.level || task.status,
          source = task.sources?.[0]?.source || {};
        return `<button class="task ${opened.has(key) ? "open" : ""}" data-action="toggle" data-key="${esc(key)}" aria-expanded="${opened.has(key)}"><span><strong>${esc((task.content || task.summary || key).slice(0, 65))}</strong><small>${esc(key.slice(0, 16))} · ${esc(source.username || source.platform || "公開內容查核")}</small></span><span class="risk ${["high", "medium", "low"].includes(risk) ? risk : ""}">${esc(labels[risk] || "未確認")}</span><span class="${task.execution_status === "error" ? "amber" : "green"}">${stateLabels[task.execution_status]}</span><span class="hide-mobile">${task.elapsed != null ? (task.elapsed / 1000).toFixed(1) + "s" : "未留存"}</span><span class="hide-mobile muted">${esc(date(task.last_checked))}</span><span>${opened.has(key) ? "⌃" : "⌄"}</span></button>${opened.has(key) ? `<div class="detail">${details.has(key) ? detailHTML(details.get(key)) : "正在讀取證據…"}</div>` : ""}`;
      })
      .join("") || '<div class="empty">沒有符合條件的辨識紀錄。</div>';
  $("tasks")
    .querySelectorAll(".task.open")
    .forEach((row) => {
      const state = viewState.get(row.dataset.key),
        v = row.nextElementSibling?.querySelector(".trace-viewport"),
        svg = v?.querySelector("svg");
      if (state && v && svg) {
        svg.setAttribute("width", Number(svg.dataset.width) * state.zoom);
        svg.setAttribute("height", Number(svg.dataset.height) * state.zoom);
        v.scrollLeft = state.x;
        v.scrollTop = state.y;
      }
    });
}
$("tasks").onclick = async (event) => {
  const b = event.target.closest("[data-action]");
  if (!b) return;
  const key = b.dataset.key;
  if (b.dataset.action === "toggle") {
    if (opened.has(key)) opened.delete(key);
    else {
      opened.add(key);
      renderTasks();
      try {
        if (key.startsWith("run:")) {
          const run =
            liveRuns.get(key.slice(4)) || (await api("runs/" + key.slice(4)));
          details.set(key, runTask(run));
        } else details.set(key, await api(`tasks/${encodeURIComponent(key)}`));
      } catch (error) {
        opened.delete(key);
        notice(error);
      }
    }
    renderTasks();
  } else if (b.dataset.action === "trace-node") {
    selectedSteps.set(key, b.dataset.node);
    window.selectExecutionTraceNode(
      b.closest(".detail"),
      details.get(key).runtimeTrace || details.get(key).trace,
      b.dataset.node,
    );
  } else if (
    ["trace-zoom", "trace-fit", "trace-original"].includes(b.dataset.action)
  ) {
    window.zoomExecutionTrace(
      b.closest(".detail"),
      b.dataset.action,
      Number(b.dataset.scale || 0),
    );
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
$("tasks").addEventListener("keydown", (event) => {
  const node = event.target.closest(".trace-node");
  if (node && (event.key === "Enter" || event.key === " ")) {
    event.preventDefault();
    node.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  }
});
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
  view === "graph" ? loadGraph() : view === "community" ? loadCommunity() : loadTasks();
};

const communityStates = {pending: "待審核", upheld: "保留回報", dismissed: "已撤除", accepted: "申訴成立", rejected: "申訴駁回"};
let communityVersion = 0;
async function loadCommunity() {
  const version = ++communityVersion;
  $("community-status").textContent = "正在讀取已保存的回報與申訴…";
  $("community-items").replaceChildren();
  $("community-count").textContent = "";
  try {
    const data = await api("community/items");
    if (version !== communityVersion || $("workspace").hidden) return;
    const records = [...data.reports.map((item) => ({...item, kind: "report"})), ...data.appeals.map((item) => ({...item, kind: "appeal"}))];
    $("community-count").textContent = `已載入 ${data.reports.length} 筆回報、${data.appeals.length} 筆申訴（各最多 100 筆）`;
    $("community-status").textContent = records.length ? "資料已從回報儲存庫讀取。" : "目前沒有保存期限內的回報或申訴。";
    for (const item of records) {
      const card = document.createElement("article");
      card.className = "community-item";
      card.dataset.id = item.id;
      const options = item.kind === "report" ? [["upheld", "保留回報"], ["dismissed", "撤除回報"]] : [["accepted", "接受申訴"], ["rejected", "駁回申訴"]];
      card.innerHTML = `<h4>${item.kind === "report" ? "帳號回報" : "帳號申訴"} · ${esc(item.entity.type)} · <code>${esc(item.entity.value)}</code></h4><p>狀態：<strong>${esc(communityStates[item.status] || item.status)}</strong> · 建立：${esc(date(item.created_at))}</p><p>案件：<code>${esc(item.case_id || "不適用")}</code> · 上次審核：${esc(date(item.reviewed_at))}</p>${item.text ? `<p>申訴說明：${esc(item.text)}</p>` : ""}${item.contact ? `<p>聯絡方式：${esc(item.contact)}</p>` : ""}${item.note ? `<p>審核依據：${esc(item.note)}</p>` : ""}<form><label>審核依據（必填）<textarea name="note" required maxlength="2000" rows="2"></textarea></label><div class="controls">${options.map(([value, label]) => `<button type="submit" name="decision" value="${value}">${label}</button>`).join("")}</div><p role="alert"></p></form>`;
      card.querySelector("form").onsubmit = async (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        const note = form.elements.note.value.trim();
        const errorNode = form.querySelector('[role="alert"]');
        if (!note) { errorNode.textContent = "請填寫審核依據。"; return; }
        const buttons = [...form.querySelectorAll("button")];
        buttons.forEach((button) => (button.disabled = true));
        try {
          await api("community/review", {method: "POST", body: JSON.stringify({kind: item.kind, id: item.id, decision: event.submitter.value, note})});
          await loadCommunity();
        } catch (error) {
          errorNode.textContent = error.message;
        } finally {
          buttons.forEach((button) => (button.disabled = false));
        }
      };
      $("community-items").append(card);
    }
  } catch (error) {
    if (version === communityVersion && !$("workspace").hidden) $("community-status").textContent = `讀取失敗：${error.message}，請使用重新整理重試。`;
  }
}
$("navcommunity").onclick = () => { navigate("navcommunity"); loadCommunity(); };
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
  $("analysiserror").textContent = "";
  try {
    const job = await api("tasks/start", {
      method: "POST",
      body: JSON.stringify({ content }),
    });
    pinnedRun = job.run_id;
    opened.add("run:" + job.run_id);
    $("dialog").close();
    $("search").value = "";
    $("risk").value = "all";
    $("status").value = "all";
    navigate("navall");
    await pollRuns();
  } catch (error) {
    $("analysiserror").textContent = error.message;
  } finally {
    $("start").disabled = false;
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

$("overview").onclick = () =>
  window.open(new URL("admin/overview", base), "_blank", "noopener");

function runTask(run) {
  return {
    value: "run:" + run.id,
    content: run.content,
    result: run.result || {},
    trace: run.trace,
    last_checked: run.started_at,
  };
}
async function pollRuns() {
  if (pollBusy || $("workspace").hidden || document.hidden) return;
  pollBusy = true;
  try {
    const data = await api("runs");
    if ($("workspace").hidden) return;
    let changed = false,
      completed = false;
    const previous = liveRuns;
    liveRuns = new Map(data.runs.map((run) => [run.id, run]));
    for (const run of liveRuns.values()) {
      const old = previous.get(run.id);
      if (old?.status === "running" && run.status !== "running")
        completed = true;
      if (
        JSON.stringify(old?.trace) !== JSON.stringify(run.trace) ||
        old?.status !== run.status
      )
        changed = true;
      if (
        run.status === "completed" &&
        run.analysis_key &&
        (opened.has("run:" + run.id) || pinnedRun === run.id)
      ) {
        run.result = old?.result;
        if (!run.result) {
          const saved = await api(
            "tasks/" + encodeURIComponent(run.analysis_key),
          );
          run.result = saved.result;
        }
      }
      details.set("run:" + run.id, runTask(run));
    }
    if (previous.size !== liveRuns.size) changed = true;
    if (
      changed ||
      [...liveRuns.values()].some((run) => run.status === "running")
    ) {
      mergeLiveTasks();
      renderTasks();
    }
    if (completed) await loadTasks();
    $("livestatus").textContent = [...liveRuns.values()].some(
      (run) => run.status === "running",
    )
      ? "● 即時同步中 · 1s"
      : "● 即時連線";
  } catch (error) {
    if (!$("workspace").hidden)
      $("livestatus").textContent = "● 即時連線重試中";
  } finally {
    pollBusy = false;
  }
}
setInterval(pollRuns, 1000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) pollRuns();
});
