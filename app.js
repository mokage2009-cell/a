let sbConfig = null;
const uiErrors = [];
let latestHealthLogs = [];
let currentFilter = "all";

window.addEventListener("error", (e) => recordUiAnomaly("JS_ERR", e.message || "スクリプトエラー"));
window.addEventListener("unhandledrejection", (e) => recordUiAnomaly("ASYNC_ERR", String(e.reason || "通信エラー")));

function renderShell() {
  const style = document.createElement("style");
  style.textContent = `
    *{box-sizing:border-box} body{padding-bottom:78px;line-height:1.5}
    header{background:#111827;border-bottom:1px solid #263248;padding:12px 16px;position:sticky;top:0;z-index:20;display:flex;justify-content:space-between;align-items:center}
    h1{font-size:15px;margin:0;color:#38bdf8}
    .pill{font-size:11px;padding:4px 10px;border-radius:999px;font-weight:bold;background:#1a2333;border:1px solid #263248}
    .ok{color:#22c55e;border-color:#22c55e} .warn{color:#f59e0b;border-color:#f59e0b} .err{color:#ef4444;border-color:#ef4444}
    .wrap{max-width:720px;margin:0 auto;padding:14px;display:flex;flex-direction:column;gap:14px}
    .page{display:none;flex-direction:column;gap:14px} .page.active{display:flex}
    .card{background:#131a26;border:1px solid #263248;border-radius:10px;padding:14px}
    .ctitle{font-size:13px;font-weight:bold;color:#38bdf8;margin:0 0 10px 0;display:flex;justify-content:space-between;align-items:center}
    .abox{border-radius:8px;padding:10px;font-size:12px;border:1px solid #263248;background:#1a2333}
    .aerr{border-color:#ef4444;background:rgba(239,68,68,0.15)} .awarn{border-color:#f59e0b;background:rgba(245,158,11,0.15)}
    .brow{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
    button{background:#1a2333;color:#e6edf7;border:1px solid #263248;border-radius:6px;padding:7px 11px;font-size:12px;font-weight:bold;cursor:pointer}
    .bpri{background:#0284c7;border-color:#38bdf8;color:#fff}
    .bok{background:rgba(34,197,94,0.2);border-color:#22c55e;color:#86efac}
    .bdng{background:rgba(239,68,68,0.2);border-color:#ef4444;color:#fca5a5}
    .fbtn.active{background:#0284c7;border-color:#38bdf8;color:#fff}
    input{width:100%;background:#0b0f17;color:#e6edf7;border:1px solid #263248;border-radius:6px;padding:10px;font-size:13px;margin-bottom:8px}
    .grid2{display:grid;grid-template-columns:repeat(2,1fr);gap:8px}
    .core{grid-column:span 2;background:#0f2942;border:1px solid #38bdf8;border-radius:8px;padding:10px;text-align:center;font-size:12px}
    .node,.item{background:#1a2333;border:1px solid #263248;border-radius:8px;padding:10px;font-size:12px;margin-bottom:8px}
    .meta{display:flex;justify-content:space-between;align-items:center;font-size:11px;color:#8b9bb4;margin-bottom:4px}
    .note{font-size:11px;color:#8b9bb4}
    .dbox{margin-top:8px;padding:9px;background:#0b0f17;border-radius:6px;border:1px solid #263248;white-space:pre-line}
    .pbox{margin-top:6px;padding:8px;background:#111827;border-radius:6px;border-left:3px solid #38bdf8;font-size:11px}
    .pbox a{color:#38bdf8;text-decoration:underline;word-break:break-all}
    pre{background:#0b0f17;padding:8px;border-radius:6px;font-size:11px;border:1px solid #263248;white-space:pre-wrap;word-break:break-all}
    .bar-row{display:flex;align-items:center;gap:8px;margin-bottom:6px;font-size:11px}
    .bar-track{flex:1;height:12px;background:#1e293b;border-radius:6px;overflow:hidden}
    .bar-fill{height:100%;background:#38bdf8}
    nav{position:fixed;bottom:0;left:0;right:0;background:#111827;border-top:1px solid #263248;display:flex;padding:6px 2px;z-index:30}
    .nbtn{flex:1;background:transparent;border:none;color:#8b9bb4;font-size:11px;padding:6px;border-radius:8px}
    .nbtn.active{color:#38bdf8;background:rgba(56,189,248,0.12)}
  `;
  document.head.appendChild(style);

  document.getElementById("app").innerHTML = [
    '<header><h1>AUTONOMOUS CORE</h1><div id="gstat" class="pill warn">未接続</div></header>',
    '<div class="wrap">',
    '<div id="p-home" class="page active">',
      '<div class="card"><div class="ctitle"><span>異常検知・自己診断モニター</span><button id="b-diag">再診断</button></div>',
      '<div id="hban" class="abox awarn">下の「基盤設定」にSupabase情報を入力してください。</div>',
      '<div class="brow"><button id="b-copy">AI診断レポートをコピー</button><button id="b-clr">画面エラー消去</button></div>',
      '<div id="hlist" style="margin-top:10px"></div></div>',
      '<div class="card"><div class="ctitle"><span>研究室マップ</span><span class="note" id="lsync">未同期</span></div>',
      '<div class="grid2"><div class="core"><strong>Autonomous Core（高速連続自律・相互検証）</strong><br>立案AI＋監査AI＋arXiv論文照合＋外部心臓エンジン</div>',
      '<div class="node"><strong>数学・論文検証</strong>120点高速バッチ＆arXiv根拠取得</div>',
      '<div class="node"><strong>外部サイト心臓</strong>ゲーム開発等の素材整理代行</div></div></div>',
      '<div class="card"><div class="ctitle"><span>承認待ちキュー（自己拡張案）</span><button onclick="refreshAll()">更新</button></div><div id="alist" class="note">接続後に表示されます。</div></div>',
      '<div class="card"><div class="ctitle"><span>共通基盤・API設定（端末内保存）</span></div>',
      '<input id="curl" placeholder="Supabase Project URL" /><input id="ckey" type="password" placeholder="Supabase publishable / anon key" />',
      '<div class="brow"><button class="bpri" onclick="saveCfg()">保存して接続テスト</button><button onclick="clrCfg()">クリア</button></div></div>',
    '</div>',
    '<div id="p-mon" class="page">',
      '<div class="card"><div class="ctitle"><span>リアルタイム検証モニター</span><button onclick="refreshAll()">最新反映</button></div><div id="livebox" class="dbox note">読み込み中...</div></div>',
      '<div class="card"><div class="ctitle"><span>臨界線上 |ζ(s)| バッチ最小値推移</span></div><div id="chartbox" class="dbox note">履歴なし</div></div>',
    '</div>',
    '<div id="p-task" class="page">',
      '<div class="card"><div class="ctitle"><span>新規研究タスクの投入</span></div><input id="ntitle" placeholder="検証したいテーマや仮説を入力..." /><button class="bpri" style="width:100%" onclick="addTask()">タスクを投入する</button></div>',
      '<div class="card"><div class="ctitle"><span>研究タスク一覧（根拠論文・採択/棄却結果）</span><button onclick="refreshAll()">更新</button></div>',
      '<div class="brow" style="margin-bottom:10px">',
        '<button class="fbtn active" onclick="setFilter(\'all\',this)">すべて</button>',
        '<button class="fbtn" onclick="setFilter(\'completed\',this)">採択のみ</button>',
        '<button class="fbtn" onclick="setFilter(\'rejected\',this)">棄却のみ</button>',
        '<button class="fbtn" onclick="setFilter(\'pending\',this)">待機中</button>',
      '</div>',
      '<div id="tlist" class="note">タスクなし</div></div>',
    '</div>',
    '<div id="p-ext" class="page">',
      '<div class="card"><div class="ctitle"><span>外部サイトへの「心臓」接続コード生成</span></div>',
      '<div class="note" style="margin-bottom:8px">ブラウザゲーム等のボタン処理に貼ると、この自律エンジンへ依頼を送れます。</div>',
      '<input id="eproj" value="browser_game_admin" placeholder="プロジェクト名" />',
      '<button class="bpri" onclick="genSnippet()">接続コード生成</button><pre id="ecode">上のボタンを押してください。</pre>',
      '<div class="brow"><button onclick="copySnippet()">コードをコピー</button></div></div>',
      '<div class="card"><div class="ctitle"><span>外部プロジェクト依頼・結果</span><button onclick="refreshAll()">更新</button></div><div id="elist" class="note">依頼履歴なし</div></div>',
    '</div>',
    '</div>',
    '<nav>',
      '<button class="nbtn active" onclick="go(\'p-home\',this)">🧭<br>司令室</button>',
      '<button class="nbtn" onclick="go(\'p-mon\',this)">📡<br>検証モニター</button>',
      '<button class="nbtn" onclick="go(\'p-task\',this)">🧪<br>研究タスク</button>',
      '<button class="nbtn" onclick="go(\'p-ext\',this)">🫀<br>外部心臓</button>',
    '</nav>'
  ].join("");

  document.getElementById("b-diag").onclick = refreshAll;
  document.getElementById("b-copy").onclick = copyDiag;
  document.getElementById("b-clr").onclick = clearUiErrors;
}
function go(id, btn) {
  document.querySelectorAll(".page").forEach(p => p.classList.remove("active"));
  document.querySelectorAll(".nbtn").forEach(b => b.classList.remove("active"));
  document.getElementById(id).classList.add("active");
  btn.classList.add("active");
}

