let sbClient = null;
const uiErrors = [];
let latestHealthLogs = [];

window.addEventListener("error", (e) => recordUiAnomaly("JS_ERR", e.message || "スクリプトエラー"));
window.addEventListener("unhandledrejection", (e) => recordUiAnomaly("ASYNC_ERR", String(e.reason || "通信エラー")));

function recordUiAnomaly(code, msg) {
  uiErrors.unshift({ time: new Date().toLocaleTimeString(), code, message: msg });
  renderHealthBanner();
}

function clearUiErrors() {
  uiErrors.length = 0;
  renderHealthBanner();
}

function setGlobalStatus(type, text) {
  const el = document.getElementById("global-status");
  el.className = "status-pill " + (type === "ok" ? "status-ok" : type === "err" ? "status-err" : "status-warn");
  el.textContent = text;
}

function ensureSupabaseLoaded() {
  return new Promise((resolve, reject) => {
    if (window.supabase && window.supabase.createClient) {
      resolve();
      return;
    }
    const s = document.createElement("script");
    s.src = "https://" + "cdn.jsdelivr.net" + "/npm/@supabase/supabase-js@2";
    s.onload = () => resolve();
    s.onerror = () => reject(new Error("Supabaseライブラリのダウンロードに失敗しました（通信環境を確認してください）"));
    document.head.appendChild(s);
  });
}

function loadConfig() {
  const url = localStorage.getItem("sb_url") || "";
  const key = localStorage.getItem("sb_key") || "";
  document.getElementById("cfg-url").value = url;
  document.getElementById("cfg-key").value = key;
  if (url && key) initSupabase(url, key);
}

function saveConfig() {
  const url = document.getElementById("cfg-url").value.trim();
  const key = document.getElementById("cfg-key").value.trim();
  if (!url || !key) {
    recordUiAnomaly("CONFIG_EMPTY", "SupabaseのURLまたはKeyが空欄です。");
    return;
  }
  localStorage.setItem("sb_url", url);
  localStorage.setItem("sb_key", key);
  initSupabase(url, key);
}

function clearConfig() {
  localStorage.removeItem("sb_url");
  localStorage.removeItem("sb_key");
  document.getElementById("cfg-url").value = "";
  document.getElementById("cfg-key").value = "";
  sbClient = null;
  setGlobalStatus("warn", "設定クリア済");
}

async function initSupabase(url, key) {
  try {
    setGlobalStatus("warn", "接続中...");
    await ensureSupabaseLoaded();
    sbClient = window.supabase.createClient(url, key);
    await refreshAll();
  } catch (e) {
    recordUiAnomaly("INIT_ERR", "接続初期化エラー: " + e.message);
    setGlobalStatus("err", "接続エラー");
  }
}

