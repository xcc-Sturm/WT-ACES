"""Built-in zero-dependency single-page Web admin dashboard for wt-aces-server."""
from __future__ import annotations

WEB_UI_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>WT ACES Server — 局域网服务端管理台</title>
<style>
  :root {
    --bg: #0f1419;
    --panel: #171e26;
    --panel-alt: #1d2630;
    --border: #2a3644;
    --text: #e6edf3;
    --muted: #8b9bb0;
    --accent: #38bdf8;
    --ok: #22c55e;
    --warn: #f59e0b;
    --danger: #ef4444;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: "Microsoft YaHei UI", "Segoe UI", system-ui, sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.45;
  }
  header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 14px 20px;
    background: var(--panel);
    border-bottom: 1px solid var(--border);
  }
  header h1 {
    margin: 0;
    font-size: 18px;
    font-weight: 600;
    letter-spacing: 0.2px;
  }
  .badge {
    display: inline-block;
    padding: 2px 9px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
    background: var(--panel-alt);
    border: 1px solid var(--border);
    color: var(--muted);
  }
  .badge.ok { color: #86efac; border-color: #166534; background: #052e16; }
  .badge.warn { color: #fde68a; border-color: #92400e; background: #451a03; }
  .badge.err { color: #fca5a5; border-color: #991b1b; background: #450a0a; }
  main {
    max-width: 1220px;
    margin: 0 auto;
    padding: 18px 20px 36px;
    display: grid;
    gap: 16px;
  }
  .grid-2 {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(360px, 1fr));
    gap: 16px;
  }
  .card {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 16px;
  }
  .card h2 {
    margin: 0 0 12px;
    font-size: 15px;
    font-weight: 600;
    color: var(--accent);
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .kv-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(135px, 1fr));
    gap: 10px;
  }
  .kv {
    background: var(--panel-alt);
    border: 1px solid var(--border);
    border-radius: 7px;
    padding: 8px 10px;
  }
  .kv .k { font-size: 11px; color: var(--muted); }
  .kv .v { font-size: 14px; font-weight: 600; margin-top: 2px; word-break: break-all; }
  label { font-size: 12px; color: var(--muted); display: block; margin-bottom: 4px; }
  input, select {
    background: var(--bg);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 6px 9px;
    font-size: 13px;
  }
  input[type="text"], input[type="password"], input[type="number"], select { width: 100%; }
  button {
    cursor: pointer;
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 6px 12px;
    font-size: 13px;
    font-weight: 600;
    background: var(--panel-alt);
    color: var(--text);
  }
  button:hover { border-color: var(--accent); }
  button.primary { background: #0284c7; border-color: #0369a1; color: #fff; }
  button.primary:hover { background: #0369a1; }
  button.danger { background: #991b1b; border-color: #b91c1c; color: #fff; }
  button.danger:hover { background: #b91c1c; }
  button.sm { padding: 3px 8px; font-size: 12px; }
  .form-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 10px;
    margin-bottom: 12px;
  }
  .tabs { display: flex; gap: 6px; margin-bottom: 12px; }
  .tabs button.active { background: #0c4a6e; border-color: var(--accent); color: #e0f2fe; }
  .hidden { display: none; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td {
    text-align: left;
    padding: 8px 10px;
    border-bottom: 1px solid var(--border);
  }
  th { color: var(--muted); font-weight: 600; font-size: 12px; }
  .msg {
    font-size: 12px;
    padding: 7px 10px;
    border-radius: 6px;
    background: var(--panel-alt);
    border: 1px solid var(--border);
    color: var(--muted);
    margin-top: 8px;
    white-space: pre-wrap;
  }
  .msg.ok { border-color: #166534; color: #86efac; }
  .msg.err { border-color: #991b1b; color: #fca5a5; }
  .muted { color: var(--muted); font-size: 12px; }
</style>
</head>
<body>
<header>
  <div class="row">
    <h1>WT ACES Server — 局域网服务端管理台</h1>
    <span id="hdr-state" class="badge">连接中...</span>
  </div>
  <div class="row">
    <input id="admin-token" type="password" placeholder="Admin API Token（若启用）" style="width:230px;" />
    <button class="primary" onclick="connectAdmin()">连接 / 刷新</button>
    <span id="auth-badge" class="badge">未验证</span>
  </div>
</header>

<main>
  <div class="grid-2">
    <section class="card">
      <h2>公开房间信息 <span class="muted">GET /api/join-info</span></h2>
      <div class="kv-grid">
        <div class="kv"><div class="k">状态</div><div class="v" id="pub-state">-</div></div>
        <div class="kv"><div class="k">游戏地址</div><div class="v" id="pub-addr">-</div></div>
        <div class="kv"><div class="k">会话 ID</div><div class="v" id="pub-sid">-</div></div>
        <div class="kv"><div class="k">在线人数</div><div class="v" id="pub-players">-</div></div>
        <div class="kv"><div class="k">当前任务</div><div class="v" id="pub-mission">-</div></div>
        <div class="kv"><div class="k">房间密码</div><div class="v" id="pub-key">-</div></div>
        <div class="kv"><div class="k">基准版本</div><div class="v" id="pub-ver">-</div></div>
        <div class="kv"><div class="k">对局时钟</div><div class="v" id="pub-mt">-</div></div>
      </div>
    </section>

    <section class="card">
      <h2>
        <span>当前战局遥测 <span class="muted">GET /api/status</span></span>
        <button class="danger sm" onclick="stopMatch()">停止当前战局</button>
      </h2>
      <div class="kv-grid">
        <div class="kv"><div class="k">运行态 / mp_state</div><div class="v" id="st-state">-</div></div>
        <div class="kv"><div class="k">票数 (T1 / T2)</div><div class="v" id="st-tickets">-</div></div>
        <div class="kv"><div class="k">连接 / 残留实体</div><div class="v" id="st-conn">-</div></div>
        <div class="kv"><div class="k">Host CPU / RAM</div><div class="v" id="st-perf">-</div></div>
        <div class="kv"><div class="k">Tick 帧率</div><div class="v" id="st-hz">-</div></div>
        <div class="kv"><div class="k">异常 / 踢出</div><div class="v" id="st-err">-</div></div>
      </div>
      <div id="action-msg" class="msg">提示：公开房间信息自动刷新；输入 Admin Token 后可控制启停、切图与踢人。</div>
    </section>
  </div>

  <section class="card">
    <h2>启动 / 在线切换战局</h2>
    <div class="tabs">
      <button id="tab-btn-blk" class="active" onclick="switchTab('blk')">现有任务 (.blk)</button>
      <button id="tab-btn-gen" onclick="switchTab('gen')">动态生成零 AI 任务</button>
    </div>

    <div id="tab-blk">
      <div class="form-grid">
        <div>
          <label>选择任务文件</label>
          <select id="sel-mission"></select>
        </div>
        <div>
          <label>结算后自动退出 (秒, -1 禁用)</label>
          <input id="blk-exit-settle" type="number" value="-1" min="-1" max="300" />
        </div>
      </div>
      <div class="row">
        <button class="primary" onclick="startOrSwitch('start', 'blk')">启动战局</button>
        <button onclick="startOrSwitch('switch', 'blk')">在线切图</button>
      </div>
    </div>

    <div id="tab-gen" class="hidden">
      <div class="form-grid">
        <div>
          <label>地图 (61 张陆战地图)</label>
          <select id="sel-map"></select>
        </div>
        <div>
          <label>载具预设</label>
          <select id="sel-preset"></select>
        </div>
        <div>
          <label>每队槽位数</label>
          <input id="gen-slots" type="number" value="4" min="1" max="16" />
        </div>
        <div>
          <label>限时 (分钟)</label>
          <input id="gen-timelimit" type="number" value="15" min="1" max="120" />
        </div>
        <div>
          <label>时段</label>
          <select id="gen-env">
            <option value="Day">Day</option>
            <option value="Morning">Morning</option>
            <option value="Noon">Noon</option>
            <option value="Evening">Evening</option>
          </select>
        </div>
        <div>
          <label>天气</label>
          <select id="gen-weather">
            <option value="clear">clear</option>
            <option value="good">good</option>
            <option value="hazy">hazy</option>
            <option value="cloudy">cloudy</option>
            <option value="overcast">overcast</option>
          </select>
        </div>
      </div>
      <div class="row">
        <button class="primary" onclick="startOrSwitch('start', 'gen')">生成并启动</button>
        <button onclick="startOrSwitch('switch', 'gen')">生成并在线切图</button>
      </div>
    </div>
  </section>

  <section class="card">
    <h2>在线玩家列表 <span class="muted">GET /api/players</span></h2>
    <table>
      <thead>
        <tr>
          <th>PID</th>
          <th>UID</th>
          <th>昵称</th>
          <th>阵营</th>
          <th>载具</th>
          <th>DM (受损/损毁/总)</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody id="players-body">
        <tr><td colspan="7" class="muted">等待连接管理 API...</td></tr>
      </tbody>
    </table>
  </section>

  <section class="card">
    <h2>历史战局记录 <span class="muted">GET /api/history</span></h2>
    <table>
      <thead>
        <tr>
          <th>Session ID</th>
          <th>任务</th>
          <th>时长 (s)</th>
          <th>结算状态</th>
          <th>票数 (T1/T2)</th>
          <th>异常</th>
          <th>踢出 / 清理</th>
        </tr>
      </thead>
      <tbody id="history-body">
        <tr><td colspan="7" class="muted">暂无数据</td></tr>
      </tbody>
    </table>
  </section>
</main>

<script>
const TOKEN_KEY = "wt_aces_admin_token";
let activeTab = "blk";
let catalogsLoaded = false;

function getToken() {
  return (document.getElementById("admin-token").value || "").trim();
}

function setMsg(text, kind) {
  const el = document.getElementById("action-msg");
  el.textContent = text;
  el.className = "msg" + (kind ? " " + kind : "");
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}

async function apiFetch(path, opts = {}) {
  const headers = Object.assign({ "Accept": "application/json" }, opts.headers || {});
  const tok = getToken();
  if (tok && opts.auth !== false) {
    headers["Authorization"] = "Bearer " + tok;
  }
  if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  const resp = await fetch(path, {
    method: opts.method || "GET",
    headers,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  let data = {};
  try { data = await resp.json(); } catch (_) {}
  return { status: resp.status, data };
}

function switchTab(name) {
  activeTab = name;
  document.getElementById("tab-blk").classList.toggle("hidden", name !== "blk");
  document.getElementById("tab-gen").classList.toggle("hidden", name !== "gen");
  document.getElementById("tab-btn-blk").classList.toggle("active", name === "blk");
  document.getElementById("tab-btn-gen").classList.toggle("active", name === "gen");
}

async function refreshPublic() {
  try {
    const { status, data } = await apiFetch("/api/join-info", { auth: false });
    if (status !== 200) return;
    const hdr = document.getElementById("hdr-state");
    hdr.textContent = data.state || "UNKNOWN";
    hdr.className = "badge " + (data.ready ? "ok" : "warn");
    document.getElementById("pub-state").textContent = data.state || "-";
    document.getElementById("pub-addr").textContent = `${data.connect_ip || "-"}:${data.port || "-"}`;
    document.getElementById("pub-sid").textContent = data.session_id ?? "-";
    document.getElementById("pub-players").textContent = `${data.active_players ?? 0} / ${data.max_players ?? "-"}`;
    document.getElementById("pub-mission").textContent = data.mission || "(无)";
    document.getElementById("pub-key").textContent = data.requires_key ? "需要密码" : "开放";
    document.getElementById("pub-ver").textContent = data.aces_version || "-";
    document.getElementById("pub-mt").textContent = `${Number(data.mission_time || 0).toFixed(1)}s`;
  } catch (e) {
    document.getElementById("hdr-state").textContent = "离线";
    document.getElementById("hdr-state").className = "badge err";
  }
}

async function loadCatalogs() {
  const [mRes, mapRes, vRes] = await Promise.all([
    apiFetch("/api/missions"),
    apiFetch("/api/maps"),
    apiFetch("/api/vehicles?limit=1"),
  ]);
  if (mRes.status === 200) {
    const sel = document.getElementById("sel-mission");
    sel.innerHTML = (mRes.data.missions || []).map(m =>
      `<option value="${esc(m.ref || m.filename)}">${esc(m.ref || m.filename)} (${esc(m.level || "")})</option>`
    ).join("");
  }
  if (mapRes.status === 200) {
    const sel = document.getElementById("sel-map");
    sel.innerHTML = (mapRes.data.maps || []).map(m =>
      `<option value="${esc(m.id)}">${esc(m.id)} — ${esc(m.level)}</option>`
    ).join("");
  }
  if (vRes.status === 200) {
    const sel = document.getElementById("sel-preset");
    const presets = Object.keys(vRes.data.presets || {});
    sel.innerHTML = presets.map(p => `<option value="${esc(p)}">${esc(p)}</option>`).join("");
  }
  catalogsLoaded = (mRes.status === 200 && mapRes.status === 200 && vRes.status === 200);
}

async function refreshAdmin() {
  const badge = document.getElementById("auth-badge");
  const [stRes, plRes, hRes] = await Promise.all([
    apiFetch("/api/status"),
    apiFetch("/api/players"),
    apiFetch("/api/history?limit=10"),
  ]);
  if (stRes.status === 401) {
    badge.textContent = "需要 Token";
    badge.className = "badge warn";
    return;
  }
  if (stRes.status !== 200) {
    badge.textContent = "HTTP " + stRes.status;
    badge.className = "badge err";
    return;
  }
  badge.textContent = "已授权";
  badge.className = "badge ok";
  if (!catalogsLoaded) await loadCatalogs();

  const am = stRes.data.active_match;
  if (!am) {
    document.getElementById("st-state").textContent = `${stRes.data.state} (空闲)`;
    document.getElementById("st-tickets").textContent = "-";
    document.getElementById("st-conn").textContent = "0 / 0";
    document.getElementById("st-perf").textContent = "-";
    document.getElementById("st-hz").textContent = "-";
    document.getElementById("st-err").textContent = stRes.data.last_error || "0 / 0";
  } else {
    document.getElementById("st-state").textContent = `${stRes.data.state} / mp=${am.mp_state}`;
    document.getElementById("st-tickets").textContent = `${am.team1_tickets} / ${am.team2_tickets}`;
    document.getElementById("st-conn").textContent = `${am.active_connected_clients} / ${am.residual_world_units}`;
    const cpu = am.cpu_core_pct != null ? Number(am.cpu_core_pct).toFixed(1) + "%" : "-";
    const ram = am.private_bytes_mb != null ? Number(am.private_bytes_mb).toFixed(1) + " MB" : "-";
    document.getElementById("st-perf").textContent = `${cpu} / ${ram}`;
    document.getElementById("st-hz").textContent = am.act_scene_hz != null ? Number(am.act_scene_hz).toFixed(1) + " Hz" : "-";
    document.getElementById("st-err").textContent = `${am.exception_count ?? 0} / ${am.kicks_issued ?? 0}`;
  }

  const pb = document.getElementById("players-body");
  const players = (plRes.data && plRes.data.players) || [];
  if (!players.length) {
    pb.innerHTML = '<tr><td colspan="7" class="muted">当前无在线玩家</td></tr>';
  } else {
    pb.innerHTML = players.map(p => `
      <tr>
        <td>${esc(p.pid)}</td>
        <td>${esc(p.uid)}</td>
        <td>${esc(p.nick)}</td>
        <td>${esc(p.army)}</td>
        <td>${esc(p.unit || "-")}</td>
        <td>${esc(p.dm_damaged_parts ?? 0)} / ${esc(p.dm_destroyed_parts ?? 0)} / ${esc(p.dm_total_parts ?? 0)}</td>
        <td><button class="danger sm" onclick="kickPlayer(${Number(p.uid)})">踢出</button></td>
      </tr>
    `).join("");
  }

  const hb = document.getElementById("history-body");
  const hist = (hRes.data && hRes.data.history) || [];
  if (!hist.length) {
    hb.innerHTML = '<tr><td colspan="7" class="muted">暂无历史记录</td></tr>';
  } else {
    hb.innerHTML = hist.map(h => `
      <tr>
        <td>${esc(h.session_id)}</td>
        <td>${esc(h.mission)}</td>
        <td>${esc(h.duration_sec)}</td>
        <td>${esc(h.settled_mission_status)}</td>
        <td>${esc(h.team1_tickets)} / ${esc(h.team2_tickets)}</td>
        <td>${esc(h.exception_count)}</td>
        <td>${esc(h.kicks_issued)} / ${esc(h.disconnect_cleanups)}</td>
      </tr>
    `).join("");
  }
}

async function connectAdmin() {
  sessionStorage.setItem(TOKEN_KEY, getToken());
  catalogsLoaded = false;
  await refreshPublic();
  await refreshAdmin();
}

async function startOrSwitch(action, mode) {
  const endpoint = action === "start" ? "/api/match/start" : "/api/match/switch";
  let body = { wait_ready: true, wait_ready_timeout_sec: 55 };
  if (mode === "blk") {
    body.mission = document.getElementById("sel-mission").value;
    body.exit_on_settle_sec = Number(document.getElementById("blk-exit-settle").value || -1);
  } else {
    body.mission_spec = {
      map_id: document.getElementById("sel-map").value,
      preset: document.getElementById("sel-preset").value,
      slots_per_team: Number(document.getElementById("gen-slots").value || 4),
      time_limit_min: Number(document.getElementById("gen-timelimit").value || 15),
      environment: document.getElementById("gen-env").value,
      weather: document.getElementById("gen-weather").value,
    };
  }
  setMsg(`正在执行 ${endpoint}...`, "");
  const { status, data } = await apiFetch(endpoint, { method: "POST", body });
  if (status === 200) {
    setMsg(`操作成功: state=${data.state} sid=${data.active_match?.session_id ?? "-"}`, "ok");
  } else {
    setMsg(`操作失败 (HTTP ${status}): ${data.error || JSON.stringify(data)}`, "err");
  }
  await refreshPublic();
  await refreshAdmin();
}

async function stopMatch() {
  if (!confirm("确定要优雅停止当前战局？")) return;
  setMsg("正在停止战局...", "");
  const { status, data } = await apiFetch("/api/match/stop", { method: "POST", body: { wait_sec: 12 } });
  if (status === 200) {
    setMsg("战局已停止。", "ok");
  } else {
    setMsg(`停止失败 (HTTP ${status}): ${data.error || JSON.stringify(data)}`, "err");
  }
  await refreshPublic();
  await refreshAdmin();
}

async function kickPlayer(uid) {
  if (!confirm(`确定踢出 UID=${uid} ?`)) return;
  const { status, data } = await apiFetch("/api/players/kick", { method: "POST", body: { uid } });
  if (status === 200) {
    setMsg(`已下发原生断开指令: uid=${uid}`, "ok");
  } else {
    setMsg(`踢出失败 (HTTP ${status}): ${data.error || JSON.stringify(data)}`, "err");
  }
  await refreshAdmin();
}

window.addEventListener("DOMContentLoaded", () => {
  const saved = sessionStorage.getItem(TOKEN_KEY) || "";
  document.getElementById("admin-token").value = saved;
  refreshPublic();
  refreshAdmin();
  setInterval(() => { refreshPublic(); refreshAdmin(); }, 3000);
});
</script>
</body>
</html>
"""