function setFilter(f, btn) {
  currentFilter = f;
  document.querySelectorAll(".fbtn").forEach(b => b.classList.remove("active"));
  if (btn) btn.classList.add("active");
  refreshAll();
}

function esc(s) {
  return String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
}

function setStat(t, txt) {
  const el = document.getElementById("gstat");
  if (el) { el.className = "pill " + t; el.textContent = txt; }
}

function recordUiAnomaly(code, msg) {
  uiErrors.unshift({ time: new Date().toLocaleTimeString(), code, message: msg });
  renderHealth();
}

function clearUiErrors() {
  uiErrors.length = 0;
  renderHealth();
  const b = document.getElementById("hban");
  if (b) { b.className = "abox"; b.textContent = "画面エラー表示を消去しました。"; }
}

async function sbReq(table, method = "GET", query = "", body = null) {
  if (!sbConfig) throw new Error("Supabase設定が未保存です");
  const base = sbConfig.url.replace(/\/+$/, "");
  const res = await fetch(`${base}/rest/v1/${table}${query ? "?" + query : ""}`, {
    method,
    headers: { "apikey": sbConfig.key, "Authorization": `Bearer ${sbConfig.key}`, "Content-Type": "application/json", "Prefer": "return=representation" },
    body: body ? JSON.stringify(body) : null
  });
  const txt = await res.text();
  let data = null;
  try { data = txt ? JSON.parse(txt) : null; } catch (_) { data = txt; }
  if (!res.ok) throw new Error((data && data.message) ? data.message : `HTTP ${res.status}`);
  return data;
}

