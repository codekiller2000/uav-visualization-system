"use strict";

const $ = (sel) => document.querySelector(sel);

const state = {
  chat: null,            // {chat_id, chat, is_group}
  offset: 0,
  done: false,
  filter: { start: "", end: "", type: "" },
  pollTimer: null,
};

function escapeHtml(text) {
  return String(text ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));
}

async function api(path, options) {
  const resp = await fetch(path, options);
  let data = {};
  try { data = await resp.json(); } catch (_) { /* 空响应体 */ }
  if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
  return data;
}

/* ---------- 视图 ---------- */
function showView(name) {
  document.querySelectorAll(".view").forEach((el) => el.classList.add("hidden"));
  $("#view-" + name).classList.remove("hidden");
  document.querySelectorAll("nav button[data-view]").forEach((b) =>
    b.classList.toggle("active", b.dataset.view === name));
  if (name === "sessions") loadSessions();
  if (name === "home") refreshStatus();
}

/* ---------- 首页 ---------- */
async function refreshStatus() {
  const badge = $("#snapshot-badge");
  badge.textContent = "快照状态加载中…";
  try {
    const data = await api("/api/status");
    badge.textContent = data.available ? "快照就绪" : "无快照";
    badge.title = data.snapshot || "";
    $("#status-card").innerHTML = data.available
      ? `<p><strong>当前快照</strong></p><pre>${escapeHtml(data.snapshot)}</pre>` +
        (data.detail ? `<pre>${escapeHtml(JSON.stringify(data.detail, null, 2))}</pre>` : "")
      : "<p>尚无快照。点击「刷新快照」，从本机微信数据采集并解密（首次全量，之后增量）。</p>";
    if (data.running) pollJob(data.running.kind, data.running.id);
  } catch (err) {
    badge.textContent = "状态异常";
    $("#status-card").textContent = "加载失败：" + err.message;
  }
}

async function discoverAccounts() {
  const area = $("#capture-area");
  area.innerHTML = "<p>正在查找本机账号（不读取内存）…</p>";
  let data;
  try {
    data = await api("/api/capture/discover");
  } catch (err) {
    area.innerHTML = `<p class="error">${escapeHtml(err.message)}</p>`;
    return;
  }
  const accounts = data.accounts || [];
  if (!accounts.length) {
    area.innerHTML = '<p class="error">未找到本机微信数据目录：请确认已在此电脑登录微信。</p>';
    return;
  }
  const running = (data.weixin_processes || []).length > 0;
  const radios = accounts.map((a, i) => `
    <label><input type="radio" name="account" value="${escapeHtml(a.source_id)}" ${i === 0 ? "checked" : ""}>
    账号 ${i + 1}（聊天数据库 ${a.chat_databases} 个）</label>`).join("");
  area.innerHTML = `
    <p>${running ? "检测到微信进程在运行。" : '<span class="error">未检测到微信进程，请先打开并登录微信。</span>'}</p>
    ${radios}
    <button id="btn-capture" class="primary">开始采集</button>`;
  $("#btn-capture").addEventListener("click", startCapture);
}

async function startCapture() {
  const picked = document.querySelector("input[name=account]:checked");
  if (!picked) return;
  let payload;
  try {
    payload = await api("/api/capture/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source_id: picked.value }),
    });
  } catch (err) {
    $("#capture-area").insertAdjacentHTML("beforeend", `<p class="error">${escapeHtml(err.message)}</p>`);
    return;
  }
  $("#capture-area").innerHTML = `
    <p id="capture-progress-text">采集中（${payload.mode === "full" ? "全量" : "增量"}）… 已运行 0 秒</p>
    <p class="muted">采集期间无进度输出属正常；全量采集可能需要数分钟，请保持微信运行。</p>`;
  pollJob("capture", payload.job_id);
}

