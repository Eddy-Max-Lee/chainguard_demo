import React, { useEffect, useState } from "react";

const kinds = {
  post: "貼文",
  account: "帳號",
  wallet: "錢包",
  url: "外聯網址",
};
const statusName = {
  observed: "已記錄關聯",
  ok: "已完成情報查詢",
  high: "有風險訊號",
  medium: "需查證",
  unknown: "資訊不足",
  flagged: "命中風險標籤",
  not_listed: "未命中既有標籤",
  unavailable: "查詢未完成",
  invalid: "格式／校驗不符",
  unsupported: "此鏈尚未支援",
};
const date = (value) => {
  if (!value) return "—";
  const d = new Date(typeof value === "number" ? value * 1000 : value);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString("zh-TW");
};
export default function IntelligenceRegistry() {
  const [kind, setKind] = useState(""),
    [query, setQuery] = useState(""),
    [data, setData] = useState(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  async function load(event) {
    event?.preventDefault();
    setBusy(true);
    setError("");
    try {
      const params = new URLSearchParams({ query, limit: "50" });
      if (kind) params.set("kind", kind);
      const r = await fetch("/api/intelligence/records?" + params);
      const result = await r.json();
      if (!r.ok) throw Error(result.detail || "無法讀取查核紀錄");
      setData(result);
    } catch (e) {
      setError(e.message || "查核紀錄暫時無法讀取");
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    load();
  }, []);
  return (
    <section className="registry-page">
      <div className="page-heading">
        <div className="eyebrow">INTELLIGENCE REGISTRY</div>
        <h1>查過的線索，留下可追溯紀錄。</h1>
        <p>
          貼文、帳號、錢包與外聯網址分開比對；顯示原始查核時間，避免把過期或未完成的情報當成安全。
        </p>
      </div>
      <div className="registry-metrics">
        {Object.entries(kinds).map(([key, label]) => (
          <div key={key}>
            <span>{label}</span>
            <strong>{data?.stats?.counts?.[key] ?? "—"}</strong>
          </div>
        ))}
        <div>
          <span>快取命中</span>
          <strong>{data?.stats?.cache_hits ?? "—"}</strong>
        </div>
      </div>
      <form className="registry-filter" onSubmit={load}>
        <label>
          類型
          <select
            aria-label="類型"
            value={kind}
            onChange={(e) => setKind(e.target.value)}
          >
            <option value="">全部類型</option>
            {Object.entries(kinds).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="registry-search">
          搜尋線索
          <input
            value={query}
            maxLength={200}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="原文、帳號、地址或網址"
          />
        </label>
        <button className="button primary" disabled={busy}>
          {busy ? "讀取中…" : "查詢紀錄"}
        </button>
      </form>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <p className="registry-note">
        查核原文與結果保留七天；情報有效期限另依類型判定。帳號紀錄只表示曾出現在查核中，不代表帳號身分已確認或涉及犯罪。私人聊天不入庫。
      </p>
      <div className="registry-table-wrap">
        <table className="registry-table">
          <thead>
            <tr>
              <th>類型</th>
              <th>線索與來源</th>
              <th>查核狀態</th>
              <th>最近查核</th>
              <th>命中次數</th>
            </tr>
          </thead>
          <tbody>
            {(data?.records || []).map((record, index) => (
              <tr key={record.kind + record.value + index}>
                <td>{kinds[record.kind] || record.kind}</td>
                <td>
                  <code>{record.content || record.value}</code>
                  {record.content && <small>識別碼：{record.value}</small>}
                  {record.summary && <p>{record.summary}</p>}
                  <details>
                    <summary>
                      關聯紀錄（
                      {record.source_count ?? record.sources?.length ?? 0}）
                    </summary>
                    {(record.sources || []).slice(0, 10).map((source, i) => (
                      <p key={i}>
                        {date(source.checked_at)}
                        <br />
                        {source.source?.permalink ||
                          source.source?.username ||
                          source.analysis_key ||
                          "文字查核"}
                      </p>
                    ))}
                  </details>
                </td>
                <td>
                  {statusName[record.status] || record.status || "資訊不足"}
                </td>
                <td>{date(record.last_checked)}</td>
                <td>{record.hit_count || 0}</td>
              </tr>
            ))}
            {data && !data.records?.length && (
              <tr>
                <td colSpan="5">
                  尚無符合的紀錄。公開網站或 Threads
                  完成查核後，紀錄會出現在這裡。
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