function loadCfg() {
  const u = localStorage.getItem("sb_url") || "";
  const k = localStorage.getItem("sb_key") || "";
  document.getElementById("curl").value = u;
  document.getElementById("ckey").value = k;
  if (u && k) { sbConfig = { url: u, key: k }; refreshAll(); }
}

function saveCfg() {
  const u = document.getElementById("curl").value.trim();
  const k = document.getElementById("ckey").value.trim();
  if (!u || !k) { recordUiAnomaly("CFG_EMPTY", "URLまたはKeyが空欄です"); return; }
  localStorage.setItem("sb_url", u);
  localStorage.setItem("sb_key", k);
  sbConfig = { url: u, key: k };
  refreshAll();
}

function clrCfg() {
  localStorage.removeItem("sb_url");
  localStorage.removeItem("sb_key");
  document.getElementById("curl").value = "";
  document.getElementById("ckey").value = "";
  sbConfig = null;
  setStat("warn", "設定クリア済");
}

function renderHealth() {
  const b = document.getElementById("hban");
  const list = document.getElementById("hlist");
  if (!b || !list) return;
  const crit = latestHealthLogs.filter(x => !x.resolved && (x.severity === "error" || x.severity === "critical"));
  const warn = latestHealthLogs.filter(x => !x.resolved && x.severity === "warning");

  if (uiErrors.length || crit.length) {
    setStat("err", `異常検知 (${uiErrors.length + crit.length}件)`);
    b.className = "abox aerr";
    b.innerHTML = "<strong>【異常検知】</strong> 下のログを確認し「AI診断レポートをコピー」してください。";
  } else if (warn.length) {
    setStat("warn", `警告 (${warn.length}件)`);
    b.className = "abox awarn";
    b.innerHTML = "<strong>【軽微な警告】</strong> 注意ログがあります。";
  } else if (sbConfig) {
    setStat("ok", "全システム正常稼働");
    b.className = "abox";
    b.textContent = `異常なし（最終診断: ${new Date().toLocaleTimeString()}）`;
  }

  const rows = uiErrors.map(e => `<div class="item" style="border-color:#ef4444"><div class="meta"><span>[画面異常] ${e.code}</span><span>${e.time}</span></div><div>${esc(e.message)}</div></div>`);
  latestHealthLogs.slice(0, 6).forEach(l => {
    const col = (l.severity === "error" || l.severity === "critical") ? "#ef4444" : (l.severity === "warning" ? "#f59e0b" : "#263248");
    const btn = !l.resolved ? `<button onclick="resHealth('${l.id}')">確認済にする</button>` : `<span class="note">解決済</span>`;
    rows.push(`<div class="item" style="border-color:${col}"><div class="meta"><span>[${l.severity.toUpperCase()}] ${esc(l.source_module)}</span><span>${new Date(l.created_at).toLocaleString()}</span></div><div style="margin-bottom:6px">${esc(l.message)}</div>${btn}</div>`);
  });
  list.innerHTML = rows.join("");
}

