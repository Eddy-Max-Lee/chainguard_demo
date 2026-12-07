import React, { useEffect, useState } from "react";

const statuses = {pending: "待審核", upheld: "保留回報", dismissed: "撤除回報", accepted: "申訴成立", rejected: "申訴不成立"};
export default function CommunityModeration() {
  const [data, setData] = useState({reports: [], appeals: []});
  const [kind, setKind] = useState("appeal");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notes, setNotes] = useState({});
  async function load() {
    const response = await fetch("/api/community/items");
    const result = await response.json();
    if (!response.ok) throw Error(result.detail || "無法載入待審資料");
    setData(result);
  }
  useEffect(() => { load().catch(e => setError(e.message)); }, []);
  async function review(item, decision) {
    const note = (notes[item.id] || "").trim();
    if (note.length < 4) return setError("請填寫至少四字的審核依據。");
    setBusy(true); setError("");
    try {
      const response = await fetch("/api/community/review", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({kind, id: item.id, decision, note})});
      const result = await response.json();
      if (!response.ok) throw Error(result.detail || "無法完成審核");
      await load();
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  const items = data[kind === "appeal" ? "appeals" : "reports"];
  return <section className="registry-page moderation-page">
    <div className="page-heading"><div className="eyebrow">COMMUNITY REVIEW</div><h1>回報與申訴，保留人工判斷。</h1><p>本機後台限定。資料加密保存三十天；未查證回報不等於官方公告。申訴成立會暫停公開該帳號的回報次數；可復核恢復。</p></div>
    <div className="moderation-tabs" role="group" aria-label="待審資料類型">
      <button type="button" aria-pressed={kind === "appeal"} onClick={() => setKind("appeal")}>申訴（{data.appeals.length}）</button>
      <button type="button" aria-pressed={kind === "report"} onClick={() => setKind("report")}>回報（{data.reports.length}）</button>
      <button type="button" disabled={busy} onClick={() => load().catch(e => setError(e.message))}>重新整理</button>
    </div>
    {error && <p className="error-banner" role="alert">{error}</p>}
    {!items.length && <div className="panel" style={{padding: "24px"}}>目前沒有{kind === "appeal" ? "申訴" : "回報"}。不會產生示範檢舉資料。</div>}
    <div className="moderation-list">{items.map(item => <article className="panel moderation-item" key={item.id}>
      <div className="moderation-heading"><strong>{item.entity.type} · {item.entity.value}</strong><span>{statuses[item.status] || item.status}</span></div>
      <p>提交：{new Date(item.created_at).toLocaleString("zh-TW")}{item.reviewed_at ? `；審核：${new Date(item.reviewed_at).toLocaleString("zh-TW")}` : ""}</p>
      {kind === "appeal" && <><p>申訴說明：{item.text}</p><p>聯絡資料：{item.contact}（僅供復核，不自動寄信）</p></>}
      {item.note && <p>上次依據：{item.note}</p>}
      <label>審核依據<textarea aria-label={`審核依據 ${item.id}`} rows="2" maxLength="2000" value={notes[item.id] || ""} onChange={e => setNotes({...notes, [item.id]: e.target.value})} /></label>
      <div className="moderation-tabs">
        <button disabled={busy} onClick={() => review(item, kind === "appeal" ? "accepted" : "upheld")}>{kind === "appeal" ? "申訴成立／暫停公開" : "保留回報"}</button>
        <button disabled={busy} onClick={() => review(item, kind === "appeal" ? "rejected" : "dismissed")}>{kind === "appeal" ? "申訴不成立／恢復公開" : "撤除回報"}</button>
      </div>
    </article>)}</div>
  </section>;
}
