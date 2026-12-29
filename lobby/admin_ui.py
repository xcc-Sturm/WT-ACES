"""Zero-dependency single-page Web Admin UI for wt-aces-server Lobby Server."""
from __future__ import annotations

LOBBY_ADMIN_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>WT ACES Server — 大厅管理台</title>
<style>
  :root {
    --bg: #0f1419;
    --panel: #171f27;
    --panel-alt: #1e2832;
    --border: #2c3946;
    --text: #e6edf3;
    --muted: #8b9bb0;
    --accent: #3b82f6;
    --accent-hover: #2563eb;
    --ok: #22c55e;
    --warn: #f59e0b;
    --danger: #ef4444;
    --danger-hover: #dc2626;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.45;
    font-size: 14px;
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
    position: sticky;
    top: 0;
    z-index: 10;
  }
  .brand { display: flex; align-items: center; gap: 10px; font-weight: 600; font-size: 16px; }
  .badges { display: flex; flex-wrap: wrap; gap: 6px; }
  .badge {
    padding: 3px 8px;
    border-radius: 999px;
    background: var(--panel-alt);
    border: 1px solid var(--border);
    color: var(--muted);
    font-size: 12px;
  }
  .badge.ok { color: var(--ok); border-color: rgba(34,197,94,.4); }
  .badge.warn { color: var(--warn); border-color: rgba(245,158,11,.4); }
  .badge.danger { color: var(--danger); border-color: rgba(239,68,68,.4); }
  .controls { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  input, button {
    font: inherit;
    color: var(--text);
    background: var(--panel-alt);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 6px 10px;
  }
  input:focus { outline: none; border-color: var(--accent); }
  button { cursor: pointer; background: var(--accent); border-color: var(--accent); font-weight: 500; }
  button:hover { background: var(--accent-hover); }
  button.secondary { background: var(--panel-alt); border-color: var(--border); color: var(--text); }
  button.secondary:hover { border-color: var(--muted); }
  button.danger { background: var(--danger); border-color: var(--danger); }
  button.danger:hover { background: var(--danger-hover); }
  button.sm { padding: 3px 8px; font-size: 12px; }
  main { max-width: 1320px; margin: 0 auto; padding: 18px 20px 40px; display: flex; flex-direction: column; gap: 16px; }
  .toast {
    display: none;
    padding: 10px 14px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--panel);
  }
  .toast.show { display: block; }
  .toast.ok { border-color: rgba(34,197,94,.5); color: var(--ok); }
  .toast.err { border-color: rgba(239,68,68,.5); color: var(--danger); }
  .cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; }
  .card {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px 16px;
  }
  .card .label { color: var(--muted); font-size: 12px; margin-bottom: 4px; }
  .card .val { font-size: 22px; font-weight: 600; }
  .card .sub { color: var(--muted); font-size: 12px; margin-top: 4px; word-break: break-all; }
  section {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 10px;
    overflow: hidden;
  }
  .sec-head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding: 12px 16px;
    border-bottom: 1px solid var(--border);
    background: var(--panel-alt);
  }
  .sec-head h2 { margin: 0; font-size: 15px; font-weight: 600; }
  .sec-body { padding: 14px 16px; overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; min-width: 600px; }
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); }
  th { color: var(--muted); font-weight: 500; font-size: 12px; }
  tr:last-child td { border-bottom: none; }
  .mono { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 12.5px; }
  .empty { color: var(--muted); padding: 12px 0; }
  .form-row { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; align-items: center; }
  .form-row input { min-width: 150px; }
  .room-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 12px; }
  .room-card {
    background: var(--panel-alt);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 12px;
  }
  .room-title { font-weight: 600; display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 6px; }
  .room-meta { color: var(--muted); font-size: 12px; margin-bottom: 8px; }
  .member-pill {
    display: inline-block;
    padding: 2px 7px;
    margin: 2px 4px 2px 0;
    border-radius: 5px;
    background: var(--panel);
    border: 1px solid var(--border);
    font-size: 12px;
  }
  #auth-box { display: none; gap: 6px; align-items: center; }
  #auth-box.visible { display: flex; }
  label.toggle { display: inline-flex; align-items: center; gap: 5px; color: var(--muted); font-size: 13px; cursor: pointer; }
  .hidden { display: none !important; }