function escapeHtml(str) {
  return String(str).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function renderHealthBanner() {
  const banner = document.getElementById("health-banner");
  const listEl = document.getElementById("health-list");
  const crit = latestHealthLogs.filter(x => !x.resolved && (x.severity === "error" || x.severity === "critical"));
  const warn = latestHealthLogs.filter(x => !x.resolved && x.severity === "warning");

  if (uiErrors.length > 0 || crit.length > 0) {
    setGlobalStatus("err", `異常検知 (${uiErrors.length + crit.length}件)`);
    banner.className = "alert-box alert-err";
    banner.innerHTML = "<strong>【異常を検知しました】</strong> 下のログを確認し、「AI診断レポートをコピー」して貼り付けてください。";
  } else if (warn.length > 0) {
    setGlobalStatus("warn", `警告あり (${warn.length}件)`);
    banner.className = "alert-box alert-warn";
    banner.innerHTML = "<strong>【軽微な警告あり】</strong> システムは稼働中ですが注意ログがあります。";
  } else if (sbClient) {
    setGlobalStatus("ok", "全システム正常稼働");
    banner.className = "alert-box";
    banner.innerHTML = "異常は検知されていません。正常に同期しています。";
  }

  const rows = [];
  uiErrors.forEach(e => {
    rows.push(`<div class="item" style="border-color:var(--err)"><div class="item-meta"><span>[画面異常] ${e.code}</span><span>${e.time}</span></div><div>${escapeHtml(e.message)}</div></div>`);
  });
  latestHealthLogs.slice(0, 6).forEach(log => {
    const col = (log.severity === "error" || log.severity === "critical") ? "var(--err)" : (log.severity === "warning" ? "var(--warn)" : "var(--border)");
    const btn = !log.resolved ? `<button onclick="resolveHealth('${log.id}')">確認済にする</button>` : `<span class="small-note">解決済</span>`;
    rows.push(`<div class="item" style="border-color:${col}"><div class="item-meta"><span>[${log.severity.toUpperCase()}] ${escapeHtml(log.source_module)}</span><span>${new Date(log.created_at).toLocaleString()}</span></div><div style="margin-bottom:6px;">${escapeHtml(log.message)}</div>${btn}</div>`);
  });
  listEl.innerHTML = rows.join("");
}

async function resolveHealth(id) {
  if (!sbClient) return;
  await sbClient.from("system_health").update({ resolved: true }).eq("id", id);
  refreshAll();
}

async function refreshAll() {
  if (!sbClient) return;
  try {
    const [hRes, tRes, mRes] = await Promise.all([
      sbClient.from("system_health").select("*").order("created_at", { ascending: false }).limit(10),
      sbClient.from("research_tasks").select("*").order("created_at", { ascending: false }).limit(15),
      sbClient.from("research_memory").select("*").order("created_at", { ascending: false }).limit(10)
    ]);
    if (hRes.error) throw hRes.error;
    if (tRes.error) throw tRes.error;
    if (mRes.error) throw mRes.error;

    latestHealthLogs = hRes.data || [];
    renderHealthBanner();
    renderApprovals(tRes.data || []);
    renderMemoryAndTasks(mRes.data || [], tRes.data || []);
    document.getElementById("last-sync").textContent = "同期: " + new Date().toLocaleTimeString();
  } catch (err) {
    recordUiAnomaly("DB_ERR", "データ取得エラー（SQL未実行またはURL/Key誤り）: " + (err.message || JSON.stringify(err)));
  }
}

function renderApprovals(tasks) {
  const el = document.getElementById("approval-list");
  const pending = tasks.filter(t => t.status === "needs_approval");
  if (!pending.length) {
    el.innerHTML = `<div class="small-note">現在、承認待ちの自己拡張案はありません。</div>`;
    return;
  }
  el.innerHTML = pending.map(t => `<div class="item"><div class="item-meta"><span>${escapeHtml(t.category)}</span><span>優先度:${t.priority}</span></div><strong>${escapeHtml(t.title)}</strong><div class="small-note" style="margin:4px 0;">${escapeHtml(t.result_summary || "")}</div><div class="btn-row"><button class="btn-ok" onclick="decideTask('${t.id}','pending')">承認</button><button class="btn-danger" onclick="decideTask('${t.id}','rejected')">拒否</button></div></div>`).join("");
}

async function decideTask(id, status) {
  if (!sbClient) return;
  const { error } = await sbClient.from("research_tasks").update({ status, updated_at: new Date().toISOString() }).eq("id", id);
  if (error) recordUiAnomaly("UPDATE_ERR", error.message);
  else refreshAll();
}

function renderMemoryAndTasks(memories, tasks) {
  const el = document.getElementById("memory-list");
  const blocks = [];
  tasks.slice(0, 6).forEach(t => {
    const tag = t.verified ? "検証済" : `未検証(信頼度:${t.confidence_score})`;
    blocks.push(`<div class="item"><div class="item-meta"><span>[タスク] ${escapeHtml(t.status)}</span><span class="badge">${tag}</span></div><strong>${escapeHtml(t.title)}</strong><div class="small-note" style="margin-top:4px;">${escapeHtml(t.result_summary || "")}</div></div>`);
  });
  memories.slice(0, 6).forEach(m => {
    blocks.push(`<div class="item"><div class="item-meta"><span>[記憶] ${escapeHtml(m.memory_type)}</span><span>${new Date(m.created_at).toLocaleString()}</span></div><strong>${escapeHtml(m.title)}</strong><pre>${escapeHtml(m.content)}</pre></div>`);
  });
  el.innerHTML = blocks.length ? blocks.join("") : `<div class="small-note">データがありません。GitHub Actionsを実行すると表示されます。</div>`;
}

async function addTask() {
  if (!sbClient) { recordUiAnomaly("NO_DB", "先にSupabase設定を保存してください。"); return; }
  const title = document.getElementById("new-task-title").value.trim();
  const category = document.getElementById("new-task-cat").value;
  if (!title) return;
  const { error } = await sbClient.from("research_tasks").insert({ title, category, status: "pending", priority: 6, verified: false });
  if (error) recordUiAnomaly("INSERT_ERR", error.message);
  else { document.getElementById("new-task-title").value = ""; refreshAll(); }
}

function copyDiagnosticReport() {
  const report = { timestamp: new Date().toISOString(), uiErrors, backendHealth: latestHealthLogs.slice(0, 5) };
  navigator.clipboard.writeText(JSON.stringify(report, null, 2))
    .then(() => alert("AI診断レポートをコピーしました！"))
    .catch(() => alert("コピーに失敗しました。"));
}

loadConfig();
