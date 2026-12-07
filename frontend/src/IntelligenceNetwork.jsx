import React, { useEffect, useMemo, useRef, useState } from "react";
import "./intelligence-network.css";

const KINDS = {
  account: { name: "Threads 帳號", symbol: "@", color: "#65ffd0" },
  wallet: { name: "錢包地址", symbol: "₿", color: "#ff8fa0" },
  domain: { name: "網站網域", symbol: "◎", color: "#ffd083" },
  channel: { name: "特定頻道", symbol: "#", color: "#b8a5ff" },
  url: { name: "外聯網址", symbol: "↗", color: "#8bcfff" },
  post: { name: "來源貼文", symbol: "≡", color: "#c8d9d2" },
};
const kindOf = (kind) =>
  KINDS[kind] || { name: "其他線索", symbol: "◇", color: "#c8d9d2" };
const short = (value, length = 21) => {
  const text = String(value || "未命名線索");
  return text.length > length
    ? `${text.slice(0, length - 7)}…${text.slice(-6)}`
    : text;
};
const riskCode = (risk) =>
  typeof risk === "string"
    ? risk
    : risk?.level || risk?.status || (risk?.flagged ? "flagged" : "unknown");
const flagged = (risk) => ["flagged", "high"].includes(riskCode(risk));
const riskLabel = (risk) =>
  ({
    flagged: "命中風險標籤",
    high: "情報回傳高風險訊號",
    medium: "情報回傳待查訊號",
    observed: "僅記錄關聯",
    ok: "未命中既有標籤，仍需查證",
    unknown: "風險情報不足",
    not_listed: "未命中既有標籤，仍需查證",
    unavailable: "風險情報未取得",
  })[riskCode(risk)] || "尚待查證";
function safeLink(value) {
  try {
    const u = new URL(value);
    return u.protocol === "https:" && !u.username && !u.password
      ? u.href
      : null;
  } catch {
    return null;
  }
}
function timestamp(value) {
  if (value === undefined || value === null || value === "")
    return "未提供查核時間";
  const numeric =
    typeof value === "number" || /^\d+(\.\d+)?$/.test(String(value));
  const date = new Date(
    numeric ? Number(value) * (Number(value) < 1e12 ? 1000 : 1) : value,
  );
  return Number.isNaN(date.getTime())
    ? "未提供有效查核時間"
    : date.toLocaleString("zh-TW", { hour12: false });
}
function Evidence({ items }) {
  if (!items.length)
    return <p className="network-muted">這筆關聯尚未附上可回溯的貼文證據。</p>;
  return (
    <ol className="network-evidence">
      {items.map((item, index) => {
        const href = safeLink(item.permalink || item.source?.permalink);
        return (
          <li key={`${item.post_id || item.analysis_key || "e"}-${index}`}>
            <strong>
              {item.post_id ? `來源貼文 ${item.post_id}` : "來源查核紀錄"}
            </strong>
            <p>
              貼文紀錄時間：
              <time>{timestamp(item.checked_at ?? item.created_at)}</time>
            </p>
            <div className="network-provider-evidence">
              <p>
                實際查詢指標：
                <span className="network-evidence-indicator">
                  {item.indicator || "未提供原始查詢指標"}
                </span>
              </p>
              <p>
                <strong>情報供應商：</strong>
                {item.provider || "未提供供應商名稱"}
              </p>
              <p>查詢範圍：{item.provider_scope || "未提供查詢範圍"}</p>
              <p>
                供應商查詢時間：
                <time>{timestamp(item.provider_checked_at)}</time>
              </p>
              <p>
                供應商標籤：
                {Array.isArray(item.provider_flags) &&
                item.provider_flags.length
                  ? item.provider_flags.map(String).join("、")
                  : "未附標籤內容，仍需查證"}
              </p>
              {item.provider_scope === "url_domain" && (
                <p>
                  此結果適用於網域，不能據此認定特定頁面、帳號或群組涉及詐騙。
                </p>
              )}
            </div>
            {item.quote && <blockquote>{String(item.quote)}</blockquote>}
            {item.analysis_key && (
              <p className="network-key">
                查核識別：{String(item.analysis_key)}
              </p>
            )}
            {href ? (
              <a href={href} target="_blank" rel="noopener noreferrer">
                開啟原始貼文 ↗
              </a>
            ) : (
              <p className="network-muted">未提供可用的 HTTPS 原始貼文連結</p>
            )}
          </li>
        );
      })}
    </ol>
  );
}

