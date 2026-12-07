import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ShieldCheck,
  Activity,
  ArrowUpRight,
  ArrowRight,
  Wallet,
  ScanLine,
  ChevronRight,
  Check,
  Clock,
  MessageSquare,
  FileCheck2,
  Download,
  FlaskConical,
  Plus,
  X,
  Send,
  CircleAlert,
  Link2,
  LockKeyhole,
  Fingerprint,
  RefreshCw,
} from "lucide-react";
import "./style.css";
import CommunityModeration from "./CommunityModeration.jsx";
import IntelligenceRegistry from "./IntelligenceRegistry.jsx";
import IntelligenceNetwork from "./IntelligenceNetwork.jsx";

const statusNames = {
  standard_review: "一般審核",
  care_required: "待完成關懷",
  manual_review: "待人工複核",
  released: "模擬放行",
  held: "已暫緩",
};
const levels = { low: "低風險", medium: "中風險", high: "高風險" };
const signalNames = {
  stranger: "陌生人引導",
  guaranteed_returns: "保證收益",
  advance_fee: "出金前繳費",
  secrecy: "要求保密",
  pressure: "施壓催促",
  proxy_transfer: "代他人轉帳",
};
const short = (s) => (s ? `${s.slice(0, 8)}…${s.slice(-6)}` : "—");
const money = (s) =>
  Number(s).toLocaleString("en-US", { maximumFractionDigits: 6 });