</style>
</head>
<body>
<header>
  <div class="brand">
    <span>WT ACES Server — 大厅管理台</span>
    <span class="badges" id="port-badges">
      <span class="badge">加载中…</span>
    </span>
  </div>
  <div class="controls">
    <div id="auth-box">
      <input id="token-input" type="password" placeholder="Admin Token" autocomplete="off">
      <button class="secondary sm" id="btn-save-token">保存令牌</button>
    </div>
    <label class="toggle"><input type="checkbox" id="auto-refresh" checked> 3s 自动刷新</label>
    <button class="secondary sm" id="btn-refresh">立即刷新</button>
  </div>
</header>

<main>
  <div id="toast" class="toast"></div>
  <div id="auth-banner" class="toast err">需要有效的 Admin Token 才能访问管理接口。请在右上角输入并点击“保存令牌”。</div>

  <div class="cards">
    <div class="card">
      <div class="label">注册账号总数</div>
      <div class="val" id="stat-accounts">-</div>
      <div class="sub" id="stat-mgate">mgate 在线: -</div>
    </div>
    <div class="card">
      <div class="label">自定义房间数</div>
      <div class="val" id="stat-rooms">-</div>
      <div class="sub" id="stat-char">Char 请求: -</div>
    </div>
    <div class="card">
      <div class="label">战斗 Host 状态</div>
      <div class="val" id="stat-battle-state">-</div>
      <div class="sub" id="stat-battle-net">Bind/Adv: -</div>
    </div>
    <div class="card">
      <div class="label">活跃对局指标</div>
      <div class="val" id="stat-battle-time">-</div>
      <div class="sub" id="stat-battle-meta">票数/人数/异常: -</div>
    </div>
  </div>

  <section>
    <div class="sec-head">
      <h2>活跃战局与在线玩家</h2>
      <div class="controls">
        <button class="sm" id="btn-settle-1">蓝方胜结算 (1)</button>
        <button class="sm" id="btn-settle-2">红方胜结算 (2)</button>
        <button class="danger sm" id="btn-stop-battle">强停战斗 Host</button>
      </div>
    </div>
    <div class="sec-body">
      <div id="battle-summary" class="empty">当前无活跃战斗 Host。</div>
      <table id="battle-players-table" class="hidden">
        <thead>
          <tr><th>PID</th><th>UID</th><th>昵称</th><th>阵营</th><th>载具</th><th>出车</th><th>开火</th><th>操作</th></tr>
        </thead>
        <tbody id="battle-players-body"></tbody>
      </table>
    </div>
  </section>

  <section>
    <div class="sec-head">
      <h2>自定义房间列表</h2>
      <span class="badge" id="rooms-count-badge">0 个房间</span>
    </div>
    <div class="sec-body">
      <div id="rooms-container" class="empty">暂无活跃房间。</div>
    </div>
  </section>

  <section>
    <div class="sec-head">
      <h2>账号管理</h2>
    </div>
    <div class="sec-body">
      <form id="create-account-form" class="form-row">
        <input id="new-login" type="text" placeholder="登录邮箱/账号 (login)" required>
        <input id="new-password" type="password" placeholder="密码 (≥4位)" required>
        <input id="new-nick" type="text" placeholder="昵称 (可选)">
        <button type="submit" class="sm">创建账号</button>
      </form>
      <table>
        <thead>
          <tr><th>UID</th><th>Login</th><th>昵称</th><th>银狮 (SL)</th><th>金鹰 (GE)</th><th>战绩 (胜/负/总)</th><th>研发点 (RP)</th><th>操作</th></tr>
        </thead>
        <tbody id="accounts-body">
          <tr><td colspan="8" class="empty">加载中…</td></tr>
        </tbody>
      </table>
    </div>
  </section>

  <section>
    <div class="sec-head">
      <h2>历史战绩（最近 30 局）</h2>
    </div>
    <div class="sec-body">
      <table>
        <thead>
          <tr><th>Session ID</th><th>地图</th><th>胜方</th><th>时长 (s)</th><th>参战人数</th><th>结束时间</th></tr>
        </thead>
        <tbody id="matches-body">
          <tr><td colspan="6" class="empty">暂无历史战局。</td></tr>
        </tbody>
      </table>
    </div>
  </section>
</main>