function pollJob(kind, jobId) {
  if (state.pollTimer) clearInterval(state.pollTimer);
  const line = $(kind === "capture" ? "#capture-progress-text" : "#export-progress-text");
  const tick = async () => {
    let job;
    try {
      job = await api(`/api/${kind}/status?job_id=${encodeURIComponent(jobId)}`);
    } catch (_) { return; }
    if (job.state === "running" && line) {
      line.textContent = `${kind === "capture" ? "采集" : "导出"}中… 已运行 ${job.elapsed_seconds} 秒`;
      return;
    }
    clearInterval(state.pollTimer);
    state.pollTimer = null;
    if (kind === "capture") {
      if (job.state === "done") {
        $("#capture-area").innerHTML =
          '<p class="ok">采集完成，快照已更新。可前往「会话」浏览。</p><pre>' +
          escapeHtml(JSON.stringify(job.result, null, 2)) + "</pre>";
        refreshStatus();
      } else {
        $("#capture-area").innerHTML =
          `<p class="error">采集失败：${escapeHtml(job.error || "")}</p>
           <p class="muted">旧快照不受影响。请确认：微信已登录且为受支持版本（4.1.15.56 / 4.2.0.11）、账号选择正确、数据目录未迁移。</p>`;
      }
    } else if (line) {
      line.innerHTML = job.state === "done"
        ? `导出完成：${job.result.count} 条消息（图片 ${job.result.images} 张，成功解码 ${job.result.decoded} 张）。
           <a href="/api/export/download">点击下载 Word 文档</a>`
        : `<span class="error">导出失败：${escapeHtml(job.error || "")}</span>`;
    }
  };
  state.pollTimer = setInterval(tick, 1500);
  tick();
}

/* ---------- 会话列表 ---------- */
async function loadSessions() {
  const list = $("#session-list");
  list.innerHTML = '<li class="muted">加载中…</li>';
  let data;
  try {
    data = await api("/api/sessions?limit=100");
  } catch (err) {
    list.innerHTML = `<li class="error">${escapeHtml(err.message)}</li>`;
    return;
  }
  const rows = data.sessions || [];
  list.innerHTML = rows.length ? rows.map((r) => `
    <li class="session" data-chat-id="${escapeHtml(r.chat_id)}" data-name="${escapeHtml(r.chat)}"
        data-group="${r.is_group ? 1 : 0}">
      <div class="session-main">
        <span class="name">${escapeHtml(r.chat || "未命名会话")}${r.is_group ? "（群）" : ""}</span>
        <span class="preview">${escapeHtml(r.last_message || "")}</span>
      </div>
      <div class="session-side">
        <span class="time">${escapeHtml(r.time || "")}</span>
        ${r.unread ? `<span class="unread">${r.unread}</span>` : ""}
      </div>
    </li>`).join("") : '<li class="muted">没有会话（先在首页刷新快照）</li>';
  list.querySelectorAll(".session").forEach((li) =>
    li.addEventListener("click", () => openChat({
      chat_id: li.dataset.chatId,
      chat: li.dataset.name,
      is_group: li.dataset.group === "1",
    })));
}

/* ---------- 聊天详情 ---------- */
function openChat(chat) {
  state.chat = chat;
  $("#chat-title").textContent = chat.chat + (chat.is_group ? "（群聊）" : "");
  showView("chat");
  resetHistory();
  loadHistory();
}

function resetHistory() {
  state.offset = 0;
  state.done = false;
  state.filter = {
    start: $("#filter-start").value,
    end: $("#filter-end").value,
    type: $("#filter-type").value,
  };
  $("#messages").innerHTML = "";
}

function imageTag(row) {
  const url = `/api/image?chat_id=${encodeURIComponent(state.chat.chat_id)}&message_id=${encodeURIComponent(row.message_id)}`;
  return `<img class="msg-img" loading="lazy" src="${url}" alt="[图片]"
    onclick="document.getElementById('lightbox-img').src=this.src;
             document.getElementById('lightbox').classList.remove('hidden')"
    onerror="this.replaceWith(document.createTextNode('[图片未解码]'))">`;
}

function messageRow(row) {
  const mine = row.direction === "outgoing";
  const side = mine ? "right" : (row.direction === "incoming" ? "left" : "center");
  const body = Number(row.type) === 3 ? imageTag(row)
    : `<span class="msg-text">${escapeHtml(row.content || "")}</span>`;
  const sender = mine ? "" : `<span class="sender">${escapeHtml(row.sender || "")}</span>`;
  return `<div class="msg ${side}">
    <div class="meta">${escapeHtml(row.time || "")} ${sender}</div>
    <div class="bubble">${body}</div>
  </div>`;
}