async function api(path, body) {
  const response = await fetch(
    `/api${path}`,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  const data = await response.json();
  if (!response.ok)
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : "欄位格式不正確，請檢查地址、金額與必填資料。",
    );
  return data;
}
function Badge({ level, children }) {
  return (
    <span className={`badge ${level || ""}`}>
      <i />
      {children}
    </span>
  );
}
function App() {
  const [screen, setScreen] = useState("withdrawals");
  const [health, setHealth] = useState(null),
    [cases, setCases] = useState([]),
    [active, setActive] = useState(null);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [tab, setTab] = useState("overview");
  const [text, setText] = useState(""),
    [reviewer, setReviewer] = useState("Demo Analyst"),
    [reason, setReason] = useState("");
  const [modal, setModal] = useState(false),
    [verification, setVerification] = useState(null),
    [events, setEvents] = useState(null);
  const chatEnd = useRef(null),
    file = useRef(null);
  const [form, setForm] = useState({
    amount: "5000",
    address: "",
    account_age_days: 365,
    historical_average: "5000",
    first_withdrawal: false,
    new_address: false,
    recent_deposit: false,
  });
  async function refresh() {
    const [h, c] = await Promise.all([api("/health"), api("/cases")]);
    setHealth(h);
    setCases(c);
    return c;
  }
  useEffect(() => {
    refresh()
      .then((c) => {
        if (c.length) setActive(c[0]);
      })
      .catch((e) => setError(e.message));
  }, []);
  useEffect(() => {
    chatEnd.current?.scrollIntoView({ block: "nearest" });
  }, [active?.messages]);
  async function task(fn) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  async function select(c) {
    await task(async () => {
      setActive(await api(`/cases/${c.id}`));
      setEvents(null);
      setVerification(null);
      setReason("");
      setTab("overview");
    });
  }
  async function demo(scenario) {
    await task(async () => {
      const c = await api("/cases/demo", { scenario });
      setActive(c);
      setTab("overview");
      setEvents(null);
      setVerification(null);
      setReason("");
      await refresh();
    });
  }
  async function care(e) {
    e.preventDefault();
    if (!text.trim()) return;
    await task(async () => {
      const c = await api(`/cases/${active.id}/care`, { message: text });
      setActive(c);
      setText("");
      setEvents(null);
      await refresh();
    });
  }
  async function review(action) {
    await task(async () => {
      const c = await api(`/cases/${active.id}/review`, {
        action,
        reviewer,
        reason,
      });
      setActive(c);
      setEvents(null);
      await refresh();
    });
  }
  async function loadReport() {
    const r = await api(`/cases/${active.id}/report`);
    setEvents(r);
    return r;
  }
  async function download() {
    await task(async () => {
      const r = await loadReport();
      const url = URL.createObjectURL(
        new Blob([JSON.stringify(r, null, 2)], { type: "application/json" }),
      );
      const a = document.createElement("a");
      a.href = url;
      a.download = `sentinel-${active.id}.json`;
      a.click();
      URL.revokeObjectURL(url);
    });
  }
  async function verifyUpload(e) {
    const selected = e.target.files[0];
    if (!selected) return;
    await task(async () => {
      if (selected.size > 512000) throw new Error("報告大小不可超過 512 KB");
      setVerification(
        await api("/audit/verify", JSON.parse(await selected.text())),
      );
    });
    e.target.value = "";
  }
  const closed = active && ["released", "held"].includes(active.status);
  const manualCount = cases.filter((c) => c.status === "manual_review").length;
  return (
    <div className="shell">
      <aside className="sidebar">
        <a href="/" className="brand">
          <span className="brand-icon">
            <ShieldCheck size={24} />
          </span>
          <span>
            ChainGuard<small>SENTINEL</small>
          </span>
        </a>
        <div className="workspace-label">
          WORKSPACE <span>01</span>
        </div>
        <div className="workspace">
          <span className="workspace-symbol">C</span>
          <div>
            風險營運中心<small>Hackathon Sandbox</small>
          </div>
          <ChevronRight size={15} />
        </div>
        <nav>
          <button
            className={screen === "withdrawals" ? "nav-active" : ""}
            onClick={() => setScreen("withdrawals")}
          >
            <Activity size={18} /> 出金風控 <span>{cases.length}</span>
          </button>
          <button
            onClick={() => {
              setScreen("withdrawals");
              if (active) setTab("audit");
            }}
          >
            <Fingerprint size={18} /> 證據與稽核
          </button>
          <button
            className={screen === "network" ? "nav-active" : ""}
            onClick={() => setScreen("network")}
          >
            <Link2 size={18} /> 關聯調查
          </button>
          <button
            className={screen === "intelligence" ? "nav-active" : ""}
            onClick={() => setScreen("intelligence")}
          >
            <ScanLine size={18} /> 查核紀錄
          </button>
          <button className={screen === "community" ? "nav-active" : ""} onClick={() => setScreen("community")}><MessageSquare size={18} /> 回報與申訴</button>
          <button onClick={() => setModal(true)}>
            <Wallet size={18} /> 地址風險查詢
          </button>
        </nav>
        <div className="sidebar-note">
          <FlaskConical size={19} />
          <h4>在風險發生前，多問一句。</h4>
          <p>理解交易背後的情境，讓每一次介入都有依據。</p>
          <span>SANDBOX · NO REAL FUNDS</span>
        </div>
        <div className="operator">
          <div className="avatar">DA</div>
          <div>
            Demo Analyst<small>風控審核人員</small>
          </div>
          <span className="online" />
        </div>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div>
            工作空間 <ChevronRight size={13} />{" "}
            <strong>
              {screen === "community"
                ? "回報與申訴"
                : screen === "network"
                ? "關聯調查"
                : screen === "intelligence"
                  ? "查核紀錄"
                  : "出金風控"}
            </strong>
          </div>
          <span className="environment">
            <i /> Sandbox 環境
          </span>
        </header>
        <nav className="mobile-workspace-nav" aria-label="管理功能">
          <button
            type="button"
            onClick={() => setScreen("withdrawals")}
            aria-current={screen === "withdrawals" ? "page" : undefined}
          >
            出金風控
          </button>
          <button
            type="button"
            onClick={() => setScreen("intelligence")}
            aria-current={screen === "intelligence" ? "page" : undefined}
          >
            查核紀錄
          </button>
          <button
            type="button"
            onClick={() => setScreen("network")}
            aria-current={screen === "network" ? "page" : undefined}
          >
            關聯調查
          </button>
          <button type="button" onClick={() => setScreen("community")} aria-current={screen === "community" ? "page" : undefined}>回報與申訴</button>
        </nav>
        <main>
          {screen === "community" ? (
            <CommunityModeration />
          ) : screen === "intelligence" ? (
            <IntelligenceRegistry />
          ) : screen === "network" ? (
            <IntelligenceNetwork />
          ) : (
            <>
              <div className="page-heading">
                <div className="eyebrow">WITHDRAWAL INTELLIGENCE</div>
                <div className="heading-row">
                  <div>
                    <h1>在出金之前，看見風險。</h1>
                    <p>
                      結合地址情報、交易情境與 AI 關懷，協助做出有依據的判斷。
                    </p>
                  </div>
                  <button
                    className="button primary"
                    onClick={() => setModal(true)}
                  >
                    <Plus size={16} />
                    新增模擬出金
                  </button>
                </div>
              </div>
              <div className="sandbox-banner">
                <FlaskConical size={17} />
                <span>
                  展示模式：所有帳戶、出金與人工處置均為模擬，不會轉移真實資產。
                </span>
                <span className="chain-label">BNB CHAIN · 56</span>
              </div>
              {error && (
                <div className="error" role="alert">
                  <CircleAlert size={17} />
                  {error}
                  <button aria-label="關閉錯誤" onClick={() => setError("")}>
                    <X size={15} />
                  </button>
                </div>
              )}
              <section className="metrics">
                <Metric
                  title="展示案件"
                  value={String(cases.length).padStart(2, "0")}
                  icon={<Wallet size={19} />}
                  note="本機 Sandbox 累積案件"
                />
                <Metric
                  title="待人工複核"
                  value={String(manualCount).padStart(2, "0")}
                  icon={<ScanLine size={19} />}
                  note="由授權人員決定後續處置"
                />
                <Metric
                  title="情報連線"
                  value={health?.goplus_configured ? "GoPlus" : "未設定"}
                  icon={<Link2 size={19} />}
                  note={
                    health?.goplus_configured
                      ? "憑證已設定 · 案件顯示實際查詢結果"
                      : "即時模式會標示資料缺口"
                  }
                />
                <Metric
                  title="關懷引擎"
                  value={health?.llm_configured ? "Agicto" : "規則備援"}
                  icon={<MessageSquare size={19} />}
                  note={health?.llm_model || "明確標示，避免冒稱模型生成"}
                />
              </section>
              <section className="demo-strip">
                <div>
                  <span className="mini-label">START HERE</span>
                  <h3>相同的 5,000 USDT，不同的交易情境。</h3>
                  <p>選擇情境，走一遍出金前的風險介入流程。</p>
                </div>
                <div className="scenario-buttons">
                  <button disabled={busy} onClick={() => demo("normal")}>
                    <span className="scenario-icon safe">
                      <Check size={18} />
                    </span>
                    <span>
                      情境 A：正常出金<small>熟悉地址 · 一般交易行為</small>
                    </span>
                    <ArrowUpRight size={17} />
                  </button>
                  <button disabled={busy} onClick={() => demo("suspicious")}>
                    <span className="scenario-icon warning">
                      <CircleAlert size={18} />
                    </span>
                    <span>
                      情境 B：可疑出金
                      <small>首次出金 · 陌生地址 · 短時入金</small>
                    </span>
                    <ArrowUpRight size={17} />
                  </button>
                </div>
              </section>
              <div className="section-title">
                <h2>
                  出金案件 <span>{cases.length}</span>
                </h2>
                <button
                  className="text-button"
                  disabled={busy}
                  onClick={() => task(refresh)}
                >
                  <RefreshCw size={13} /> 重新整理
                </button>
              </div>
              <div className="case-workspace">
                <section className="case-list panel">
                  <div className="list-heading">
                    審核佇列 <span>最新 100 筆</span>
                  </div>
                  {cases.length === 0 ? (
                    <div className="empty">
                      <Wallet size={27} />
                      <h3>從一筆出金開始</h3>
                      <p>點選上方情境，建立第一個展示案件。</p>
                    </div>
                  ) : (
                    cases.map((c) => (
                      <button
                        disabled={busy}
                        className={`case-row ${active?.id === c.id ? "selected" : ""}`}
                        key={c.id}
                        onClick={() => select(c)}
                      >
                        <div className="case-row-top">
                          <strong>
                            {money(c.withdrawal.amount)} <small>USDT</small>
                          </strong>
                          <Badge level={c.risk.level}>
                            {levels[c.risk.level]}
                          </Badge>
                        </div>
                        <div className="case-address">
                          {short(c.withdrawal.address)}{" "}
                          <ArrowUpRight size={12} />
                        </div>
                        <div className="case-row-bottom">
                          <span>{statusNames[c.status]}</span>
                          <span>
                            {c.mode === "demo" ? "模擬快照" : "即時查詢"}
                          </span>
                        </div>
                      </button>
                    ))
                  )}
                </section>
                <section className="case-detail panel">
                  {!active ? (
                    <div className="empty large">
                      <ShieldCheck size={38} />
                      <h3>每一次介入，都有跡可循。</h3>
                      <p>選擇左側案件，查看風險依據與關懷紀錄。</p>
                    </div>
                  ) : (
                    <>
                      <div className="detail-heading">
                        <div>
                          <span className="mini-label">
                            CASE · {active.id.slice(0, 8).toUpperCase()}
                          </span>
                          <h2>
                            {money(active.withdrawal.amount)} <span>USDT</span>
                          </h2>
                        </div>
                        <div>
                          <Badge level={active.risk.level}>
                            {statusNames[active.status]}
                          </Badge>
                          <small className="detail-mode">
                            {active.mode === "demo"
                              ? "展示資料／離線快照"
                              : "即時情報／模擬出金"}
                          </small>
                        </div>
                      </div>
                      <div className="tabs">
                        {[
                          ["overview", "風險總覽"],
                          ["care", "動態關懷"],
                          ["review", "人工複核"],
                          ["audit", "證據與驗證"],
                        ].map(([id, label]) => (
                          <button
                            key={id}
                            className={tab === id ? "active" : ""}
                            onClick={() => {
                              setTab(id);
                              if (id === "audit") task(loadReport);
                            }}
                          >
                            {label}
                          </button>
                        ))}
                      </div>
                      <div className="detail-content">
                        {tab === "overview" && (
                          <>
                            <div className={`risk-card ${active.risk.level}`}>
                              <div className="risk-score">
                                <span>{active.risk.score}</span>
                                <small>/ 100</small>
                                <Badge level={active.risk.level}>
                                  {levels[active.risk.level]}
                                </Badge>
                              </div>
                              <div className="score-track">
                                <span
                                  style={{ width: `${active.risk.score}%` }}
                                />
                              </div>
                              <p>
                                展示門檻尚未校準。風險標籤不等於犯罪，未命中不代表安全。
                              </p>
                            </div>
                            <h3 className="subheading">
                              判斷依據{" "}
                              <span>{active.risk.reasons.length} 項訊號</span>
                            </h3>
                            {active.risk.reasons.length ? (
                              active.risk.reasons.map((r, i) => (
                                <div className="reason-row" key={i}>
                                  <span className="reason-dot" />
                                  <div>
                                    {r.reason}
                                    <small>
                                      {
                                        {
                                          account_rule: "帳戶行為規則",
                                          address_intelligence: "地址情報",
                                          care: "關懷對話",
                                        }[r.source]
                                      }
                                    </small>
                                  </div>
                                  <span>+{r.points}</span>
                                </div>
                              ))
                            ) : (
                              <div className="quiet-note">
                                <Check size={16} />
                                目前展示規則未觸發異常；仍須一般審核。
                              </div>
                            )}
                            {active.risk.data_gaps.map((g) => (
                              <div key={g} className="gap">
                                <CircleAlert size={15} />
                                {g}
                              </div>
                            ))}
                            <div className="detail-grid">
                              <Info
                                title="收款地址"
                                value={active.withdrawal.address}
                              />
                              <Info title="公鏈" value="BNB Smart Chain · 56" />
                              <Info
                                title="地址情報"
                                value={
                                  active.intelligence.status === "ok"
                                    ? active.intelligence.flags.length
                                      ? "命中風險標籤"
                                      : "未命中已知標籤"
                                    : "資料不可用"
                                }
                                note={
                                  active.intelligence.mode === "demo"
                                    ? "模擬情報，非即時結果"
                                    : "GoPlus 即時回應"
                                }
                              />
                              <Info
                                title="鏈上資料"
                                value={
                                  active.blockchain.status === "ok"
                                    ? `${active.blockchain.outgoing_transaction_count} 次送出交易`
                                    : "查詢未完成"
                                }
                                note={
                                  active.blockchain.mode === "demo"
                                    ? "模擬快照"
                                    : `區塊 #${active.blockchain.block_number || "—"}`
                                }
                              />
                            </div>
                            <button
                              className="button primary full"
                              onClick={() => setTab("care")}
                            >
                              查看關懷與交易情境 <ArrowRight size={16} />
                            </button>
                          </>
                        )}
                        {tab === "care" && (
                          <>
                            <div className="care-notice">
                              <ShieldCheck size={18} />
                              <span>
                                多了解一步，再決定下一步。
                                <small>
                                  AI 只協助理解情境，不會決定真實資產出金。
                                </small>
                              </span>
                            </div>
                            <div className="chat">
                              {active.messages.map((m, i) => (
                                <div key={i} className={`message ${m.role}`}>
                                  <span className="message-label">
                                    {m.role === "user"
                                      ? "出金使用者"
                                      : m.mode === "llm"
                                        ? `AI 關懷 · ${m.model}`
                                        : m.mode === "scripted"
                                          ? "關懷流程 · 固定開場"
                                          : "規則式備援 · 非 AI"}
                                  </span>
                                  <p>{m.content}</p>
                                </div>
                              ))}
                              <div ref={chatEnd} />
                            </div>
                            <div className="signal-tags">
                              {active.risk.signals.map((s) => (
                                <span key={s}>{signalNames[s]}</span>
                              ))}
                            </div>
                            {!closed && (
                              <div className="quick-replies">
                                <button
                                  onClick={() =>
                                    setText(
                                      "這是我自己的錢包，沒有保證獲利，也沒有他人要求我轉帳。",
                                    )
                                  }
                                >
                                  自己的錢包
                                </button>
                                <button
                                  onClick={() =>
                                    setText(
                                      "網路投資老師提供的，說保證獲利，要先繳稅才能出金，不能告訴別人。",
                                    )
                                  }
                                >
                                  測試假投資情境
                                </button>
                              </div>
                            )}
                            <form className="chat-input" onSubmit={care}>
                              <label className="sr-only" htmlFor="care-message">
                                關懷回覆
                              </label>
                              <textarea
                                id="care-message"
                                rows="2"
                                maxLength="2000"
                                placeholder={
                                  closed
                                    ? "案件已完成處置"
                                    : "以出金使用者身分描述這次轉帳…"
                                }
                                value={text}
                                onChange={(e) => setText(e.target.value)}
                                disabled={closed || busy}
                              />
                              <button
                                aria-label="送出關懷回覆"
                                disabled={closed || busy || !text.trim()}
                              >
                                <Send size={18} />
                              </button>
                            </form>
                            <button
                              className="text-button"
                              onClick={() => setTab("review")}
                            >
                              交由人工複核 <ArrowRight size={14} />
                            </button>
                          </>
                        )}
                        {tab === "review" && (
                          <>
                            <div className="review-intro">
                              <FileCheck2 size={25} />
                              <h3>最後的決定，留給人。</h3>
                              <p>
                                檢視風險依據與對話，記錄處置原因。所有操作僅影響模擬案件。
                              </p>
                            </div>
                            <div className="policy-line">
                              <span>政策建議</span>
                              <strong>
                                {statusNames[active.risk.decision]}
                              </strong>
                              <small>{active.risk.policy_version}</small>
                            </div>
                            {active.reviews.map((r, i) => (
                              <div className="review-history" key={i}>
                                <strong>
                                  {
                                    {
                                      approve: "模擬放行",
                                      hold: "暫緩模擬出金",
                                      escalate: "轉交複核",
                                    }[r.action]
                                  }{" "}
                                  · {r.reviewer}
                                </strong>
                                <p>{r.reason}</p>
                                <small>
                                  {new Date(r.timestamp).toLocaleString(
                                    "zh-TW",
                                  )}
                                </small>
                              </div>
                            ))}
                            {!closed ? (
                              <>
                                <label className="field">
                                  審核人員
                                  <input
                                    value={reviewer}
                                    onChange={(e) =>
                                      setReviewer(e.target.value)
                                    }
                                    maxLength="80"
                                  />
                                </label>
                                <label className="field">
                                  處置原因
                                  <textarea
                                    rows="3"
                                    maxLength="1000"
                                    value={reason}
                                    onChange={(e) => setReason(e.target.value)}
                                    placeholder="請記錄已確認的資訊、處置依據與後續安排（至少 4 字）"
                                  />
                                </label>
                                <div className="review-actions">
                                  <button
                                    className="button"
                                    disabled={
                                      busy ||
                                      reason.trim().length < 4 ||
                                      reviewer.trim().length < 2
                                    }
                                    onClick={() => review("approve")}
                                  >
                                    模擬放行
                                  </button>
                                  <button
                                    className="button"
                                    disabled={
                                      busy ||
                                      reason.trim().length < 4 ||
                                      reviewer.trim().length < 2
                                    }
                                    onClick={() => review("escalate")}
                                  >
                                    轉交複核
                                  </button>
                                  <button
                                    className="button primary"
                                    disabled={
                                      busy ||
                                      reason.trim().length < 4 ||
                                      reviewer.trim().length < 2
                                    }
                                    onClick={() => review("hold")}
                                  >
                                    暫緩出金
                                  </button>
                                </div>
                              </>
                            ) : (
                              <div className="quiet-note">
                                <LockKeyhole size={16} />
                                已完成模擬處置，紀錄已加入簽署稽核鏈。
                              </div>
                            )}
                          </>
                        )}
                        {tab === "audit" && (
                          <>
                            <div className="audit-intro">
                              <Fingerprint size={27} />
                              <div>
                                <h3>決策可以解釋，紀錄可以驗證。</h3>
                                <p>SHA-256 事件鏈 + Ed25519 簽章</p>
                              </div>
                            </div>
                            <div className="audit-actions">
                              <button
                                disabled={busy}
                                className="button"
                                onClick={() =>
                                  task(async () => {
                                    const r = await loadReport();
                                    setVerification(
                                      await api("/audit/verify", r),
                                    );
                                  })
                                }
                              >
                                <ShieldCheck size={16} />
                                驗證報告
                              </button>
                              <button
                                disabled={busy}
                                className="button"
                                onClick={() =>
                                  task(async () => {
                                    const r = await api(
                                      `/cases/${active.id}/tamper-test`,
                                      {},
                                    );
                                    setVerification({
                                      valid:
                                        r.original_valid && !r.tampered_valid,
                                      message: `原始報告：${r.original_valid ? "通過" : "失敗"}；竄改副本：${r.tampered_valid ? "通過" : "驗證失敗（預期）"}。${r.notice}`,
                                    });
                                  })
                                }
                              >
                                <FlaskConical size={16} />
                                竄改測試
                              </button>
                              <button
                                disabled={busy}
                                className="button"
                                onClick={download}
                              >
                                <Download size={16} />
                                匯出 JSON
                              </button>
                              <button
                                disabled={busy}
                                className="button"
                                onClick={() => file.current.click()}
                              >
                                驗證匯入報告
                              </button>
                              <input
                                hidden
                                type="file"
                                accept=".json,application/json"
                                ref={file}
                                onChange={verifyUpload}
                              />
                            </div>
                            {verification && (
                              <div
                                className={
                                  verification.valid ? "verify-result" : "error"
                                }
                                role="status"
                              >
                                <ShieldCheck size={18} />
                                {verification.message}
                              </div>
                            )}
                            {events && (
                              <>
                                <div className="audit-summary">
                                  <Info
                                    title="已簽署事件"
                                    value={`${events.events.length} 筆`}
                                  />
                                  <Info
                                    title="事件鏈摘要"
                                    value={short(events.receipt.head)}
                                  />
                                  <Info
                                    title="信任公鑰"
                                    value={short(health?.public_key)}
                                  />
                                </div>
                                <div className="timeline">
                                  {events.events.map((e) => (
                                    <div className="timeline-row" key={e.seq}>
                                      <span className="timeline-number">
                                        {String(e.seq).padStart(2, "0")}
                                      </span>
                                      <div>
                                        <strong>
                                          {{
                                            withdrawal_requested:
                                              "收到模擬出金",
                                            tool_call: "Agent 工具呼叫",
                                            tool_result: "工具回傳證據",
                                            policy_evaluation: "政策風險評估",
                                            snapshot: "簽署案件快照",
                                            care_input: "使用者關懷回覆",
                                            human_review: "人工複核處置",
                                          }[e.kind] || e.kind}
                                        </strong>
                                        <small>
                                          {new Date(e.timestamp).toLocaleString(
                                            "zh-TW",
                                          )}{" "}
                                          · {short(e.hash)}
                                        </small>
                                        <details>
                                          <summary>查看證據內容</summary>
                                          <pre>
                                            {JSON.stringify(e.payload, null, 2)}
                                          </pre>
                                        </details>
                                      </div>
                                      <Check size={14} />
                                    </div>
                                  ))}
                                </div>
                              </>
                            )}
                            <p className="audit-limit">
                              驗證只能確認資料與簽章一致，不能證明情報真實、完整或已確認詐騙。時間由本機記錄；本版未使用可信時間服務或上鏈。匯出的報告包含模擬對話，請妥善保存。
                            </p>
                          </>
                        )}
                      </div>
                    </>
                  )}
                </section>
              </div>
            </>
          )}
          <footer>
            <span>
              <ShieldCheck size={14} /> ChainGuard Sentinel
            </span>
            <span>Understand the context. Protect the next step.</span>
            <span>MVP / 0.1</span>
          </footer>
        </main>
      </div>
      {busy && (
        <div className="busy" role="status">
          <span className="spinner" />
          處理中，正在取得或驗證資料…
        </div>
      )}
      {modal && (
        <div className="modal-backdrop">
          <section
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="new-title"
          >
            <button
              className="modal-close"
              aria-label="關閉新增出金"
              onClick={() => setModal(false)}
            >
              <X size={20} />
            </button>
            <span className="eyebrow">
              LIVE INTELLIGENCE · SIMULATED WITHDRAWAL
            </span>
            <h2 id="new-title">新增模擬出金</h2>
            <p>以 GoPlus 與 BNB Chain 即時查詢地址，不進行真實出金。</p>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                task(async () => {
                  const c = await api("/cases", {
                    ...form,
                    account_age_days: Number(form.account_age_days),
                  });
                  setActive(c);
                  setModal(false);
                  setTab("overview");
                  setEvents(null);
                  setVerification(null);
                  setReason("");
                  await refresh();
                });
              }}
            >
              <label className="field">
                BNB Chain 收款地址
                <input
                  required
                  pattern="0x[a-fA-F0-9]{40}"
                  placeholder="0x…（40 位十六進位）"
                  value={form.address}
                  onChange={(e) =>
                    setForm({ ...form, address: e.target.value })
                  }
                />
              </label>
              <div className="form-grid">
                {[
                  ["amount", "金額（USDT）"],
                  ["historical_average", "歷史平均金額"],
                  ["account_age_days", "帳戶建立天數"],
                ].map(([key, label]) => (
                  <label className="field" key={key}>
                    {label}
                    <input
                      type="number"
                      min={key === "account_age_days" ? "0" : "0.000001"}
                      max={key === "account_age_days" ? "36500" : "100000000"}
                      step={key === "account_age_days" ? "1" : "0.000001"}
                      required
                      value={form[key]}
                      onChange={(e) =>
                        setForm({ ...form, [key]: e.target.value })
                      }
                    />
                  </label>
                ))}
              </div>
              <div className="checkboxes">
                {[
                  ["first_withdrawal", "首次出金"],
                  ["new_address", "首次使用此地址"],
                  ["recent_deposit", "短時間入金後立即出金"],
                ].map(([key, label]) => (
                  <label key={key}>
                    <input
                      type="checkbox"
                      checked={form[key]}
                      onChange={(e) =>
                        setForm({ ...form, [key]: e.target.checked })
                      }
                    />
                    {label}
                  </label>
                ))}
              </div>
              <button disabled={busy} className="button primary full">
                建立案件並查詢地址 <ArrowRight size={16} />
              </button>
            </form>
          </section>
        </div>
      )}
    </div>
  );
}
function Metric({ title, value, icon, note }) {
  return (
    <div className="metric">
      <div className="metric-title">
        {title}
        <span>{icon}</span>
      </div>
      <strong>{value}</strong>
      <small>{note}</small>
    </div>
  );
}
function Info({ title, value, note }) {
  return (
    <div className="info">
      <small>{title}</small>
      <div>{value}</div>
      {note && <p>{note}</p>}
    </div>
  );
}
createRoot(document.getElementById("root")).render(<App />);