async function resHealth(id) {
  await sbReq("system_health", "PATCH", `id=eq.${encodeURIComponent(id)}`, { resolved: true });
  refreshAll();
}

async function refreshAll() {
  if (!sbConfig) { recordUiAnomaly("NO_DB", "先に基盤設定を入力して保存してください"); return; }
  setStat("warn", "同期中...");
  try {
    const [h, t, m] = await Promise.all([
      sbReq("system_health", "GET", "select=*&order=created_at.desc&limit=10"),
      sbReq("research_tasks", "GET", "select=*&order=created_at.desc&limit=40"),
      sbReq("research_memory", "GET", "select=*&order=created_at.desc&limit=15")
    ]);
    latestHealthLogs = Array.isArray(h) ? h : [];
    const tasks = Array.isArray(t) ? t : [];
    const mems = Array.isArray(m) ? m : [];
    renderHealth();
    renderApprovals(tasks);
    renderMonitor(tasks, mems);
    renderTasks(tasks);
    renderExt(tasks);
    document.getElementById("lsync").textContent = "同期: " + new Date().toLocaleTimeString();
  } catch (err) {
    setStat("err", "DB通信エラー");
    recordUiAnomaly("DB_ERR", err.message);
  }
}

function renderApprovals(tasks) {
  const el = document.getElementById("alist");
  const p = tasks.filter(x => x.status === "needs_approval");
  el.innerHTML = p.length ? p.map(t => `<div class="item"><strong>${esc(t.title)}</strong><div class="brow"><button class="bok" onclick="decTask('${t.id}','pending')">承認</button><button class="bdng" onclick="decTask('${t.id}','rejected')">拒否</button></div></div>`).join("") : "現在、承認待ちはありません。";
}

async function decTask(id, status) {
  await sbReq("research_tasks", "PATCH", `id=eq.${encodeURIComponent(id)}`, { status });
  refreshAll();
}

function renderMonitor(tasks, mems) {
  const box = document.getElementById("livebox");
  const cbox = document.getElementById("chartbox");
  const pend = tasks.filter(x => x.status === "pending");
  const adoptedCnt = tasks.filter(x => x.status === "completed").length;
  const rejectedCnt = tasks.filter(x => x.status === "rejected").length;
  let calc = null;
  if (mems[0] && mems[0].content) { try { calc = JSON.parse(mems[0].content).calc; } catch (_) {} }
  const focus = pend.length ? `待機中タスク: ${esc(pend[0].title)}` : (tasks[0] ? `直近検証: ${esc(tasks[0].title)}` : "スタンバイ中");
  box.innerHTML = `<strong>${focus}</strong><div class="grid2" style="margin-top:8px"><div class="node">最新座標<br><strong>${calc ? esc(calc.best_s || calc.s || "-") : "-"}</strong></div><div class="node">最小|ζ(s)|<br><strong>${calc && calc.min_zeta_abs !== undefined ? Number(calc.min_zeta_abs).toFixed(6) : "-"}</strong></div><div class="node">採択 / 棄却<br><strong>${adoptedCnt}件 / ${rejectedCnt}件</strong></div><div class="node">待機キュー<br><strong>${pend.length} 件</strong></div></div>`;

  const bars = [];
  mems.slice(0, 8).forEach(m => {
    try {
      const c = JSON.parse(m.content).calc || {};
      const v = c.min_zeta_abs !== undefined ? c.min_zeta_abs : c.zeta_abs;
      if (v !== undefined) {
        const pct = Math.min(100, Math.max(5, Math.round((Number(v) / 2.0) * 100)));
        bars.push(`<div class="bar-row"><span style="width:90px">${esc(String(c.best_s || c.s || "").replace("0.5 + ","t="))}</span><div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div><span>${Number(v).toFixed(4)}</span></div>`);
      }
    } catch (_) {}
  });
  cbox.innerHTML = bars.length ? bars.join("") : "計算履歴がありません。";
}

