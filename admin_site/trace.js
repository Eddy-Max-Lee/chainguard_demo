"use strict";
(() => {
  const escape = (value) =>
    String(value ?? "").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
  const statusLabels = {
    recorded: "有保存證據",
    running: "執行中",
    cache_hit: "快取命中",
    failed: "失敗",
    not_recorded: "未留存",
    not_checked: "未查詢",
    unsupported: "尚未支援",
    invalid: "格式無效",
    unavailable: "查詢未完成",
    rate_limited: "供應商限流",
    partial: "部分完成",
    blocked: "無法存取",
    forbidden: "未獲授權",
    payment_required: "需付款",
    unauthorized: "授權失敗",
    ok: "查詢完成",
    completed: "已完成",
    flagged: "歷史風險命中",
    listed: "清單命中",
    not_listed: "未命中（非安全保證）",
    no_results: "無可用來源",
    no_entities: "無可搜尋實體",
    not_configured: "未設定服務",
    disabled: "未啟用",
    empty: "無抽取結果",
    llm: "模型輸出",
    rules_fallback: "規則備援",
  };
  const bad = new Set([
    "unavailable",
    "rate_limited",
    "partial",
    "blocked",
    "forbidden",
    "payment_required",
    "unauthorized",
    "error",
    "failed",
    "timeout",
  ]);
  function lines(text, width = 24) {
    const chunks = [];
    let current = "",
      weight = 0;
    for (const ch of String(text || "")) {
      const size = /[^\x00-\xff]/.test(ch) ? 2 : 1;
      if (weight + size > width) {
        chunks.push(current);
        current = "";
        weight = 0;
      }
      current += ch;
      weight += size;
      if (chunks.length === 2) break;
    }
    if (current) chunks.push(current);
    if (chunks.length > 2) chunks[2] = chunks[2].slice(0, -1) + "…";
    return chunks;
  }
  function inspector(node) {
    return `<div class="eyebrow">${node.is_ai ? "✦ AI 推論" : escape(node.kind.toUpperCase())} / ${escape(node.id)}</div><h3>${escape(node.title)}</h3><div class="trace-status">${escape(statusLabels[node.status] || node.status)}</div><p class="trace-value">${escape(node.value)}</p>${node.data.input ? `<h4>輸入資料</h4><pre>${escape(JSON.stringify(node.data.input, null, 2))}</pre>` : ""}${node.data.output ? `<h4>輸出／求證證據</h4><pre>${escape(JSON.stringify(node.data.output, null, 2))}</pre>` : ""}<details ${node.data.input || node.data.output ? "" : "open"}><summary>完整節點資料</summary><pre>${escape(JSON.stringify(node.data, null, 2))}</pre></details>`;
  }
  window.executionTraceHTML = function (task, selection) {
    const trace = window.ChainGuardWorkflow.projectTask(task);
    task.runtimeTrace = trace;
    if (!trace) return '<div class="empty">此紀錄尚未載入分支資料。</div>';
    const layers = new Map();
    for (const node of trace.nodes) {
      if (!layers.has(node.column)) layers.set(node.column, []);
      layers.get(node.column).push(node);
    }
    const width = Math.max(
        760,
        ...[...layers.values()].map((layer) => layer.length * 235),
      ),
      height = Math.max(
        470,
        (Math.max(...trace.nodes.map((n) => n.column), 0) + 1) * 150 + 30,
      );
    const positions = new Map();
    for (const [column, layer] of layers)
      layer.forEach((node, index) =>
        positions.set(node.id, {
          x: (width * (index + 1)) / (layer.length + 1) - 100,
          y: column * 150 + 20,
        }),
      );
    const selected =
      trace.nodes.find((n) => n.id === selection) ||
      trace.nodes.find((n) => n.status === "running") ||
      trace.nodes.find((n) => n.kind === "tool") ||
      trace.nodes[0];
    const marker = "trace-arrow-" + task.value.replace(/[^a-zA-Z0-9_-]/g, "");
    const edgeHTML = trace.edges
      .map((edge) => {
        const a = positions.get(edge.source),
          b = positions.get(edge.target);
        return `<path class="trace-edge" data-source="${escape(edge.source)}" data-target="${escape(edge.target)}" d="M ${a.x + 100} ${a.y + 105} C ${a.x + 100} ${(a.y + b.y + 105) / 2}, ${b.x + 100} ${(a.y + b.y + 105) / 2}, ${b.x + 100} ${b.y - 3}" marker-end="url(#${marker})"><title>${escape(edge.label || "資料依賴")}</title></path>`;
      })
      .join("");
    const nodeHTML = trace.nodes
      .map((node) => {
        const p = positions.get(node.id),
          text = lines(node.value),
          title = lines(node.title, 28).slice(0, 2);
        return `<g class="trace-node trace-${escape(node.kind)} ${bad.has(node.status) ? "trace-warning" : ""} ${node.is_ai ? "trace-ai" : ""} ${node.status === "running" ? "trace-running" : ""} ${node.status === "not_recorded" ? "trace-unknown" : ""} ${node.id === selected.id ? "trace-selected" : ""}" tabindex="0" role="button" aria-label="${escape(node.title + "：" + node.value)}" aria-pressed="${node.id === selected.id}" data-action="trace-node" data-key="${escape(task.value)}" data-node="${escape(node.id)}" data-workflow="${escape(node.template_id || "")}"><title>${escape(node.title + "\n" + node.value + "\n" + (statusLabels[node.status] || node.status))}</title><rect x="${p.x}" y="${p.y}" width="200" height="105" rx="9"/><text x="${p.x + 12}" y="${p.y + 19}" class="trace-kind">${node.is_ai ? "✦ AI 推論" : escape(node.kind.toUpperCase())} · ${escape(statusLabels[node.status] || node.status)}</text><text class="trace-title">${title.map((line, index) => `<tspan x="${p.x + 12}" y="${p.y + 39 + index * 15}">${escape(line)}</tspan>`).join("")}</text><text class="trace-subtitle">${text
          .slice(0, 2)
          .map(
            (line, index) =>
              `<tspan x="${p.x + 12}" y="${p.y + 76 + index * 14}">${escape(line)}</tspan>`,
          )
          .join("")}</text></g>`;
      })
      .join("");
    const entities = trace.nodes.filter(
      (n) => n.kind === "entity" || n.kind === "signal",
    );
    return `<div class="detailhead"><div><h3>實際路由 · 與 Overview 共用流程 <span class="pill">${entities.length} 個抽取項目 · ${trace.nodes.filter((n) => n.kind === "tool").length} 個求證節點</span></h3><small>依實際萃取字串展開；只呈現有紀錄的路由</small></div><button class="secondary" data-action="graph" data-key="${escape(task.value)}">查看關聯圖譜 ↗</button></div><div class="trace-extracted"><strong>已抽取：</strong>${entities.length ? entities.map((n) => `<button data-action="trace-node" data-key="${escape(task.value)}" data-node="${escape(n.id)}">${escape(n.value || n.title)}</button>`).join("") : "沒有已保存的抽取項目"}</div><div class="branch-layout"><section class="branch-canvas"><div class="trace-toolbar"><span>由上往下閱讀；拖曳捲軸查看分支</span><div><button data-action="trace-zoom" data-scale="-0.15" aria-label="縮小資料流">−</button><button data-action="trace-fit">符合寬度</button><button data-action="trace-zoom" data-scale="0.15" aria-label="放大資料流">＋</button><button data-action="trace-original">100%</button></div></div><div class="trace-viewport"><svg class="trace-svg" data-width="${width}" data-height="${height}" width="${width * 0.8}" height="${height * 0.8}" viewBox="0 0 ${width} ${height}" aria-label="依實體分支的查核證據資料流"><defs><marker id="${marker}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z"/></marker></defs>${edgeHTML}${nodeHTML}</svg></div><p class="trace-notice">${escape(trace.notice)}</p></section><section class="trace-inspector" aria-live="polite">${inspector(selected)}</section></div><p class="note">原始內容：${escape(task.content || "未留存")}</p>`;
  };
  window.selectExecutionTraceNode = function (container, trace, identity) {
    const node = trace.nodes.find((n) => n.id === identity);
    if (!node) return;
    container.querySelector(".trace-inspector").innerHTML = inspector(node);
    container.querySelectorAll(".trace-node").forEach((g) => {
      const selected = g.dataset.node === identity;
      g.classList.toggle("trace-selected", selected);
      g.setAttribute("aria-pressed", selected);
    });
    container
      .querySelectorAll(".trace-edge")
      .forEach((path) =>
        path.classList.toggle(
          "trace-highlight",
          path.dataset.source === identity || path.dataset.target === identity,
        ),
      );
  };
  window.zoomExecutionTrace = function (container, action, amount = 0) {
    const svg = container.querySelector(".trace-svg"),
      viewport = container.querySelector(".trace-viewport");
    const width = Number(svg.dataset.width),
      height = Number(svg.dataset.height),
      current = Number(svg.getAttribute("width")) / width;
    const scale =
      action === "trace-fit"
        ? Math.min(1, (viewport.clientWidth - 24) / width)
        : action === "trace-original"
          ? 1
          : Math.max(0.2, Math.min(1.8, current + amount));
    svg.setAttribute("width", width * scale);
    svg.setAttribute("height", height * scale);
  };
})();
