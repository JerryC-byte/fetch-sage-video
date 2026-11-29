/* 万能取件 — frontend logic: parse → create task → poll → receive file. */
(function () {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const urlInput = $("#url");
  const parseError = $("#parseError");
  const preview = $("#preview");
  const taskList = $("#taskList");
  const taskCount = $("#taskCount");
  const emptyBox = $("#empty");
  const toast = $("#toast");

  let tasks = [];
  let prevStatus = new Map(); // task id -> last seen status (for stamp animation)
  let pollTimer = null;

  // ------------------------------------------------------------ helpers
  function esc(s) {
    return String(s ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function fmtBytes(n) {
    if (!n && n !== 0) return "";
    const units = ["B", "KB", "MB", "GB"];
    let v = n, i = 0;
    while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
    return `${v >= 100 ? Math.round(v) : v.toFixed(1)} ${units[i]}`;
  }

  function fmtSpeed(n) {
    return n ? `${fmtBytes(n)}/s` : "";
  }

  function fmtEta(s) {
    if (!s || s < 0 || !isFinite(s)) return "";
    const m = Math.floor(s / 60), sec = Math.round(s % 60);
    return m > 0 ? `剩余 ${m}:${String(sec).padStart(2, "0")}` : `剩余 ${sec}s`;
  }

  function fmtDuration(sec) {
    if (!sec && sec !== 0) return "";
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = Math.round(sec % 60);
    return h > 0
      ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`
      : `${m}:${String(s).padStart(2, "0")}`;
  }

  const PRESET_LABEL = { best: "最佳画质", "1080p": "≤1080p", "720p": "≤720p", audio: "仅音频 MP3" };
  const STATUS_LABEL = {
    queued: "排队中", parsing: "解析中", downloading: "下载中",
    merging: "合并音视频", done: "已备好", error: "失败", cancelled: "已取消",
  };
  const ACTIVE = new Set(["queued", "parsing", "downloading", "merging"]);

  let toastTimer = null;
  function showToast(msg) {
    toast.textContent = msg;
    toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toast.hidden = true; }, 2600);
  }

  async function api(path, opts) {
    const res = await fetch(path, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const detail = data.detail || data.error || `请求失败（${res.status}）`;
      throw new Error(typeof detail === "string" ? detail : "请求失败");
    }
    return data;
  }

  // ------------------------------------------------------------ parse flow
  function currentPreset() {
    return document.querySelector('input[name="preset"]:checked').value;
  }

  $("#parseForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const url = urlInput.value.trim();
    parseError.hidden = true;
    preview.hidden = true;
    if (!url) {
      parseError.textContent = "先粘贴一个视频链接";
      parseError.hidden = false;
      urlInput.focus();
      return;
    }
    const btn = $("#parseBtn");
    btn.disabled = true;
    btn.textContent = "识别中…";
    try {
      const info = await api("/api/parse", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
      });
      renderPreview(info);
    } catch (err) {
      parseError.textContent = err.message;
      parseError.hidden = false;
    } finally {
      btn.disabled = false;
      btn.textContent = "识别链接";
    }
  });

  function renderPreview(info) {
    const thumb = info.thumbnail
      ? `<img class="preview-thumb" src="${esc(info.thumbnail)}" alt="" referrerpolicy="no-referrer">`
      : `<div class="preview-thumb placeholder">无封面</div>`;
    const meta = [];
    if (info.platform) meta.push(`<span class="platform-tag">${esc(info.platform)}</span>`);
    if (info.uploader) meta.push(esc(info.uploader));
    if (info.duration) meta.push(`<span class="mono">${fmtDuration(info.duration)}</span>`);
    preview.innerHTML = `
      <div class="preview-inner">
        ${thumb}
        <div class="preview-info">
          <div class="preview-title">${esc(info.title)}</div>
          <div class="preview-meta">${meta.join(" ")}</div>
        </div>
      </div>
      <div class="preview-actions">
        <button class="btn primary" id="takeBtn">开始取件</button>
        <button class="btn ghost" id="resetBtn">换一个</button>
      </div>`;
    preview.hidden = false;
    $("#takeBtn").addEventListener("click", () => createTask(info.webpage_url || urlInput.value.trim()));
    $("#resetBtn").addEventListener("click", () => {
      preview.hidden = true;
      preview.innerHTML = "";
      urlInput.focus();
    });
  }

  // ------------------------------------------------------------ task actions
  async function createTask(url) {
    try {
      await api("/api/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, preset: currentPreset() }),
      });
      preview.hidden = true;
      preview.innerHTML = "";
      urlInput.value = "";
      await refresh();
    } catch (err) {
      showToast(err.message);
    }
  }

  taskList.addEventListener("click", async (e) => {
    const el = e.target.closest("[data-action]");
    if (!el) return;
    const card = el.closest(".task");
    const id = card.dataset.id;
    const action = el.dataset.action;
    if (action === "remove") {
      try {
        await api(`/api/tasks/${encodeURIComponent(id)}`, { method: "DELETE" });
        prevStatus.delete(id);
        await refresh();
      } catch (err) {
        showToast(err.message);
      }
    } else if (action === "retry") {
      await createTask(card.dataset.url);
    }
  });

  // clear the stale error as soon as the user edits the link
  urlInput.addEventListener("input", () => {
    if (!parseError.hidden) parseError.hidden = true;
  });

  $("#pasteBtn").addEventListener("click", async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        urlInput.value = text.trim();
        urlInput.focus();
      } else {
        showToast("剪贴板是空的");
      }
    } catch {
      showToast("读取剪贴板失败，请长按输入框自行粘贴");
      urlInput.focus();
    }
  });

  // ------------------------------------------------------------ render list
  function taskCard(t) {
    const statusCls = ACTIVE.has(t.status) ? (t.status === "queued" ? "st-queued" : "pulse") : "";
    const chip = `<span class="chip st-${esc(t.status)} ${statusCls}">${STATUS_LABEL[t.status] || t.status}</span>`;
    const head = `
      <div class="task-head">
        <span class="task-id mono">${esc(t.id)}</span>
        <span class="spacer"></span>
        ${chip}
      </div>`;

    const thumb = t.thumbnail
      ? `<img class="thumb" src="${esc(t.thumbnail)}" alt="" loading="lazy" referrerpolicy="no-referrer">`
      : `<div class="thumb placeholder">…</div>`;
    // a failed task may never have resolved a title — say so instead of the
    // generic "reading info" placeholder
    let title = "";
    if (t.title) {
      title = `<div class="task-title">${esc(t.title)}</div>`;
    } else if (t.status !== "error") {
      title = `<div class="task-title muted">正在读取视频信息…</div>`;
    }
    const meta = [];
    if (t.platform) meta.push(`<span class="platform-tag">${esc(t.platform)}</span>`);
    if (PRESET_LABEL[t.preset]) meta.push(esc(PRESET_LABEL[t.preset]));
    if (t.duration) meta.push(`<span class="mono">${fmtDuration(t.duration)}</span>`);
    const body = `
      <div class="task-body">
        ${thumb}
        <div class="task-info">
          ${title}
          ${meta.length ? `<div class="task-meta">${meta.join(" ")}</div>` : ""}
        </div>
      </div>`;

    let mid = "";
    if (t.status === "downloading") {
      const pct = t.progress ? t.progress.toFixed(1) : "0";
      const stats = [`<b>${pct}%</b>`, fmtSpeed(t.speed), fmtEta(t.eta)].filter(Boolean).join(" · ");
      mid = `
        <div class="task-progress">
          <div class="bar"><i style="width:${t.progress || 0}%"></i></div>
          <div class="task-stats mono">${stats}</div>
        </div>`;
    } else if (t.status === "merging") {
      mid = `<div class="task-stats mono">合并音视频，马上就好…</div>`;
    } else if (t.status === "done") {
      const size = t.filesize ? `<span class="mono">${fmtBytes(t.filesize)}</span>` : "";
      mid = size ? `<div class="task-stats">${size}</div>` : "";
    } else if (t.status === "error") {
      mid = `<p class="task-error">取件失败：${esc(t.error || "未知原因")}</p>`;
    }

    const actions = [];
    if (t.status === "done") {
      actions.push(`<a class="btn primary sm" href="/api/tasks/${encodeURIComponent(t.id)}/file" download>保存文件</a>`);
      actions.push(`<button class="btn ghost sm" data-action="remove">删除</button>`);
    } else if (t.status === "error") {
      actions.push(`<button class="btn sm" data-action="retry" data-url="${esc(t.url)}">重试</button>`);
      actions.push(`<button class="btn ghost sm" data-action="remove">删除</button>`);
    } else if (ACTIVE.has(t.status)) {
      actions.push(`<button class="btn ghost sm" data-action="remove">取消</button>`);
    } else {
      actions.push(`<button class="btn ghost sm" data-action="remove">删除</button>`);
    }

    // the stamp appears on done; .just-stamped animates it the first time
    const stamp = t.status === "done"
      ? `<div class="stamp${prevStatus.get(t.id) !== "done" ? " just-stamped" : ""}" aria-hidden="true">已签收</div>`
      : "";

    return `<li class="task" data-id="${esc(t.id)}" data-url="${esc(t.url)}">${head}${body}${mid}
      <div class="task-actions">${actions.join("")}</div>${stamp}</li>`;
  }

  function render() {
    const html = tasks.map(taskCard).join("");
    if (taskList.innerHTML !== html) taskList.innerHTML = html;
    emptyBox.hidden = tasks.length > 0;
    taskCount.textContent = tasks.length ? `${tasks.length} 件` : "";
    for (const t of tasks) prevStatus.set(t.id, t.status);
  }

  // ------------------------------------------------------------ polling
  async function refresh() {
    try {
      tasks = await api("/api/tasks");
      render();
    } catch {
      /* transient network hiccup: keep last view */
    }
    schedulePoll();
  }

  function schedulePoll() {
    clearTimeout(pollTimer);
    const anyActive = tasks.some((t) => ACTIVE.has(t.status));
    pollTimer = setTimeout(refresh, anyActive ? 1200 : 4000);
  }

  // ------------------------------------------------------------ boot
  (async () => {
    try {
      const h = await api("/api/health");
      if (h.lan_url && !h.lan_url.includes("127.0.0.1")) {
        $("#lanUrl").textContent = h.lan_url;
        $("#lanHint").hidden = false;
      }
      const proxy = h.proxy_foreign;
      $("#proxyHint").textContent = proxy
        ? `境外平台走代理${proxy === "env" ? "（系统环境变量）" : `（${proxy}）`}，境内平台自动直连`
        : "未配置代理：境内平台可下载，YouTube 等境外平台请在 start.bat 里设置 PROXY_URL";
    } catch {
      /* health is optional */
    }
    refresh();
  })();
})();