export default function IntelligenceNetwork() {
  const [query, setQuery] = useState("");
  const [filters, setFilters] = useState({
    query: "",
    shared: false,
    risk: false,
  });
  const [data, setData] = useState(null);
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState("");
  const [selectedId, setSelectedId] = useState(null);
  const [listView, setListView] = useState(false);
  const [reload, setReload] = useState(0);
  const detailRef = useRef(null);
  useEffect(() => {
    const controller = new AbortController();
    let current = true;
    setStatus("loading");
    setError("");
    setSelectedId(null);
    const params = new URLSearchParams({
      query: filters.query,
      shared_only: String(filters.shared),
      risk_only: String(filters.risk),
      limit: "100",
    });
    const timeout = setTimeout(() => controller.abort(), 30000);
    (async () => {
      try {
        const response = await fetch(`/api/intelligence/graph?${params}`, {
          signal: controller.signal,
          credentials: "same-origin",
        });
        const result = await response.json();
        if (!response.ok)
          throw new Error(
            typeof result.detail === "string"
              ? result.detail
              : "關聯情報暫時無法讀取",
          );
        if (!Array.isArray(result.nodes) || !Array.isArray(result.edges))
          throw new Error("關聯資料格式不完整，請稍後重新載入");
        if (current) {
          setData(result);
          setStatus("ready");
        }
      } catch (e) {
        if (current) {
          setError(
            e.name === "AbortError"
              ? "讀取關聯逾時，請重新載入。"
              : e instanceof TypeError || e instanceof SyntaxError
                ? "關聯情報連線中斷，請稍後重新載入。"
                : e.message,
          );
          setStatus("error");
        }
      } finally {
        clearTimeout(timeout);
      }
    })();
    return () => {
      current = false;
      clearTimeout(timeout);
      controller.abort();
    };
  }, [filters, reload]);
  const nodes = data?.nodes || [];
  const layout = useMemo(() => {
    const groups = new Map();
    for (const node of [...nodes].sort((a, b) =>
      String(a.id).localeCompare(String(b.id)),
    )) {
      const kind = KINDS[node.kind] ? node.kind : "other";
      if (!groups.has(kind)) groups.set(kind, []);
      groups.get(kind).push(node);
    }
    const columns = [...Object.keys(KINDS), "other"].filter((kind) =>
      groups.has(kind),
    );
    const height = Math.max(
      440,
      ...[...groups.values()].map((group) => 120 + group.length * 112),
    );
    const width = Math.max(760, columns.length * 225 + 60);
    const positions = new Map();
    columns.forEach((kind, i) =>
      groups
        .get(kind)
        .forEach((node, j) =>
          positions.set(node.id, {
            x:
              columns.length === 1
                ? width / 2
                : 110 + (i * (width - 220)) / (columns.length - 1),
            y: 90 + j * 112,
            node,
          }),
        ),
    );
    return { width, height, positions, columns };
  }, [nodes]);
  const selected = nodes.find((node) => node.id === selectedId);
  const connections = selected
    ? (data?.edges || []).filter(
        (edge) => edge.source === selected.id || edge.target === selected.id,
      )
    : [];
  const selectedEvidence = selected
    ? [
        ...(selected.evidence || []),
        ...connections.flatMap((edge) => edge.evidence || []),
      ]
    : [];
  const evidence = selectedEvidence.filter(
    (item, index, all) =>
      item &&
      index ===
        all.findIndex(
          (other) => other && JSON.stringify(other) === JSON.stringify(item),
        ),
  );
  function select(id) {
    setSelectedId(id);
    // Keep keyboard users at the node; expose a separate direct jump to the evidence panel.
  }
  function reset() {
    setQuery("");
    setFilters({ query: "", shared: false, risk: false });
    setSelectedId(null);
  }
  const ready = status === "ready";
  return (
    <section className="intelligence-network" aria-labelledby="network-title">
      <header className="network-heading">
        <div>
          <p className="network-kicker">CHAINGUARD / INTELLIGENCE NETWORK</p>
          <h1 id="network-title">
            Level 4 <span>關聯調查</span>
          </h1>
          <p>從已記錄的帳號、指標與貼文，追溯可查證的連結。</p>
        </div>
        <span className="network-access">
          本機管理員檢視<span>依實際查核紀錄建立</span>
        </span>
      </header>
      <div className="network-stats" aria-label="本次查詢統計">
        {[
          ["accounts", "帳號"],
          ["shared_indicators", "共同指標"],
          ["links", "關聯連線"],
          ["posts", "來源貼文"],
        ].map(([key, label]) => (
          <div key={key}>
            <span>{label}</span>
            <strong>{ready ? (data.stats?.[key] ?? "—") : "—"}</strong>
          </div>
        ))}
      </div>
      <form
        className="network-filter"
        onSubmit={(e) => {
          e.preventDefault();
          setFilters((f) => ({ ...f, query: query.trim() }));
        }}
      >
        <label className="network-query">
          搜尋關聯線索
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="帳號、錢包、網域或網址"
          />
        </label>
        <button type="submit">查詢關聯</button>
        <label className="network-toggle">
          <input
            type="checkbox"
            checked={filters.shared}
            onChange={(e) =>
              setFilters((f) => ({ ...f, shared: e.target.checked }))
            }
          />
          只看共同指標
        </label>
        <label className="network-toggle">
          <input
            type="checkbox"
            checked={filters.risk}
            onChange={(e) =>
              setFilters((f) => ({ ...f, risk: e.target.checked }))
            }
          />
          只看情報風險標籤
        </label>
        <button type="button" className="network-secondary" onClick={reset}>
          重設篩選
        </button>
      </form>
      <p className="network-caution">
        共同指標僅代表關聯，不等於詐騙定論。紅色連線只表示情報來源回傳風險標籤；未命中標籤也不代表安全。一般平台網域（例如
        t.me）不等於同一個群組，需核對特定頻道與原文。
      </p>
      <div className="network-workspace" aria-busy={status === "loading"}>
        <section className="network-map-panel" aria-label="關聯網絡">
          <div className="network-panel-heading">
            <h2>01 / 關聯網絡</h2>
            <div
              className="network-view-switch"
              role="group"
              aria-label="顯示方式"
            >
              <button
                type="button"
                aria-pressed={!listView}
                onClick={() => setListView(false)}
              >
                圖譜檢視
              </button>
              <button
                type="button"
                aria-pressed={listView}
                onClick={() => setListView(true)}
              >
                清單檢視
              </button>
            </div>
          </div>
          {status === "loading" && (
            <div className="network-loading" role="status">
              <span className="network-loading-mark" aria-hidden="true">
                ◈
              </span>
              <h3>正在讀取關聯紀錄…</h3>
              <p>等候伺服器回傳實際資料。</p>
            </div>
          )}
          {status === "error" && (
            <div className="network-error" role="alert">
              <h3>暫時無法取得關聯</h3>
              <p>{error}</p>
              <button type="button" onClick={() => setReload((n) => n + 1)}>
                重新載入關聯
              </button>
            </div>
          )}
          {ready && !nodes.length && (
            <div className="network-empty" role="status">
              <span aria-hidden="true">◎</span>
              <h3>沒有符合條件的關聯紀錄</h3>
              <p>調整篩選，或等待帳號、指標與來源貼文累積查核紀錄。</p>
            </div>
          )}
          {ready &&
            !!nodes.length &&
            (listView ? (
              <ul className="network-node-list">
                {nodes.map((node) => (
                  <li key={node.id}>
                    <button
                      type="button"
                      aria-pressed={selectedId === node.id}
                      onClick={() => select(node.id)}
                    >
                      <span style={{ color: kindOf(node.kind).color }}>
                        {kindOf(node.kind).name}
                      </span>
                      <strong>{node.label || node.value}</strong>
                      <span>{riskLabel(node.risk)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <div
                className="network-canvas"
                tabIndex={0}
                role="region"
                aria-label="可水平捲動的關聯圖，亦可切換清單檢視"
              >
                <svg
                  viewBox={`0 0 ${layout.width} ${layout.height}`}
                  width={layout.width}
                  height={layout.height}
                  aria-label="帳號與指標關聯圖"
                >
                  {layout.columns.map((kind, i) => (
                    <text
                      className="network-column-label"
                      key={kind}
                      x={
                        layout.columns.length === 1
                          ? layout.width / 2
                          : 110 +
                            (i * (layout.width - 220)) /
                              (layout.columns.length - 1)
                      }
                      y="28"
                      textAnchor="middle"
                    >
                      {kindOf(kind).name}
                    </text>
                  ))}
                  <g aria-label="關聯連線">
                    {data.edges.map((edge) => {
                      const a = layout.positions.get(edge.source),
                        b = layout.positions.get(edge.target);
                      if (!a || !b) return null;
                      const highlighted =
                        selectedId &&
                        (edge.source === selectedId ||
                          edge.target === selectedId);
                      return (
                        <path
                          key={edge.id}
                          className={`network-edge ${flagged(edge.risk) ? "network-edge-risk" : ""} ${highlighted ? "network-edge-selected" : ""}`}
                          d={`M ${a.x} ${a.y} C ${(a.x + b.x) / 2} ${a.y}, ${(a.x + b.x) / 2} ${b.y}, ${b.x} ${b.y}`}
                        >
                          <title>
                            {edge.relation || "已記錄關聯"} ·{" "}
                            {riskLabel(edge.risk)}
                          </title>
                        </path>
                      );
                    })}
                  </g>
                  <g>
                    {nodes.map((node) => {
                      const pos = layout.positions.get(node.id),
                        kind = kindOf(node.kind);
                      return (
                        <g
                          key={node.id}
                          className={`network-node ${selectedId === node.id ? "network-node-selected" : ""}`}
                          data-node-id={node.id}
                          transform={`translate(${pos.x} ${pos.y})`}
                          tabIndex={0}
                          role="button"
                          aria-label={`${kind.name}：${node.label || node.value}，${riskLabel(node.risk)}`}
                          aria-pressed={selectedId === node.id}
                          onClick={() => select(node.id)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              select(node.id);
                            }
                          }}
                        >
                          <title>
                            {String(node.value || node.label || "")}
                          </title>
                          <circle
                            className="network-node-halo"
                            r="31"
                            fill="none"
                            stroke={kind.color}
                          />
                          <circle
                            r="25"
                            fill="#0b1c1b"
                            stroke={flagged(node.risk) ? "#ff8fa0" : kind.color}
                            strokeWidth="2"
                          />
                          <text
                            className="network-symbol"
                            textAnchor="middle"
                            y="7"
                            fill={kind.color}
                          >
                            {kind.symbol}
                          </text>
                          <text
                            className="network-node-label"
                            textAnchor="middle"
                            y="49"
                          >
                            {short(node.label || node.value)}
                          </text>
                          <text
                            className="network-node-caption"
                            textAnchor="middle"
                            y="68"
                          >
                            {node.kind === "account"
                              ? "已記錄帳號"
                              : `關聯帳號 ${Number.isFinite(node.account_count) ? node.account_count : "—"}`}
                          </text>
                        </g>
                      );
                    })}
                  </g>
                </svg>
              </div>
            ))}
          <div className="network-legend">
            <strong>
              {filters.shared ? "共同指標" : "全部關聯"} ·{" "}
              {filters.risk ? "僅情報風險標籤" : "全部情報狀態"}
            </strong>
            <div>
              {Object.entries(KINDS).map(([key, kind]) => (
                <span key={key}>
                  <i style={{ background: kind.color }} />
                  {kind.name}
                </span>
              ))}
            </div>
            <p>
              以滑鼠點擊或 Tab 選取節點，再按 Enter /
              空白鍵查看證據。圖譜可在框內水平捲動。
            </p>
          </div>
          {ready && data.truncated && (
            <p className="network-truncated">
              本次結果已達顯示上限（100 筆），請縮小搜尋範圍以查看其他關聯。
            </p>
          )}
        </section>
        <aside className="network-detail-panel">
          <div className="network-panel-heading">
            <h2>02 / 證據檢視</h2>
          </div>
          <div
            className="network-detail"
            ref={detailRef}
            tabIndex={-1}
            aria-live="polite"
          >
            {!selected ? (
              <div className="network-detail-empty">
                <span aria-hidden="true">⌕</span>
                <h3>選取一條線索，查看它的來源。</h3>
                <p>完整指標、關聯帳號與原始貼文會顯示在這裡；尚未選取節點。</p>
              </div>
            ) : (
              <>
                <p className="network-kicker">{kindOf(selected.kind).name}</p>
                <h3>{selected.label || "已選取線索"}</h3>
                <p className="network-full-value">
                  {String(selected.value || selected.label || "")}
                </p>
                {selected.kind === "domain" && (
                  <p className="network-domain-caution">
                    網域節點彙整其下已觀測網址，標籤不代表整個網站或所有帳號涉詐。請核對下方的實際查詢網址與路徑。
                  </p>
                )}
                <p
                  className={`network-risk-label ${flagged(selected.risk) ? "network-risk-flagged" : ""}`}
                >
                  {riskLabel(selected.risk)}
                </p>
                {selected.risk?.provider && (
                  <p>情報來源：{String(selected.risk.provider)}</p>
                )}
                {Array.isArray(selected.risk?.flags) &&
                  selected.risk.flags.length > 0 && (
                    <p>標籤：{selected.risk.flags.join("、")}</p>
                  )}
                <dl>
                  <div>
                    <dt>關聯帳號</dt>
                    <dd>
                      {Number.isFinite(selected.account_count)
                        ? selected.account_count
                        : "未提供"}
                    </dd>
                  </div>
                  <div>
                    <dt>關聯連線</dt>
                    <dd>{connections.length}</dd>
                  </div>
                </dl>
                {!!connections.length && (
                  <>
                    <h4>連到哪些線索</h4>
                    <ul className="network-connections">
                      {connections.map((edge) => {
                        const other = nodes.find(
                          (n) =>
                            n.id ===
                            (edge.source === selected.id
                              ? edge.target
                              : edge.source),
                        );
                        return (
                          <li key={edge.id}>
                            <button
                              type="button"
                              onClick={() => select(other?.id)}
                            >
                              {other?.label || other?.value || "來源未提供"}
                            </button>
                            <span>
                              {edge.relation || "已記錄關聯"} ·{" "}
                              {riskLabel(edge.risk)}
                            </span>
                          </li>
                        );
                      })}
                    </ul>
                  </>
                )}
                <h4>原始貼文與查核時間</h4>
                <Evidence items={evidence} />
              </>
            )}
          </div>
          {selected && (
            <button
              type="button"
              className="network-jump"
              onClick={() => detailRef.current?.focus()}
            >
              將焦點移到證據內容
            </button>
          )}
        </aside>
      </div>
      {ready && data.notice && (
        <p className="network-server-notice">{data.notice}</p>
      )}
      <footer className="network-footer">
        <span>紀錄可追溯 · 風險仍需人工查證</span>
        <span>查核時間請以各筆來源紀錄為準</span>
      </footer>
    </section>
  );
}
