"use strict";
// Shared private-session editor. Personal fields and image blobs never enter an API payload.
window.createReportEditor = function ({ api, getAnalysis, getRegion }) {
  const $ = id => document.getElementById(id), dialog = $("police-report");
  const mapping = { contact: "police-channel", occurred_at: "police-when", payment_status: "police-paid", payment: "police-payment", recipient: "police-recipient", reference: "police-reference", incident: "police-timeline", evidence: "police-evidence" };
  const labels = { contact: "接觸管道", occurred_at: "事件時間", payment_status: "是否付款", payment: "付款資訊", recipient: "收款資訊", reference: "憑證／交易編號", incident: "事件經過", evidence: "保留的證據" };
  const dirty = new Set(), provenance = {};
  let pending = null, revision = 0, generation = 0, opener = null, transaction = null;
  let images = [], imageWork = Promise.resolve(), downloading = false, request = null, original = "";
  dialog.querySelector(".report-tx-slot").append($("tx-lookup"));
  $("tx-title").textContent = "BNB Chain 交易查證（選填）";
  const example = document.createElement("button");
  example.type = "button"; example.id = "tx-example"; example.className = "text-button"; example.textContent = "使用範例 TxID（0.1 BNB）";
  $("tx-input").after(example);
  example.addEventListener("click", () => {
    $("tx-input").value = "0x0cdafbade31be8d0ad1532fed6cfcf72533f68d462969881f9788ef74c3ace35";
    $("tx-input").dispatchEvent(new Event("input", { bubbles: true })); $("tx-input").focus();
  });
  for (const [name, id] of Object.entries(mapping)) $(id).addEventListener("input", () => {
    dirty.add(name); provenance[name] = { label: "本人編輯，請核對" }; $("source-" + name).textContent = provenance[name].label;
  });
  function sourceLabel(field) {
    if (field.source === "chain") return "鏈上查證帶入，待本人核對";
    if (field.source === "original") return "依查核原文整理，未確認為本人經歷";
    if (field.source === "multiple") return "依原文與使用者補充整理，請分別核對來源";
    return "依使用者陳述整理的中性草稿，待核對";
  }
  function apply(draft) {
    if (!draft || typeof draft !== "object") return;
    for (const [name, id] of Object.entries(mapping)) {
      const field = draft.fields?.[name];
      if (!field || typeof field.value !== "string" || dirty.has(name) || provenance[name]?.source === "chain") continue;
      $(id).value = field.value;
      provenance[name] = { ...field, label: sourceLabel(field) };
      $("source-" + name).textContent = provenance[name].label + (field.conflict ? `；與先前「${field.previous}」不同，請手動核對` : "");
      const excerpts = field.excerpts || (field.quote ? [{ source: field.source, quote: field.quote }] : []);
      if (excerpts.length) {
        const button = document.createElement("button"), evidence = document.createElement("span");
        button.type = "button"; button.className = "text-button report-source-toggle"; button.textContent = "查看來源原話";
        evidence.hidden = true; evidence.className = "report-source-quote";
        evidence.textContent = excerpts.map(item => `${item.source === "original" ? "查核原文（不一定為本人經歷）" : "使用者陳述"}：${item.quote}`).join("\n");
        button.addEventListener("click", event => { event.preventDefault(); evidence.hidden = !evidence.hidden; button.setAttribute("aria-expanded", String(!evidence.hidden)); });
        button.setAttribute("aria-expanded", "false"); $("source-" + name).append(button, evidence);
      }
    }
    revision = draft.revision || revision;
    const missing = (draft.missing_fields || []).map(name => labels[name]).filter(Boolean);
    $("report-missing").textContent = missing.length ? `仍可補充：${missing.join("、")}。可先留白，隨時手動編輯與下載。` : "事件資料已可整理成草稿，請逐欄核對。";
    $("report-status").textContent = "已帶入可取得的案件資訊；AI 草稿不是事實認定。";
    pending = null; $("report-update").hidden = true;
  }
  function offer(draft) {
    if (!draft?.fields) return;
    if (!revision && !dirty.size) apply(draft);
    else if (draft.revision !== revision) { pending = draft; $("report-update").hidden = false; }
  }
  $("report-apply").addEventListener("click", () => { if (pending) apply(pending); });
  function localPrefill() {
    const analysis = getAnalysis();
    original = analysis?.analyzed_text || analysis?.input_evidence?.analyzed_text || "";
    $("report-original").textContent = original || "本次尚未查核原文；仍可直接填寫報案資料。";
    if (!$("police-evidence").value) {
      const quoted = [...(analysis?.links || []).map(item => item.url), ...(analysis?.addresses || []).map(item => item.address), ...(analysis?.repost_check?.evidence || []).map(item => item.url), ...(analysis?.search_check?.sources || []).map(item => item.url), ...(analysis?.account_check?.sources || []).map(item => item.url)].filter(Boolean);
      if (quoted.length) {
        $("police-evidence").value = "原文涉及的網址／地址及查詢來源（尚待本人確認與事件關聯，不代表身分或犯罪認定）：\n" + [...new Set(quoted)].join("\n");
        provenance.evidence = { source: "original", label: "查核原文的網址／地址，待確認關聯" }; $("source-evidence").textContent = provenance.evidence.label;
      }
    }
  }
  function refresh() {
    if (request) return request;
    const version = generation;
    $("report-status").textContent = "正在整理已有的事件資訊…你可以先手動填寫，不必等待。";
    request = api("report/draft", {}).then(draft => { if (generation === version) offer(draft); }).catch(() => {
      if (generation === version) $("report-status").textContent = "自動整理暫時無法完成；已保留現有內容，你仍可手動填寫與下載。";
    }).finally(() => { if (generation === version) request = null; });
    return request;
  }
  function open(event) {
    opener = event?.currentTarget || document.activeElement;
    localPrefill(); if (!dialog.open) dialog.showModal(); $("report-close").focus(); refresh();
  }
  for (const button of document.querySelectorAll("[data-download]")) button.addEventListener("click", open);
  $("report-close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => opener?.focus({ preventScroll: true }));
  function clearTransaction() {
    transaction = null;
    for (const [name, id] of Object.entries(mapping)) if (provenance[name]?.source === "chain" && !dirty.has(name)) {
      $(id).value = ""; $("source-" + name).textContent = ""; delete provenance[name];
    }
  }
  $("tx-input").addEventListener("input", () => {
    if (transaction && $("tx-input").value.trim().toLowerCase() !== transaction.txid.toLowerCase()) {
      clearTransaction(); $("tx-result").hidden = true; $("tx-result").replaceChildren();
    }
  });
  function setTransaction(tx) {
    clearTransaction(); transaction = tx;
    const values = { payment: `原生 BNB ${tx.native_value_bnb} BNB（未解析代幣）`, recipient: tx.to_address || "", reference: tx.txid, occurred_at: tx.block_time ? `鏈上確認時間：${new Date(tx.block_time).toLocaleString("zh-TW", { hour12: false })}` : "" };
    for (const [name, value] of Object.entries(values)) if (!dirty.has(name) && value) {
      $(mapping[name]).value = value; provenance[name] = { source: "chain", label: sourceLabel({ source: "chain" }) }; $("source-" + name).textContent = provenance[name].label;
    }
  }
  function renderImages() {
    $("evidence-list").replaceChildren();
    for (const [index, item] of images.entries()) {
      const li = document.createElement("li"), img = document.createElement("img"), label = document.createElement("span"), remove = document.createElement("button");
      img.src = item.url; img.alt = "附件預覽"; label.textContent = item.file.name;
      remove.type = "button"; remove.className = "text-button"; remove.textContent = "移除"; remove.setAttribute("aria-label", `移除附件 ${item.file.name}`); remove.disabled = downloading;
      remove.addEventListener("click", () => { URL.revokeObjectURL(images[index].url); images.splice(index, 1); renderImages(); });
      li.append(img, label, remove); $("evidence-list").append(li);
    }
  }
  $("evidence-files").addEventListener("change", event => {
    const files = [...event.target.files], version = generation; event.target.value = "";
    imageWork = imageWork.then(async () => {
      const errors = [];
      for (const file of files) {
        if (version !== generation) return;
        let bitmap;
        try {
          if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) throw new Error(`${file.name} 不是支援的圖片`);
          if (!file.size || file.size > 4 * 1024 * 1024) throw new Error(`${file.name} 超過 4 MiB 或檔案空白`);
          if (images.length >= 6) throw new Error("最多只能附上 6 張圖片");
          bitmap = await createImageBitmap(file);
          const pixels = bitmap.width * bitmap.height;
          if (!pixels || pixels > 12_000_000) throw new Error(`${file.name} 超過 1,200 萬像素`);
          if (images.reduce((sum, item) => sum + item.pixels, 0) + pixels > 36_000_000) throw new Error("附件合計超過 3,600 萬像素");
          if (version === generation) images.push({ file, pixels, url: URL.createObjectURL(file) });
        } catch (error) { errors.push(error.message?.includes(file.name) || /最多|合計/.test(error.message) ? error.message : `${file.name} 無法讀取，請換一張圖片`); }
        finally { bitmap?.close(); }
      }
      if (version !== generation) return;
      $("evidence-error").textContent = errors.join("；"); $("evidence-error").hidden = !errors.length; renderImages();
    });
  });
  function buildText() {
    const output = ["幣雷偵 CoinRadar | 報案資料與證據整理", `檔案產生時間：${new Date().toLocaleString("zh-TW", { hour12: false })}`, `使用者選擇的地區：${getRegion() === "TW" ? "台灣" : "其他地區／不確定"}`, "使用者自行整理，非官方報案紀錄；請核對並另行完成報案。", "", "【本人填寫及來源摘錄（請核對）】", `報案人姓名：${$("police-name").value.trim() || "未填寫，請本人補充"}`, `聯絡方式：${$("police-contact").value.trim() || "未填寫，請本人補充"}`];
    for (const [name, id] of Object.entries(mapping)) {
      const value = $(id).value.trim();
      output.push(`${labels[name]}：${value || "未填寫，請本人補充"}${value && provenance[name] ? `〔${provenance[name].label}〕` : ""}`);
      if (provenance[name]?.conflict) output.push(`待確認：與先前記載「${provenance[name].previous}」不同，請本人核對。`);
    }
    if ($("report-include-original").checked && original) output.push("", "【查核原文引用（不是本人陳述）】", original);
    output.push("", "【BNB Chain 鏈上查證（外部資料，非收款安全證明）】");
    if (transaction && transaction.txid.toLowerCase() === $("tx-input").value.trim().toLowerCase()) {
      const tx = transaction;
      output.push(`TxID：${tx.txid}`, `轉出地址：${tx.from_address || "未取得"}`, `接收地址：${tx.to_address || "未取得"}`, `原生 value：${tx.native_value_bnb} BNB（不含未解析的代幣）`, `執行狀態：${({ success: "鏈上執行成功", failed: "鏈上執行失敗", unavailable: "收據未取得，無法判定" })[tx.execution_status] || "未取得"}`, `鏈上確認時間：${tx.block_time || "未取得"}`, `查詢時間：${tx.checked_at || "未取得"}`, `核對網址：https://bscscan.com/tx/${tx.txid}`);
    } else output.push("本次未完成 BNB Chain 交易查證；手動填寫內容不是鏈上查證結果。");
    output.push("", "【報案時請準備】", "☐ 本人身分證明與這份資料整理檔", "☐ 原始對話、貼文網址及對方帳號頁面", "☐ 付款憑證、交易紀錄與實際轉帳網路", "☐ 核對時間、金額、帳號與事件經過", "附圖由本人選取，請另行保留未修改的原始檔，依承辦人員指示提供。", "查核或 AI 整理不構成犯罪認定，也不保證追回款項。");
    return output.join("\n");
  }
  $("report-download").addEventListener("click", async () => {
    if (downloading) return;
    const version = generation;
    downloading = true; $("report-download").disabled = true; $("evidence-files").disabled = true; renderImages(); $("report-error").hidden = true;
    try {
      await imageWork; if (version !== generation) return;
      const blob = await window.createReportPdf(buildText(), images.map(item => item.file));
      if (version !== generation) return;
      const url = URL.createObjectURL(blob), link = document.createElement("a");
      link.href = url; link.download = `幣雷偵報案資料-${new Date().toISOString().replace(/[:.]/g, "-")}.pdf`;
      document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 15000); $("report-status").textContent = "PDF 已生成；請妥善保存並保留原始證據。";
    } catch (_) { if (version === generation) { $("report-error").textContent = "PDF 暫時無法產生，已保留表單；請減少附件後重試。"; $("report-error").hidden = false; } }
    finally { downloading = false; $("report-download").disabled = false; $("evidence-files").disabled = false; renderImages(); }
  });
  function reset() {
    generation++; request = null; pending = null; revision = 0; dirty.clear();
    for (const key of Object.keys(provenance)) delete provenance[key];
    for (const id of [...Object.values(mapping), "police-name", "police-contact"]) $(id).value = "";
    for (const name of Object.keys(mapping)) $("source-" + name).textContent = "";
    images.forEach(item => URL.revokeObjectURL(item.url)); images = []; renderImages();
    clearTransaction(); $("tx-input").value = ""; $("tx-result").replaceChildren(); $("tx-result").hidden = true;
    $("report-update").hidden = true; $("report-include-original").checked = false; $("report-missing").textContent = ""; $("report-status").textContent = ""; $("evidence-error").hidden = true; $("report-error").hidden = true; original = "";
    if (dialog.open) dialog.close();
  }
  return { open, offer, reset, transaction: setTransaction, clearTransaction };
};