async function loadHistory() {
  if (!state.chat || state.done) return;
  const params = new URLSearchParams({
    chat_id: state.chat.chat_id,
    limit: "100",
    offset: String(state.offset),
  });
  if (state.filter.start) params.set("start", state.filter.start);
  if (state.filter.end) params.set("end", state.filter.end);
  if (state.filter.type) params.set("type", state.filter.type);
  let data;
  try {
    data = await api("/api/history?" + params.toString());
  } catch (err) {
    $("#messages").insertAdjacentHTML("beforeend", `<p class="error">${escapeHtml(err.message)}</p>`);
    state.done = true;
    return;
  }
  const rows = data.messages || [];
  if (!rows.length && state.offset === 0) {
    $("#messages").innerHTML = '<p class="muted">没有符合条件的消息</p>';
  }
  $("#messages").insertAdjacentHTML("beforeend", rows.map(messageRow).join(""));
  state.offset += rows.length;
  if (rows.length < 100) state.done = true;
}

/* ---------- 搜索 ---------- */
async function runSearch() {
  const keyword = $("#search-keyword").value.trim();
  if (!keyword) return;
  const params = new URLSearchParams({ keyword });
  if (!$("#search-global").checked && state.chat) params.set("chat_id", state.chat.chat_id);
  let data;
  try {
    data = await api("/api/search?" + params.toString());
  } catch (err) {
    $("#search-results").innerHTML = `<li class="error">${escapeHtml(err.message)}</li>`;
    return;
  }
  const rows = data.messages || [];
  $("#search-results").innerHTML = rows.length ? rows.map((r) => `
    <li class="session">
      <div class="session-main">
        <span class="name">${escapeHtml(r.chat || "")}</span>
        <span class="preview">${escapeHtml(r.content || "")}</span>
      </div>
      <div class="session-side"><span class="time">${escapeHtml(r.time || "")}</span></div>
    </li>`).join("") : '<li class="muted">没有匹配消息</li>';
}

/* ---------- 导出 ---------- */
function openExportDialog() {
  if (!state.chat) return;
  $("#export-chat-label").textContent = `将导出「${state.chat.chat}」的文字与图片`;
  $("#export-start").value = state.filter.start || "";
  $("#export-end").value = state.filter.end || "";
  $("#export-progress").classList.add("hidden");
  $("#export-progress-text").textContent = "";
  $("#export-dialog").classList.remove("hidden");
}

async function confirmExport() {
  let payload;
  try {
    payload = await api("/api/export/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        chat_id: state.chat.chat_id,
        chat_name: state.chat.chat,
        is_group: state.chat.is_group,
        start: $("#export-start").value || null,
        end: $("#export-end").value || null,
      }),
    });
  } catch (err) {
    $("#export-progress").classList.remove("hidden");
    $("#export-progress-text").innerHTML = `<span class="error">${escapeHtml(err.message)}</span>`;
    return;
  }
  $("#export-progress").classList.remove("hidden");
  $("#export-progress-text").textContent = "导出中… 已运行 0 秒";
  pollJob("export", payload.job_id);
}

/* ---------- 绑定与启动 ---------- */
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("nav button[data-view]").forEach((b) =>
    b.addEventListener("click", () => showView(b.dataset.view)));
  document.querySelectorAll("[data-back]").forEach((b) =>
    b.addEventListener("click", () => showView(b.dataset.back)));
  document.querySelectorAll("[data-close]").forEach((b) =>
    b.addEventListener("click", () => $("#" + b.dataset.close).classList.add("hidden")));
  $("#lightbox").addEventListener("click", () => $("#lightbox").classList.add("hidden"));
  $("#btn-discover").addEventListener("click", discoverAccounts);
  $("#btn-apply-filter").addEventListener("click", () => { resetHistory(); loadHistory(); });
  $("#btn-export").addEventListener("click", openExportDialog);
  $("#btn-export-confirm").addEventListener("click", confirmExport);
  $("#btn-search").addEventListener("click", runSearch);
  $("#messages").addEventListener("scroll", () => {
    const el = $("#messages");
    if (el.scrollTop + el.clientHeight >= el.scrollHeight - 80) loadHistory();
  });
  refreshStatus();
});