function renderTasks(tasks) {
  const el = document.getElementById("tlist");
  let list = tasks.filter(x => x.status !== "needs_approval" && (x.project_name || "riemann_lab") === "riemann_lab");
  if (currentFilter !== "all") {
    list = list.filter(x => x.status === currentFilter);
  }
  if (!list.length) { el.textContent = "該当するタスクがありません。"; return; }

  el.innerHTML = list.map(t => {
    const plan = t.plan_json || {};
    const stText = t.status === "completed" ? "採択済" : (t.status === "rejected" ? "棄却(リジェクト)" : "待機中");
    const stCol = t.status === "completed" ? "#22c55e" : (t.status === "rejected" ? "#ef4444" : "#f59e0b");
    const cinfo = plan.calc ? `座標: ${plan.calc.best_s || plan.calc.s || "-"} / 最小|ζ|: ${plan.calc.min_zeta_abs ?? "-"}` : "";

    let papersHtml = "";
    if (Array.isArray(plan.papers) && plan.papers.length > 0) {
      papersHtml = plan.papers.map(p => `<div class="pbox"><strong>[根拠論文 arXiv]</strong> ${esc(p.title)} (${esc(p.year || "")})<br><a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.url)}</a></div>`).join("");
    }

    const res = t.result_summary
      ? `<div class="dbox"><div class="note" style="color:#38bdf8">【個別検証結果】 ${esc(plan.ai_provider || "")} (監査スコア: ${t.confidence_score ?? "-"})</div>${cinfo ? `<div class="note">${esc(cinfo)}</div>` : ""}<div>${esc(t.result_summary)}</div>${papersHtml}</div>`
      : `<div class="note">検証待機中...</div>`;

    return `<div class="item" style="border-left:3px solid ${stCol}"><div class="meta"><span style="color:${stCol};font-weight:bold">● ${stText}</span><button class="bdng" style="padding:3px 8px" onclick="delTask('${t.id}')">削除</button></div><strong>${esc(t.title)}</strong>${res}</div>`;
  }).join("");
}

function renderExt(tasks) {
  const el = document.getElementById("elist");
  const list = tasks.filter(x => x.project_name && x.project_name !== "riemann_lab" && x.project_name !== "system_core");
  el.innerHTML = list.length ? list.map(t => `<div class="item"><div class="meta"><span>${esc(t.project_name)} (${esc(t.status)})</span><button class="bdng" style="padding:3px 8px" onclick="delTask('${t.id}')">削除</button></div><strong>${esc(t.title)}</strong><div class="dbox">${esc(t.result_summary || "処理待ち...")}</div></div>`).join("") : "外部依頼はまだありません。";
}
function genSnippet() {
  const p = (document.getElementById("eproj").value || "browser_game_admin").trim();
  const u = sbConfig ? sbConfig.url.replace(/\/+$/, "") : "YOUR_SUPABASE_URL";
  const k = sbConfig ? sbConfig.key : "YOUR_SUPABASE_KEY";
  document.getElementById("ecode").textContent = `async function sendToHeart(title, data={}){\n  const r = await fetch("${u}/rest/v1/research_tasks", {\n    method:"POST",\n    headers:{"apikey":"${k}","Authorization":"Bearer ${k}","Content-Type":"application/json"},\n    body:JSON.stringify({title, category:"external_adapter", project_name:"${p}", external_payload:data, status:"pending", priority:9})\n  });\n  return await r.json();\n}`;
}

function copySnippet() {
  navigator.clipboard.writeText(document.getElementById("ecode").textContent).then(() => alert("コピーしました！"));
}

async function addTask() {
  if (!sbConfig) { recordUiAnomaly("NO_DB", "先に司令室でSupabase設定を保存してください"); return; }
  const inp = document.getElementById("ntitle");
  const title = inp.value.trim();
  if (!title) return;
  await sbReq("research_tasks", "POST", "", { title, category: "riemann_math", project_name: "riemann_lab", status: "pending", priority: 8 });
  inp.value = "";
  refreshAll();
}

async function delTask(id) {
  if (!confirm("このタスクを削除しますか？")) return;
  await sbReq("research_tasks", "DELETE", `id=eq.${encodeURIComponent(id)}`);
  refreshAll();
}

function copyDiag() {
  navigator.clipboard.writeText(JSON.stringify({ time: new Date().toISOString(), uiErrors, backend: latestHealthLogs.slice(0, 5) }, null, 2)).then(() => alert("診断レポートをコピーしました！"));
}

renderShell();
loadCfg();