<script>
(() => {
  const TOKEN_KEY = "wt_lobby_admin_token";
  let authRequired = false;
  let timerId = null;

  const $ = (id) => document.getElementById(id);

  function getToken() {
    try { return sessionStorage.getItem(TOKEN_KEY) || ""; } catch (_) { return ""; }
  }
  function setToken(v) {
    try {
      if (v) sessionStorage.setItem(TOKEN_KEY, v);
      else sessionStorage.removeItem(TOKEN_KEY);
    } catch (_) {}
  }

  function showToast(msg, isErr = false) {
    const el = $("toast");
    el.textContent = msg;
    el.className = "toast show " + (isErr ? "err" : "ok");
    clearTimeout(el._t);
    el._t = setTimeout(() => { el.className = "toast"; }, 4000);
  }

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
    ));
  }

  async function api(path, opts = {}) {
    const headers = Object.assign({}, opts.headers || {});
    const tok = getToken();
    if (tok) headers["Authorization"] = "Bearer " + tok;
    if (opts.body && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
    const resp = await fetch(path, { method: opts.method || "GET", headers, body: opts.body });
    const data = await resp.json().catch(() => ({ ok: false, error: "HTTP " + resp.status }));
    if (resp.status === 401) {
      $("auth-box").classList.add("visible");
      $("auth-banner").classList.add("show");
      throw new Error("UNAUTHORIZED");
    }
    $("auth-banner").classList.remove("show");
    if (!resp.ok || data.ok === false) {
      throw new Error(data.error || ("HTTP " + resp.status));
    }
    return data;
  }

  function renderPorts(lobby) {
    const badges = [
      `<span class="badge ok">HTTPS :${esc(lobby.https_port)}</span>`,
      `<span class="badge ok">PubCfg :${esc(lobby.pubcfg_port)}</span>`,
      `<span class="badge ok">mgate :${esc(lobby.mgate_port)}</span>`,
    ];
    if (lobby.battle_port) {
      badges.push(`<span class="badge ${lobby.battle_bridge_enabled ? "ok" : "warn"}">UDP :${esc(lobby.battle_port)}</span>`);
    }
    if (authRequired) {
      badges.push(`<span class="badge ok">鉴权已启用</span>`);
    } else {
      badges.push(`<span class="badge warn">无鉴权模式</span>`);
    }
    $("port-badges").innerHTML = badges.join("");
  }

  function renderBattle(b) {
    if (!b || !b.enabled) {
      $("stat-battle-state").textContent = "已禁用";
      $("stat-battle-net").textContent = "Battle Bridge OFF";
      $("stat-battle-time").textContent = "-";
      $("stat-battle-meta").textContent = "-";
      $("battle-summary").textContent = "Battle Bridge 未启用。";
      $("battle-players-table").classList.add("hidden");
      return;
    }
    const state = b.manager_state || "IDLE";
    $("stat-battle-state").textContent = state;
    $("stat-battle-net").textContent = `${b.battle_bind_ip}:${b.battle_port} → ${b.battle_advertise_ip}:${b.battle_port}`;
    const mt = typeof b.mission_time === "number" ? b.mission_time.toFixed(1) + "s" : "-";
    $("stat-battle-time").textContent = b.session_id ? `${mt}` : "空闲";
    const t1 = b.team1_tickets ?? "-";
    const t2 = b.team2_tickets ?? "-";
    $("stat-battle-meta").textContent = `票数 ${t1}/${t2} | 在线 ${b.active_connected_clients ?? 0} | 异常 ${b.exception_count ?? 0}`;

    if (b.session_id) {
      $("battle-summary").textContent = `Session #${b.session_id} · 房间 #${b.active_room_id ?? "-"} · 地图 ${b.mission || "-"} · Host PID ${b.host_pid ?? "-"} · mp_state=${b.mp_state ?? -1} · 残留=${b.residual_world_units ?? 0}`;
    } else {
      $("battle-summary").textContent = "当前无活跃战斗 Host。";
    }

    const players = Array.isArray(b.players) ? b.players : [];
    const tbl = $("battle-players-table");
    const tbody = $("battle-players-body");
    if (!players.length) {
      tbl.classList.add("hidden");
      tbody.innerHTML = "";
      return;
    }
    tbl.classList.remove("hidden");
    tbody.innerHTML = players.map((p) => `
      <tr>
        <td class="mono">${esc(p.pid)}</td>
        <td class="mono">${esc(p.uid)}</td>
        <td>${esc(p.nick || "-")}</td>
        <td>${esc(p.army ?? p.team ?? "-")}</td>
        <td class="mono">${esc(p.unit || "-")}</td>
        <td>${esc(p.spawns ?? 0)}</td>
        <td>${esc(p.shots_fired ?? 0)}</td>
        <td><button class="danger sm" data-kick-uid="${esc(p.uid)}" data-kick-pid="${esc(p.pid)}">踢出</button></td>
      </tr>
    `).join("");
  }

  function renderRooms(rooms) {
    $("stat-rooms").textContent = String(rooms.length);
    $("rooms-count-badge").textContent = `${rooms.length} 个房间`;
    const box = $("rooms-container");
    if (!rooms.length) {
      box.className = "empty";
      box.textContent = "暂无活跃房间。";
      return;
    }
    box.className = "room-grid";
    box.innerHTML = rooms.map((r) => {
      const members = (r.members || []).map((m) =>
        `<span class="member-pill">${esc(m.name)} (${esc(m.is_host ? "Host" : ("T" + m.team))}${m.ready ? " ✓" : ""})</span>`
      ).join("") || `<span class="empty">无成员</span>`;
      return `
        <div class="room-card">
          <div class="room-title">
            <span>#${esc(r.room_id)} ${esc(r.title)}</span>
            <span class="badge ${r.has_session ? "ok" : ""}">${r.has_session ? "战斗中" : "大厅中"}</span>
          </div>
          <div class="room-meta">地图: ${esc(r.map || "-")} · 真人: ${esc(r.human_count)} / ${esc(r.size)}</div>
          <div>${members}</div>
        </div>`;
    }).join("");
  }

  function renderAccounts(accounts) {
    $("stat-accounts").textContent = String(accounts.length);
    const tbody = $("accounts-body");
    if (!accounts.length) {
      tbody.innerHTML = `<tr><td colspan="8" class="empty">暂无账号。</td></tr>`;
      return;
    }
    tbody.innerHTML = accounts.map((a) => `
      <tr>
        <td class="mono">${esc(a.user_id)}</td>
        <td class="mono">${esc(a.login)}</td>
        <td>${esc(a.nick)}</td>
        <td class="mono">${esc(a.silver_lions)}</td>
        <td class="mono">${esc(a.golden_eagles)}</td>
        <td class="mono">${esc(a.battles_won ?? 0)}/${esc(a.battles_lost ?? 0)}/${esc(a.battles_played ?? 0)}</td>
        <td class="mono">${esc(a.research_points ?? 0)}</td>
        <td><button class="secondary sm" data-rename-uid="${esc(a.user_id)}" data-rename-nick="${esc(a.nick)}">改名</button></td>
      </tr>
    `).join("");
  }

  function renderMatches(matches) {
    const tbody = $("matches-body");
    if (!matches.length) {
      tbody.innerHTML = `<tr><td colspan="6" class="empty">暂无历史战局。</td></tr>`;
      return;
    }
    tbody.innerHTML = matches.map((m) => `
      <tr>
        <td class="mono">${esc(m.session_id)}</td>
        <td class="mono">${esc(m.map_id || m.mission || "-")}</td>
        <td>${m.winner_team === 1 ? "蓝方 (1)" : (m.winner_team === 2 ? "红方 (2)" : "平/未知")}</td>
        <td class="mono">${esc(Number(m.duration_sec || 0).toFixed(1))}</td>
        <td>${esc((m.players || []).length)}</td>
        <td class="mono">${esc(m.ended_at || "-")}</td>
      </tr>
    `).join("");
  }

  async function refreshAll() {
    try {
      const [lobby, battle, roomsRes, accRes, matchRes] = await Promise.all([
        api("/api/lobby-status"),
        api("/api/battle-status"),
        api("/api/rooms"),
        api("/api/accounts"),
        api("/api/matches?limit=30"),
      ]);
      lobby.battle_port = battle.battle_port;
      lobby.battle_bridge_enabled = !!battle.enabled;
      renderPorts(lobby);
      $("stat-mgate").textContent = `mgate 登录: ${lobby.mgate_logins ?? 0} · 活跃连接: ${lobby.active_mgate_sessions ?? 0}`;
      $("stat-char").textContent = `Char 请求: ${lobby.char_total_hits ?? 0} · 结算: ${lobby.settlements_recorded ?? 0}`;
      renderBattle(battle);
      renderRooms(roomsRes.rooms || []);
      renderAccounts(accRes.accounts || []);
      renderMatches(matchRes.matches || []);
    } catch (err) {
      if (err.message !== "UNAUTHORIZED") {
        showToast("刷新失败: " + err.message, true);
      }
    }
  }

  async function init() {
    $("token-input").value = getToken();
    try {
      const info = await fetch("/api/admin/auth-info").then((r) => r.json());
      authRequired = !!info.auth_required;
      if (authRequired) $("auth-box").classList.add("visible");
    } catch (_) {}
    await refreshAll();
    timerId = setInterval(() => {
      if ($("auto-refresh").checked) refreshAll();
    }, 3000);
  }

  $("btn-save-token").addEventListener("click", () => {
    setToken($("token-input").value.trim());
    showToast("令牌已保存到当前标签页会话。");
    refreshAll();
  });
  $("btn-refresh").addEventListener("click", refreshAll);

  $("btn-settle-1").addEventListener("click", async () => {
    if (!confirm("确认以【蓝方胜 (team=1)】结算当前活跃对局？")) return;
    try {
      await api("/api/battle/settle", { method: "POST", body: JSON.stringify({ winner_team: 1 }) });
      showToast("已下发蓝方胜结算指令。");
      refreshAll();
    } catch (err) { showToast("结算失败: " + err.message, true); }
  });

  $("btn-settle-2").addEventListener("click", async () => {
    if (!confirm("确认以【红方胜 (team=2)】结算当前活跃对局？")) return;
    try {
      await api("/api/battle/settle", { method: "POST", body: JSON.stringify({ winner_team: 2 }) });
      showToast("已下发红方胜结算指令。");
      refreshAll();
    } catch (err) { showToast("结算失败: " + err.message, true); }
  });

  $("btn-stop-battle").addEventListener("click", async () => {
    if (!confirm("确认强制停止当前活跃战斗 Host？")) return;
    try {
      await api("/api/battle/stop", { method: "POST", body: "{}" });
      showToast("已发送战斗 Host 停止指令。");
      refreshAll();
    } catch (err) { showToast("停止失败: " + err.message, true); }
  });

  $("battle-players-body").addEventListener("click", async (ev) => {
    const btn = ev.target.closest("button[data-kick-uid]");
    if (!btn) return;
    const uid = Number(btn.getAttribute("data-kick-uid"));
    const pid = Number(btn.getAttribute("data-kick-pid"));
    if (!confirm(`确认踢出玩家 PID=${pid} (UID=${uid})？`)) return;
    try {
      await api("/api/battle/kick", { method: "POST", body: JSON.stringify({ uid, pid }) });
      showToast(`已踢出玩家 UID=${uid}。`);
      refreshAll();
    } catch (err) { showToast("踢出失败: " + err.message, true); }
  });

  $("create-account-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const login = $("new-login").value.trim();
    const password = $("new-password").value;
    const nick = $("new-nick").value.trim();
    try {
      const payload = { login, password };
      if (nick) payload.nick = nick;
      await api("/api/accounts/register", { method: "POST", body: JSON.stringify(payload) });
      $("new-login").value = "";
      $("new-password").value = "";
      $("new-nick").value = "";
      showToast("账号创建成功。");
      refreshAll();
    } catch (err) { showToast("创建失败: " + err.message, true); }
  });

  $("accounts-body").addEventListener("click", async (ev) => {
    const btn = ev.target.closest("button[data-rename-uid]");
    if (!btn) return;
    const uid = btn.getAttribute("data-rename-uid");
    const oldNick = btn.getAttribute("data-rename-nick") || "";
    const newNick = prompt(`请输入 UID=${uid} 的新昵称（2~24 字符）：`, oldNick);
    if (!newNick || newNick.trim() === oldNick) return;
    try {
      await api(`/api/accounts/${uid}/nick`, { method: "POST", body: JSON.stringify({ nick: newNick.trim() }) });
      showToast(`UID=${uid} 昵称已更新为 ${newNick.trim()}。`);
      refreshAll();
    } catch (err) { showToast("改名失败: " + err.message, true); }
  });

  init();
})();
</script>
</body>
</html>
"""
