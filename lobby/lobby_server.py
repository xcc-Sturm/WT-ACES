"""Unified single-process 2.61 Lobby / Meta-Server for wt-aces-server (Phase D1+D2).

Runs three coordinated listeners without binding UDP 20010 directly (managed by
LobbyBattleBridge -> native headless Dagor battle Host):
  1. HTTPS Auth + Char listener (default 0.0.0.0:443)
  2. HTTP PublicConfig + Account/Battle Status API listener (default 0.0.0.0:43173)
  3. TCP mgate encrypted RPC gateway (default 0.0.0.0:7853)
"""
from __future__ import annotations

import argparse
import datetime as dt
import hmac
import html
import ipaddress
import json
import os
import re
import signal
import socket
import ssl
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lobby.account_store import AccountStore, AuthError
from lobby.admin_ui import LOBBY_ADMIN_HTML
from lobby.battle_bridge import LobbyBattleBridge
from lobby.econ_packet import build_player_econ_packet
from lobby.gateway.login import extract_session_key, parse_login_json
from lobby.gateway.rooms import RoomRegistry
from lobby.gateway.rpc import RpcState, dispatch_rpc, make_notification, make_online_info_notification
from lobby.gateway.stream import (
    ENCRYPTED_HEADER,
    LOGIN_HEADER,
    MAX_FRAME,
    PREFIX_EVENT,
    PREFIX_RESPONSE,
    EncryptedFrame,
    decode_rpc_message,
    decrypt_encrypted_frame,
    encode_rpc_message,
    encrypt_payload_frame,
    parse_login_frame,
)

LOBBY_DIR = Path(__file__).resolve().parent
DEFAULT_DATA_DIR = LOBBY_DIR / "data"
DEFAULT_CERTS_DIR = DEFAULT_DATA_DIR / "certs"
DEFAULT_CHAR_DIR = DEFAULT_DATA_DIR / "char-261"
DEFAULT_NETWORK_BLK = DEFAULT_DATA_DIR / "official-production-network.blk"
DEFAULT_RSA_PRIV = DEFAULT_CERTS_DIR / "test-rsa-private.pem"
HEARTBEAT_INTERVAL = 5.0

CERT_HOSTS = [
    "login.gaijin.net",
    "auth.gaijinent.com",
    "auth-fallback.gaijinent.com",
    "api.gaijinent.com",
    "public-configs.warthunder.com",
    "public-configs-warthunder-gcore.cdn.gaijin.net",
    "char-lw-nl-005-2.warthunder.com",
    "char-lw-nl-005-3.warthunder.com",
    "char-lw-nl-005-4.warthunder.com",
    "char-lw-nl-005-5.warthunder.com",
    "inventory-proxy-01.gaijin.net",
    "inventory-proxy-02.gaijin.net",
    "ugcinfo-proxy-01.gaijin.net",
    "ugcinfo-proxy-02.gaijin.net",
    "client-logs.gaijin.net",
    "newsfeed.gap.gaijin.net",
    "*.gap.gaijin.net",
    "*.warthunder.com",
    "*.gaijin.net",
    "*.gaijinent.com",
    "*.cdn.gaijin.net",
]

_CREWS_PATH_RE = re.compile(r"^/api/accounts/(\d+)/crews$")
_ACC_MATCHES_PATH_RE = re.compile(r"^/api/accounts/(\d+)/matches$")
_NICK_PATH_RE = re.compile(r"^/api/accounts/(\d+)/nick$")


def _render_rename_page_html(
    *,
    accounts: list[dict[str, Any]],
    selected_uid: int | None,
    short_token: str = "",
    message: str = "",
    error: str = "",
) -> bytes:
    selected_acc = next(
        (a for a in accounts if selected_uid is not None and int(a["user_id"]) == int(selected_uid)),
        accounts[0] if accounts else None,
    )
    eff_uid = int(selected_acc["user_id"]) if selected_acc is not None else 0
    cur_nick = str(selected_acc["nick"]) if selected_acc is not None else ""
    cur_login = str(selected_acc["login"]) if selected_acc is not None else ""

    banner_html = ""
    if message:
        banner_html += f'<div class="msg ok">{html.escape(message)}</div>'
    if error:
        banner_html += f'<div class="msg err">{html.escape(error)}</div>'

    if short_token and selected_acc is not None:
        account_field = (
            f'<input type="hidden" name="uid" value="{eff_uid}">'
            f'<input type="hidden" name="short_token" value="{html.escape(short_token, quote=True)}">'
            f'<div class="kv"><span>当前账号</span><b>{html.escape(cur_login)} (UID: {eff_uid})</b></div>'
            f'<div class="kv"><span>当前昵称</span><b>{html.escape(cur_nick)}</b></div>'
        )
    elif len(accounts) > 1:
        opts = []
        for a in accounts:
            uid_i = int(a["user_id"])
            sel = " selected" if uid_i == eff_uid else ""
            opts.append(
                f'<option value="{uid_i}"{sel}>{html.escape(str(a["nick"]))} '
                f'({html.escape(str(a["login"]))} / {uid_i})</option>'
            )
        account_field = (
            '<label for="uid">选择账号</label>'
            f'<select id="uid" name="uid">{"".join(opts)}</select>'
            f'<div class="kv"><span>当前昵称</span><b>{html.escape(cur_nick)}</b></div>'
        )
    elif selected_acc is not None:
        account_field = (
            f'<input type="hidden" name="uid" value="{eff_uid}">'
            f'<div class="kv"><span>当前账号</span><b>{html.escape(cur_login)} (UID: {eff_uid})</b></div>'
            f'<div class="kv"><span>当前昵称</span><b>{html.escape(cur_nick)}</b></div>'
        )
    else:
        account_field = '<div class="msg err">当前没有可修改的账号，请先登录游戏客户端。</div>'

    page = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>War Thunder 本地服 - 修改昵称</title>
<style>
  :root {{ color-scheme: dark; }}
  body {{ margin:0; font-family:"Microsoft YaHei","Segoe UI",sans-serif; background:#14181f; color:#e6edf3; display:flex; min-height:100vh; align-items:center; justify-content:center; padding:24px; }}
  .card {{ width:100%; max-width:440px; background:#1c222b; border:1px solid #2d3643; border-radius:12px; padding:24px 26px; box-shadow:0 12px 32px rgba(0,0,0,.45); }}
  h1 {{ margin:0 0 6px; font-size:20px; font-weight:600; }}
  .sub {{ margin:0 0 18px; color:#9aa4b2; font-size:13px; }}
  .kv {{ display:flex; justify-content:space-between; gap:12px; background:#14181f; border:1px solid #2a323e; border-radius:8px; padding:10px 12px; margin-bottom:10px; font-size:13px; }}
  .kv span {{ color:#9aa4b2; }}
  label {{ display:block; margin:14px 0 6px; font-size:13px; color:#c8d1dc; }}
  input[type=text], select {{ width:100%; box-sizing:border-box; padding:10px 12px; border-radius:8px; border:1px solid #354152; background:#10141a; color:#fff; font-size:14px; outline:none; }}
  input[type=text]:focus, select:focus {{ border-color:#4f9cf9; }}
  button {{ width:100%; margin-top:16px; padding:11px; border:0; border-radius:8px; background:#2f81f7; color:#fff; font-size:14px; font-weight:600; cursor:pointer; }}
  button:hover {{ background:#4493f8; }}
  .msg {{ padding:10px 12px; border-radius:8px; font-size:13px; margin-bottom:14px; line-height:1.5; }}
  .msg.ok {{ background:rgba(46,160,67,.16); border:1px solid rgba(46,160,67,.5); color:#7ee787; }}
  .msg.err {{ background:rgba(248,81,73,.15); border:1px solid rgba(248,81,73,.5); color:#ffa198; }}
  .hint {{ margin-top:14px; font-size:12px; color:#8b949e; line-height:1.55; }}
</style>
</head>
<body>
  <div class="card">
    <h1>修改游戏昵称</h1>
    <p class="sub">War Thunder 本地大厅账号设置（实时写入 SQLite）</p>
    {banner_html}
    <form method="post" action="/account/rename">
      {account_field}
      <label for="new_nick">新昵称（2–24 个字符，支持中英文）</label>
      <input id="new_nick" name="new_nick" type="text" maxlength="24" minlength="2" required value="{html.escape(cur_nick, quote=True)}" placeholder="请输入新昵称">
      <button type="submit">保存新昵称</button>
    </form>
    <p class="hint">保存后，新创建房间及对局会直接使用新昵称；车库左上角显示如需立即刷新，请重新登录客户端。</p>
  </div>
</body>
</html>"""
    return page.encode("utf-8")


def _handle_rename_web(
    handler: BaseHTTPRequestHandler,
    method: str,
    parsed_query: str,
    body: bytes,
    account_store: AccountStore,
    on_nick_changed: Callable[[int, str], None] | None,
) -> None:
    qs = parse_qs(parsed_query)
    form = parse_qs(body.decode("utf-8", "replace")) if (method == "POST" and body) else {}
    stoken = (form.get("short_token") or qs.get("short_token") or [""])[0].strip()
    uid_from_tok = account_store.resolve_short_token(stoken) if stoken else None
    raw_uid = (form.get("uid") or qs.get("uid") or [""])[0].strip()
    selected_uid: int | None = uid_from_tok
    if selected_uid is None and raw_uid.isdigit():
        selected_uid = int(raw_uid)

    message = ""
    error = ""
    if method == "POST":
        new_nick = (form.get("new_nick") or [""])[0].strip()
        if selected_uid is None:
            error = "未能识别目标账号，请刷新页面重试。"
        else:
            try:
                updated = account_store.rename_account(selected_uid, new_nick)
                if on_nick_changed is not None:
                    try:
                        on_nick_changed(selected_uid, str(updated["nick"]))
                    except Exception:
                        pass
                message = (
                    f"昵称已修改为 {updated['nick']}。"
                    "房间与对局内昵称已更新；如需刷新车库左上角显示，请重新登录客户端。"
                )
            except AuthError as exc:
                error = exc.message
            except KeyError:
                error = f"账号 {selected_uid} 不存在。"
            except Exception as exc:
                error = f"修改失败：{exc}"

    accounts = account_store.list_accounts()
    if selected_uid is None and accounts:
        selected_uid = int(accounts[0]["user_id"])
    html_bytes = _render_rename_page_html(
        accounts=accounts,
        selected_uid=selected_uid,
        short_token=stoken if uid_from_tok is not None else "",
        message=message,
        error=error,
    )
    handler.send_response(200)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(html_bytes)))
    handler.end_headers()
    handler.wfile.write(html_bytes)


def _write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def ensure_tls_certs(cert_dir: Path, lan_ip: str = "") -> tuple[Path, Path, Path]:
    cert_dir.mkdir(parents=True, exist_ok=True)
    ca_key_path = cert_dir / "ca-key.pem"
    ca_cert_path = cert_dir / "ca.pem"
    server_key_path = cert_dir / "server-key.pem"
    server_cert_path = cert_dir / "server.pem"
    if all(p.exists() for p in (ca_key_path, ca_cert_path, server_key_path, server_cert_path)):
        return ca_cert_path, server_cert_path, server_key_path

    now = dt.datetime.now(dt.timezone.utc)
    if ca_key_path.exists() and ca_cert_path.exists():
        ca_key = serialization.load_pem_private_key(ca_key_path.read_bytes(), password=None)
        ca_cert = x509.load_pem_x509_certificate(ca_cert_path.read_bytes())
        ca_name = ca_cert.subject
    else:
        ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "WT Local Test CA")])
        ca_cert = (
            x509.CertificateBuilder()
            .subject_name(ca_name)
            .issuer_name(ca_name)
            .public_key(ca_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(ca_key, hashes.SHA256())
        )
        _write_bytes(
            ca_key_path,
            ca_key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ),
        )
        _write_bytes(ca_cert_path, ca_cert.public_bytes(serialization.Encoding.PEM))

    server_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    san_items: list[x509.GeneralName] = [x509.DNSName(h) for h in CERT_HOSTS]
    san_items.append(x509.IPAddress(ipaddress.ip_address("127.0.0.1")))
    if lan_ip and lan_ip != "127.0.0.1":
        try:
            san_items.append(x509.IPAddress(ipaddress.ip_address(lan_ip)))
        except ValueError:
            pass
    server_cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "login.gaijin.net")]))
        .issuer_name(ca_name)
        .public_key(server_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=825))
        .add_extension(x509.SubjectAlternativeName(san_items), critical=False)
        .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    _write_bytes(
        server_key_path,
        server_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
    )
    _write_bytes(server_cert_path, server_cert.public_bytes(serialization.Encoding.PEM))
    return ca_cert_path, server_cert_path, server_key_path


def ensure_rsa_keypair(rsa_private_path: Path) -> tuple[Path, Path, Path]:
    rsa_private_path.parent.mkdir(parents=True, exist_ok=True)
    stem = rsa_private_path.stem
    pub_stem = stem.replace("private", "public") if "private" in stem else f"{stem}-public"
    pub_pem_path = rsa_private_path.parent / f"{pub_stem}.pem"
    pub_der_path = rsa_private_path.parent / f"{pub_stem}.der"

    if rsa_private_path.exists():
        generated_new = False
        rsa_key = serialization.load_pem_private_key(rsa_private_path.read_bytes(), password=None)
    else:
        generated_new = True
        rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _write_bytes(
            rsa_private_path,
            rsa_key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ),
        )

    pub_key = rsa_key.public_key()
    if generated_new or not pub_pem_path.exists():
        _write_bytes(
            pub_pem_path,
            pub_key.public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            ),
        )
    if generated_new or not pub_der_path.exists():
        _write_bytes(
            pub_der_path,
            pub_key.public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            ),
        )
    return rsa_private_path, pub_pem_path, pub_der_path


class LobbyMetrics:
    def __init__(
        self,
        runtime_dir: Path,
        rooms: RoomRegistry,
        account_store: AccountStore,
        battle_bridge: LobbyBattleBridge | None,
    ) -> None:
        self.runtime_dir = runtime_dir
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.rooms = rooms
        self.account_store = account_store
        self.battle_bridge = battle_bridge
        self.lock = threading.Lock()
        self.log_lock = threading.Lock()
        self.started_ts = time.strftime("%Y-%m-%dT%H:%M:%S")
        self.pubcfg_hits = 0
        self.login_ok_count = 0
        self.login_fail_count = 0
        self.char_total_hits = 0
        self.char_actions: dict[str, int] = {}
        self.general_blk_saves = 0
        self.crew_mutations = 0
        self.battle_launches = 0
        self.battle_launch_failures = 0
        self.settlements_recorded = 0
        self.mgate_accepts = 0
        self.mgate_logins = 0
        self.mgate_rpc_counts: dict[str, int] = {}
        self.active_mgate_sessions = 0
        self.auth_log_path = self.runtime_dir / "auth-requests.jsonl"
        self.pubcfg_log_path = self.runtime_dir / "pubcfg-requests.jsonl"
        self.mgate_log_path = self.runtime_dir / "mgate.log"

    def append_jsonl(self, path: Path, record: dict[str, Any]) -> None:
        line = json.dumps(record, ensure_ascii=False) + "\n"
        with self.log_lock:
            with path.open("a", encoding="utf-8") as fh:
                fh.write(line)

    def log_mgate(self, msg: str) -> None:
        line = f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {msg}\n"
        with self.log_lock:
            with self.mgate_log_path.open("a", encoding="utf-8") as fh:
                fh.write(line)

    def inc_pubcfg(self) -> None:
        with self.lock:
            self.pubcfg_hits += 1

    def inc_login(self) -> None:
        with self.lock:
            self.login_ok_count += 1

    def inc_login_fail(self) -> None:
        with self.lock:
            self.login_fail_count += 1

    def inc_char(self, action: str) -> None:
        key = action or "(empty)"
        with self.lock:
            self.char_total_hits += 1
            self.char_actions[key] = self.char_actions.get(key, 0) + 1

    def inc_general_save(self) -> None:
        with self.lock:
            self.general_blk_saves += 1

    def inc_crew_mutation(self) -> None:
        with self.lock:
            self.crew_mutations += 1

    def inc_battle_launch(self, ok: bool) -> None:
        with self.lock:
            if ok:
                self.battle_launches += 1
            else:
                self.battle_launch_failures += 1

    def inc_settlement(self) -> None:
        with self.lock:
            self.settlements_recorded += 1

    def inc_mgate_accept(self) -> None:
        with self.lock:
            self.mgate_accepts += 1

    def inc_mgate_login(self) -> None:
        with self.lock:
            self.mgate_logins += 1

    def inc_mgate_rpc(self, name: str) -> None:
        key = name or "(unknown)"
        with self.lock:
            self.mgate_rpc_counts[key] = self.mgate_rpc_counts.get(key, 0) + 1

    def set_active_sessions(self, count: int) -> None:
        with self.lock:
            self.active_mgate_sessions = count

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            snap: dict[str, Any] = {
                "ok": True,
                "started_ts": self.started_ts,
                "pubcfg_hits": self.pubcfg_hits,
                "login_ok_count": self.login_ok_count,
                "login_fail_count": self.login_fail_count,
                "accounts_count": self.account_store.accounts_count(),
                "char_total_hits": self.char_total_hits,
                "char_actions": dict(self.char_actions),
                "general_blk_saves": self.general_blk_saves,
                "crew_mutations": self.crew_mutations,
                "battle_launches": self.battle_launches,
                "battle_launch_failures": self.battle_launch_failures,
                "settlements_recorded": self.settlements_recorded,
                "matches_count": self.account_store.matches_count(),
                "mgate_accepts": self.mgate_accepts,
                "mgate_logins": self.mgate_logins,
                "mgate_rpc_counts": dict(self.mgate_rpc_counts),
                "active_mgate_sessions": self.active_mgate_sessions,
                "rooms_count": self.rooms.room_count(),
            }
        snap["battle_bridge"] = (
            self.battle_bridge.status_snapshot()
            if self.battle_bridge is not None
            else {"enabled": False}
        )
        return snap


def _extract_login_credentials(body: bytes) -> tuple[str, str]:
    if not body:
        return "", ""
    text = body.decode("utf-8", "replace")
    login_val = ""
    password_val = ""
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            for k in ("login", "email"):
                v = obj.get(k)
                if isinstance(v, str) and v.strip():
                    login_val = v.strip()
                    break
            for k in ("password", "pass", "pwd"):
                v = obj.get(k)
                if isinstance(v, str):
                    password_val = v
                    break
            if login_val:
                return login_val, password_val
    except Exception:
        pass
    try:
        qs = parse_qs(text, keep_blank_values=True)
        for k in ("login", "email"):
            vals = qs.get(k)
            if vals and vals[0].strip():
                login_val = vals[0].strip()
                break
        for k in ("password", "pass", "pwd"):
            vals = qs.get(k)
            if vals:
                password_val = vals[0]
                break
    except Exception:
        pass
    return login_val, password_val


def make_auth_handler(
    metrics: LobbyMetrics,
    account_store: AccountStore,
    char_action_dir: Path,
    network_blk_path: Path,
    *,
    auto_register: bool = True,
    on_nick_changed: Callable[[int, str], None] | None = None,
) -> type[BaseHTTPRequestHandler]:
    class AuthHandler(BaseHTTPRequestHandler):
        server_version = "WTLobbyAuth/2.61"

        def log_message(self, fmt: str, *args) -> None:
            pass

        def _send_json(self, code: int, obj: dict[str, Any]) -> None:
            data = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_char_bytes(self, data: bytes, *, user_id: str | None = None, include_uid: bool = True) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            if self.headers.get("transactid"):
                self.send_header("transactid", self.headers["transactid"])
            self.send_header("result", "0")
            if include_uid and user_id:
                self.send_header("userid", str(user_id))
                self.send_header("uid", str(user_id))
            self.end_headers()
            self.wfile.write(data)

        def _handle(self) -> None:
            parsed = urlsplit(self.path)
            length = int(self.headers.get("Content-Length", "0") or "0")
            body = self.rfile.read(length) if length else b""
            action = self.headers.get("action", "")
            client_ip = self.client_address[0] if self.client_address else ""
            # Redact raw password field from logs
            log_body = body[:300].decode("utf-8", "replace")
            if parsed.path == "/login.php":
                log_body = "<login-body-redacted>"
            record = {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "method": self.command,
                "path": self.path,
                "host": self.headers.get("Host"),
                "action": action,
                "uid_hdr": self.headers.get("userid") or self.headers.get("uid") or "",
                "len": len(body),
                "body": log_body,
            }
            metrics.append_jsonl(metrics.auth_log_path, record)

            if parsed.path == "/health":
                self._send_json(200, {"ok": True})
                return

            if parsed.path == "/en/sso/getShortToken":
                form = parse_qs(body.decode("utf-8", "replace")) if body else {}
                raw_tok = (form.get("token") or [""])[0].strip()
                caller = account_store.resolve_account_from_headers(self.headers, client_ip=client_ip)
                fallback_uid = int(caller["user_id"]) if caller else None
                stoken = account_store.issue_short_token(raw_tok, user_id=fallback_uid)
                if not stoken:
                    self._send_json(401, {"status": "ERROR", "error": "invalid session token"})
                    return
                self._send_json(
                    200,
                    {"status": "OK", "token": stoken, "short_token": stoken},
                )
                return

            if parsed.path in ("/sso/loginByShortToken", "/user.php", "/account/rename"):
                _handle_rename_web(
                    self,
                    self.command,
                    parsed.query,
                    body,
                    account_store,
                    on_nick_changed,
                )
                return

            if parsed.path in ("/production/network.blk", "/public-configs/production/network.blk") and network_blk_path.exists():
                data = network_blk_path.read_bytes()
                metrics.inc_pubcfg()
                metrics.append_jsonl(
                    metrics.pubcfg_log_path,
                    {
                        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                        "proto": "https",
                        "method": self.command,
                        "host": self.headers.get("Host"),
                        "path": parsed.path,
                        "status": 200,
                        "responseBytes": len(data),
                    },
                )
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            if parsed.path == "/login.php":
                login_email, login_pw = _extract_login_credentials(body)
                try:
                    auth = account_store.authenticate(
                        login_email,
                        login_pw,
                        auto_register=auto_register,
                        client_ip=client_ip,
                    )
                except AuthError as exc:
                    metrics.inc_login_fail()
                    self._send_json(
                        200,
                        {
                            "status": "ERROR",
                            "error": exc.message,
                            "error_code": exc.code,
                            "code": 401,
                        },
                    )
                    return

                metrics.inc_login()
                nick = auth["nick"]
                uid_str = str(auth["user_id"])
                self._send_json(
                    200,
                    {
                        "auth": "login",
                        "country": auth["country"],
                        "gjnick": nick,
                        "jwt": auth["jwt"],
                        "lang": auth["lang"],
                        "level": "fastregister",
                        "login": auth["login"],
                        "meta": {
                            "doc": '{"eula":1681821657,"privacypolicy":1786969410,"termsofservice":1786976570}',
                            "geo_city": "",
                            "geo_country": auth["country"],
                            "ip": client_ip or "127.0.0.1",
                            "r_tags": "sso,lang_en",
                            "type_registration": "email",
                        },
                        "nick": nick,
                        "nickorig": nick,
                        "reg_time": "1795426131",
                        "status": "OK",
                        "tags": "lang_en,pay_cny,player_wt,sso",
                        "token": auth["token"],
                        "token_exp": auth["token_exp"],
                        "user_id": uid_str,
                    },
                )
                return

            if parsed.path == "/char":
                metrics.inc_char(action)
                caller = account_store.resolve_account_from_headers(self.headers, client_ip=client_ip)
                uid_int = int(caller["user_id"]) if caller else None
                uid_str = str(uid_int) if uid_int is not None else "150226579"

                # Dynamic per-account profile endpoints (D2)
                if action == "cln_upd_entitlements_full" and uid_int is not None:
                    data = account_store.build_entitlements_blk(uid_int)
                    self._send_char_bytes(data, user_id=uid_str, include_uid=False)
                    return

                if action == "ano_get_public_userstat" and uid_int is not None:
                    data = account_store.build_public_userstat_blk(uid_int)
                    self._send_char_bytes(data, user_id=uid_str, include_uid=False)
                    return

                if action == "cln_get_general_blk" and uid_int is not None:
                    data = account_store.get_general_blk(uid_int)
                    self._send_char_bytes(data, user_id=uid_str, include_uid=False)
                    return

                if action == "cln_set_general_blk" and uid_int is not None:
                    compr = self.headers.get("compr", "")
                    if account_store.save_general_blk(uid_int, body, compr=compr):
                        metrics.inc_general_save()
                    default_ok = char_action_dir / "default.bin"
                    self._send_char_bytes(
                        default_ok.read_bytes() if default_ok.exists() else b"!OK",
                        user_id=uid_str,
                    )
                    return

                if action == "cln_update" and uid_int is not None:
                    res = account_store.apply_cln_update(uid_int, self.headers, body)
                    if res.get("changed"):
                        metrics.inc_crew_mutation()
                    default_ok = char_action_dir / "default.bin"
                    self._send_char_bytes(
                        default_ok.read_bytes() if default_ok.exists() else b"!OK",
                        user_id=uid_str,
                    )
                    return

                if action in (
                    "cln_train_aircraft",
                    "cln_bulk_train_aircraft",
                    "cln_buy_aircraft",
                    "cln_buy_slot",
                    "cln_buy_modification",
                    "cln_buy_all_modification",
                    "cln_set_researchable",
                    "cln_reset_researchable",
                    "cln_enable_modifications",
                    "cln_buy_weapon",
                    "cln_change_country",
                    "cln_purchase_skill_points",
                    "cln_upgrade_crew",
                    "cln_specialize_crew",
                ) and uid_int is not None:
                    mut = account_store.handle_crew_or_unit_mutation(uid_int, action, self.headers, body)
                    if mut.get("changed"):
                        metrics.inc_crew_mutation()
                    data = account_store.build_entitlements_blk(uid_int)
                    self._send_char_bytes(data, user_id=uid_str, include_uid=False)
                    return

                if action:
                    candidate = char_action_dir / f"{action}.bin"
                    if candidate.exists():
                        self._send_char_bytes(candidate.read_bytes(), user_id=uid_str, include_uid=False)
                        return

                if action in (
                    "cln_update",
                ) or action.startswith(
                    (
                        "cln_set_",
                        "cln_buy_",
                        "cln_repair_",
                        "cln_change_",
                        "cln_equip_",
                        "cln_mod_",
                        "cln_research_",
                        "cln_unlock_",
                        "cln_save_",
                    )
                ):
                    default_ok = char_action_dir / "default.bin"
                    data = default_ok.read_bytes() if default_ok.exists() else b"!OK"
                    self._send_char_bytes(data, user_id=uid_str)
                    return

                if action == "cln_get_users_terse_info":
                    self._send_char_bytes(
                        b"\x4c\x00\x00\x00\x08\x80\x01\x00\x01\x00\x00\x00\x00\x00",
                        user_id=uid_str,
                    )
                    return

                default_ok = char_action_dir / "default.bin"
                if default_ok.exists():
                    self._send_char_bytes(default_ok.read_bytes(), user_id=uid_str)
                    return
                self._send_json(200, {})
                return

            self._send_json(200, {"ok": True, "stub": True, "path": parsed.path})

        do_GET = _handle
        do_POST = _handle
        do_PUT = _handle
        do_DELETE = _handle

    return AuthHandler


def make_pubcfg_handler(
    metrics: LobbyMetrics,
    account_store: AccountStore,
    battle_bridge: LobbyBattleBridge | None,
    rooms: RoomRegistry,
    network_blk_path: Path,
    https_port: int,
    pubcfg_port: int,
    mgate_port: int,
    *,
    admin_token: str = "",
    on_nick_changed: Callable[[int, str], None] | None = None,
) -> type[BaseHTTPRequestHandler]:
    expected_token = str(admin_token or "")

    class PubCfgHandler(BaseHTTPRequestHandler):
        server_version = "WTLobbyPubCfg/2.61"

        def log_message(self, fmt: str, *args) -> None:
            pass

        def _send_json(self, code: int, obj: dict[str, Any]) -> None:
            data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_html(self, code: int, html_text: str) -> None:
            data = html_text.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _is_loopback(self) -> bool:
            ip = str(self.client_address[0] or "")
            return ip in ("127.0.0.1", "::1")

        def _is_admin_authorized(self) -> bool:
            if not expected_token:
                return True
            auth = str(self.headers.get("Authorization") or "").strip()
            candidate = ""
            if auth.lower().startswith("bearer "):
                candidate = auth[7:].strip()
            if not candidate:
                candidate = str(self.headers.get("X-API-Token") or "").strip()
            if not candidate:
                return False
            return hmac.compare_digest(candidate, expected_token)

        def _require_admin(self) -> bool:
            if self._is_admin_authorized():
                return True
            self._send_json(401, {"ok": False, "error": "unauthorized"})
            return False

        def _require_internal(self) -> bool:
            if not expected_token or self._is_loopback() or self._is_admin_authorized():
                return True
            self._send_json(403, {"ok": False, "error": "forbidden"})
            return False

        def _read_json(self, body: bytes) -> dict[str, Any]:
            if not body:
                return {}
            obj = json.loads(body.decode("utf-8"))
            if not isinstance(obj, dict):
                raise ValueError("JSON object expected")
            return obj

        def _handle(self) -> None:
            parsed = urlsplit(self.path)
            length = int(self.headers.get("Content-Length", "0") or "0")
            body = self.rfile.read(length) if length else b""

            if parsed.path == "/health":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "https_port": https_port,
                        "pubcfg_port": pubcfg_port,
                        "mgate_port": mgate_port,
                    },
                )
                return

            if parsed.path in ("/", "/ui", "/admin") and self.command == "GET":
                self._send_html(200, LOBBY_ADMIN_HTML)
                return

            if parsed.path == "/api/admin/auth-info" and self.command == "GET":
                self._send_json(200, {"ok": True, "auth_required": bool(expected_token)})
                return

            if parsed.path == "/api/lobby-status":
                if not self._require_admin():
                    return
                snap = metrics.snapshot()
                snap["https_port"] = https_port
                snap["pubcfg_port"] = pubcfg_port
                snap["mgate_port"] = mgate_port
                self._send_json(200, snap)
                return

            if parsed.path == "/api/rooms" and self.command == "GET":
                if not self._require_admin():
                    return
                self._send_json(200, {"ok": True, "rooms": rooms.list_rooms_snapshot()})
                return

            # -- Account management APIs (D2) -------------------------------
            if parsed.path == "/api/accounts" and self.command == "GET":
                if not self._require_admin():
                    return
                self._send_json(200, {"ok": True, "accounts": account_store.list_accounts()})
                return

            if parsed.path == "/api/accounts/register" and self.command == "POST":
                if not self._require_admin():
                    return
                try:
                    payload = self._read_json(body)
                    acc = account_store.register_account(
                        payload.get("login", ""),
                        payload.get("password", ""),
                        nick=payload.get("nick"),
                        country=str(payload.get("country") or "CN"),
                        lang=str(payload.get("lang") or "en"),
                    )
                    self._send_json(201, {"ok": True, "account": acc})
                except AuthError as exc:
                    self._send_json(400, {"ok": False, "error_code": exc.code, "error": exc.message})
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            if parsed.path == "/api/accounts/login" and self.command == "POST":
                if not self._require_admin():
                    return
                try:
                    payload = self._read_json(body)
                    auth = account_store.authenticate(
                        payload.get("login", ""),
                        payload.get("password", ""),
                        auto_register=bool(payload.get("auto_register", False)),
                    )
                    self._send_json(200, {"ok": True, "session": auth})
                except AuthError as exc:
                    self._send_json(401, {"ok": False, "error_code": exc.code, "error": exc.message})
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            if parsed.path == "/account/rename":
                if expected_token and not self._is_admin_authorized():
                    qs = parse_qs(parsed.query)
                    form = parse_qs(body.decode("utf-8", "replace")) if (self.command == "POST" and body) else {}
                    stoken = (
                        form.get("short_token")
                        or qs.get("short_token")
                        or qs.get("token")
                        or qs.get("stoken")
                        or [""]
                    )[0].strip()
                    if not stoken or account_store.resolve_short_token(stoken) is None:
                        self._send_json(401, {"ok": False, "error": "unauthorized"})
                        return
                _handle_rename_web(
                    self,
                    self.command,
                    parsed.query,
                    body,
                    account_store,
                    on_nick_changed,
                )
                return

            m_nick = _NICK_PATH_RE.match(parsed.path)
            if m_nick and self.command == "POST":
                if not self._require_admin():
                    return
                uid = int(m_nick.group(1))
                try:
                    payload = self._read_json(body)
                    new_nick = str(payload.get("nick") or payload.get("new_nick") or "")
                    acc = account_store.rename_account(uid, new_nick)
                    if on_nick_changed is not None:
                        try:
                            on_nick_changed(uid, str(acc["nick"]))
                        except Exception:
                            pass
                    self._send_json(200, {"ok": True, "account": acc})
                except KeyError as exc:
                    self._send_json(404, {"ok": False, "error": str(exc)})
                except AuthError as exc:
                    self._send_json(400, {"ok": False, "error_code": exc.code, "error": exc.message})
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            m_crews = _CREWS_PATH_RE.match(parsed.path)
            if m_crews:
                if not self._require_admin():
                    return
                uid = int(m_crews.group(1))
                if self.command == "GET":
                    self._send_json(200, {"ok": True, "user_id": uid, "crews": account_store.list_crews(uid)})
                    return
                if self.command == "POST":
                    try:
                        payload = self._read_json(body)
                        updated = account_store.assign_crew_unit(
                            uid,
                            str(payload.get("crew_key") or ""),
                            str(payload.get("unit_id") or ""),
                        )
                        metrics.inc_crew_mutation()
                        self._send_json(200, {"ok": True, "crew": updated})
                    except KeyError as exc:
                        self._send_json(404, {"ok": False, "error": str(exc)})
                    except Exception as exc:
                        self._send_json(400, {"ok": False, "error": str(exc)})
                    return

            m_acc_matches = _ACC_MATCHES_PATH_RE.match(parsed.path)
            if m_acc_matches and self.command == "GET":
                if not self._require_admin():
                    return
                uid = int(m_acc_matches.group(1))
                qs = parse_qs(parsed.query)
                lim = int((qs.get("limit") or ["50"])[0] or "50")
                data = account_store.get_account_matches(uid, limit=lim)
                if data["account"] is None:
                    self._send_json(404, {"ok": False, "error": f"account {uid} not found"})
                    return
                self._send_json(200, {"ok": True, **data})
                return

            if parsed.path == "/api/matches" and self.command == "GET":
                if not self._require_admin():
                    return
                qs = parse_qs(parsed.query)
                lim = int((qs.get("limit") or ["50"])[0] or "50")
                self._send_json(200, {"ok": True, "matches": account_store.list_match_results(limit=lim)})
                return

            if parsed.path == "/api/internal/match-result" and self.command == "POST":
                if not self._require_internal():
                    return
                try:
                    payload = self._read_json(body)
                    res = account_store.record_match_result(payload)
                    if res.get("recorded"):
                        metrics.inc_settlement()
                    self._send_json(200, {"ok": True, **res})
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            # -- Battle Bridge APIs (D2/D4) ---------------------------------
            if parsed.path == "/api/battle-status" and self.command == "GET":
                if not self._require_admin():
                    return
                self._send_json(
                    200,
                    battle_bridge.status_snapshot() if battle_bridge is not None else {"enabled": False},
                )
                return

            if parsed.path == "/api/battle/settle" and self.command == "POST":
                if not self._require_admin():
                    return
                if battle_bridge is None:
                    self._send_json(400, {"ok": False, "error": "battle bridge disabled"})
                    return
                try:
                    payload = self._read_json(body)
                    wt = int(payload.get("winner_team", 1))
                    res = battle_bridge.settle_active_match(winner_team=wt)
                    self._send_json(200, res)
                except Exception as exc:
                    code = int(getattr(exc, "status_code", 400) or 400)
                    msg = str(getattr(exc, "message", str(exc)))
                    self._send_json(code, {"ok": False, "error": msg})
                return

            if parsed.path == "/api/battle/stop" and self.command == "POST":
                if not self._require_admin():
                    return
                if battle_bridge is None:
                    self._send_json(400, {"ok": False, "error": "battle bridge disabled"})
                    return
                self._send_json(200, battle_bridge.stop_for_room())
                return

            if parsed.path == "/api/battle/kick" and self.command == "POST":
                if not self._require_admin():
                    return
                if battle_bridge is None:
                    self._send_json(400, {"ok": False, "error": "battle bridge disabled"})
                    return
                try:
                    payload = self._read_json(body)
                    raw_pid = payload.get("pid")
                    raw_uid = payload.get("uid")
                    pid = int(raw_pid) if raw_pid not in (None, "") else None
                    uid = int(raw_uid) if raw_uid not in (None, "") else None
                    res = battle_bridge.kick_player(pid=pid, uid=uid)
                    self._send_json(200, res)
                except Exception as exc:
                    code = int(getattr(exc, "status_code", 400) or 400)
                    msg = str(getattr(exc, "message", str(exc)))
                    self._send_json(code, {"ok": False, "error": msg})
                return

            if parsed.path == "/api/internal/econ-packet" and self.command == "GET":
                if not self._require_internal():
                    return
                qs = parse_qs(parsed.query)
                raw_uid = (qs.get("uid") or ["0"])[0].strip()
                try:
                    uid = int(raw_uid)
                except ValueError:
                    self._send_json(400, {"ok": False, "error": "invalid uid"})
                    return
                country = (qs.get("country") or [""])[0].strip() or None
                if country is None:
                    sel = rooms.get_member_selection(uid)
                    if sel is not None and sel[0]:
                        country = sel[0]
                pkt = build_player_econ_packet(account_store, uid, country=country)
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(pkt)))
                self.end_headers()
                self.wfile.write(pkt)
                return

            if parsed.path == "/api/internal/unit-mods" and self.command == "GET":
                if not self._require_internal():
                    return
                qs = parse_qs(parsed.query)
                raw_uid = (qs.get("uid") or ["0"])[0].strip()
                unit = (qs.get("unit") or [""])[0].strip()
                try:
                    uid = int(raw_uid)
                except ValueError:
                    self._send_json(400, {"ok": False, "error": "invalid uid"})
                    return
                if not unit:
                    self._send_json(400, {"ok": False, "error": "missing unit"})
                    return
                mods = account_store.get_unit_enabled_modifications(uid, unit)
                payload_bytes = ("\n".join(mods) + ("\n" if mods else "")).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(payload_bytes)))
                self.end_headers()
                self.wfile.write(payload_bytes)
                return

            if parsed.path == "/public-configs/production/network.blk" and network_blk_path.exists():
                data = network_blk_path.read_bytes()
                metrics.inc_pubcfg()
                metrics.append_jsonl(
                    metrics.pubcfg_log_path,
                    {
                        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                        "method": self.command,
                        "path": parsed.path,
                        "status": 200,
                        "responseBytes": len(data),
                    },
                )
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            metrics.append_jsonl(
                metrics.pubcfg_log_path,
                {
                    "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "method": self.command,
                    "path": parsed.path,
                    "status": 200,
                    "requestBytes": len(body),
                    "requestPreview": body[:200].decode("utf-8", "replace") if body else "",
                },
            )
            self._send_json(200, {})

        do_GET = _handle
        do_POST = _handle
        do_PUT = _handle
        do_DELETE = _handle

    return PubCfgHandler


class MgateTcpServer:
    def __init__(
        self,
        host: str,
        port: int,
        private_pem: bytes,
        rooms: RoomRegistry,
        account_store: AccountStore,
        battle_bridge: LobbyBattleBridge | None,
        metrics: LobbyMetrics,
        stop_event: threading.Event,
    ) -> None:
        self.host = host
        self.port = port
        self.private_pem = private_pem
        self.rooms = rooms
        self.account_store = account_store
        self.battle_bridge = battle_bridge
        self.metrics = metrics
        self.stop_event = stop_event
        self.sessions_lock = threading.Lock()
        self.sessions: dict[int, tuple[socket.socket, bytes, threading.Lock]] = {}
        self.session_states: dict[int, RpcState] = {}
        self._sock: socket.socket | None = None

    def update_user_nick(self, user_id: int, new_nick: str) -> None:
        with self.sessions_lock:
            st = self.session_states.get(int(user_id))
            if st is not None:
                st.nick = str(new_nick)

    def _recv_exact(self, conn: socket.socket, n: int) -> bytes:
        data = bytearray()
        while len(data) < n:
            chunk = conn.recv(n - len(data))
            if not chunk:
                break
            data.extend(chunk)
        return bytes(data)

    def _send_to_user(self, uid: int, obj: dict[str, Any], *, prefix: int) -> None:
        with self.sessions_lock:
            target = self.sessions.get(uid)
        if target is None:
            return
        conn, session, send_lock = target
        out = encrypt_payload_frame(encode_rpc_message(obj, prefix=prefix), session)
        try:
            with send_lock:
                conn.sendall(out)
        except Exception:
            pass

    def _heartbeat_loop(
        self,
        conn: socket.socket,
        session: bytes,
        send_lock: threading.Lock,
        conn_stop: threading.Event,
    ) -> None:
        while not conn_stop.wait(HEARTBEAT_INTERVAL) and not self.stop_event.is_set():
            with self.sessions_lock:
                players_total = max(1, len(self.sessions))
            note = make_online_info_notification(
                rooms_total=max(1, self.rooms.room_count()),
                players_total=players_total,
            )
            out = encrypt_payload_frame(encode_rpc_message(note, prefix=PREFIX_EVENT), session)
            try:
                with send_lock:
                    conn.sendall(out)
            except Exception:
                break

    def notify_host_ready(self, room_id: int, meta: dict[str, Any]) -> None:
        self.metrics.inc_battle_launch(True)
        self.metrics.log_mgate(
            f"BATTLE_LAUNCHED room={room_id} sid={meta['session_id']} map={meta['map_id']} mode={meta['mode']} urls={meta['server_urls']}"
        )
        res = self.rooms.mark_host_ready(
            room_id,
            meta["server_urls"],
            session_id=meta["session_id"],
        )
        if res is None:
            self.metrics.log_mgate(
                f"BATTLE_HOST_READY_ROOM_GONE room={room_id} sid={meta['session_id']}; stopping orphan host"
            )
            if self.battle_bridge is not None:
                try:
                    self.battle_bridge.stop_for_room(room_id)
                except Exception:
                    pass
            return
        if res.recipients:
            if res.host_joined is not None:
                note = make_notification("mrooms.on_room_member_joined", res.host_joined)
                for uid in res.recipients:
                    self._send_to_user(uid, note, prefix=PREFIX_EVENT)
                self.metrics.log_mgate(
                    f"NOTIFY name=mrooms.on_room_member_joined recipients={res.recipients}"
                )
            elif res.host_updated is not None:
                note = make_notification("mrooms.on_room_member_attributes_changed", res.host_updated)
                for uid in res.recipients:
                    self._send_to_user(uid, note, prefix=PREFIX_EVENT)
                self.metrics.log_mgate(
                    f"NOTIFY name=mrooms.on_room_member_attributes_changed recipients={res.recipients}"
                )
            if res.host_notify is not None:
                note = make_notification("mrooms.on_host_notify", res.host_notify)
                for uid in res.recipients:
                    self._send_to_user(uid, note, prefix=PREFIX_EVENT)
                self.metrics.log_mgate(
                    f"NOTIFY name=mrooms.on_host_notify recipients={res.recipients}"
                )

    def notify_host_launch_failed(self, room_id: int, session_id: int, exc: Exception) -> None:
        self.metrics.inc_battle_launch(False)
        self.metrics.log_mgate(
            f"BATTLE_LAUNCH_FAILED room={room_id} sid={session_id} err={exc!r}"
        )
        res = self.rooms.end_session(room_id)
        if res is not None and res.recipients:
            attr_note = make_notification("mrooms.on_room_attributes_changed", res.room_update)
            for uid in res.recipients:
                self._send_to_user(uid, attr_note, prefix=PREFIX_EVENT)
            self.metrics.log_mgate(
                f"NOTIFY name=mrooms.on_room_attributes_changed recipients={res.recipients} (rollback)"
            )

    def _on_start_session(self, room_id: int, snapshot: dict[str, Any]) -> dict[str, Any]:
        if self.battle_bridge is None:
            return {}
        try:
            meta = self.battle_bridge.launch_for_room_async(
                room_id,
                snapshot,
                on_ready=self.notify_host_ready,
                on_failed=self.notify_host_launch_failed,
            )
            self.metrics.log_mgate(
                f"BATTLE_LAUNCH_ASYNC_QUEUED room={room_id} sid={meta['session_id']}"
            )
            return meta
        except Exception as exc:
            self.metrics.inc_battle_launch(False)
            self.metrics.log_mgate(f"BATTLE_LAUNCH_FAILED room={room_id} err={exc!r}")
            raise

    def _on_room_closed(self, room_id: int) -> None:
        if self.battle_bridge is None:
            return
        self.metrics.log_mgate(f"ROOM_CLOSED room={room_id}; stopping associated battle host")
        self.battle_bridge.stop_for_room(room_id)

    def notify_session_ended(self, room_id: int, record: dict[str, Any]) -> None:
        res = self.rooms.end_session(room_id)
        if res is None:
            return
        self.metrics.log_mgate(
            f"SESSION_ENDED room={room_id} sid={record.get('session_id')} recipients={res.recipients}"
        )
        if res.recipients:
            attr_note = make_notification("mrooms.on_room_attributes_changed", res.room_update)
            for uid in res.recipients:
                self._send_to_user(uid, attr_note, prefix=PREFIX_EVENT)
            if res.host_left is not None:
                left_note = make_notification("mrooms.on_room_member_leaved", res.host_left)
                for uid in res.recipients:
                    self._send_to_user(uid, left_note, prefix=PREFIX_EVENT)

    def _handle_conn(self, conn: socket.socket, addr: Any) -> None:
        self.metrics.inc_mgate_accept()
        self.metrics.log_mgate(f"ACCEPT {addr}")
        conn.settimeout(20)
        conn_stop = threading.Event()
        send_lock = threading.Lock()
        state: RpcState | None = None
        try:
            head = self._recv_exact(conn, LOGIN_HEADER)
            if len(head) < LOGIN_HEADER:
                self.metrics.log_mgate(f"short header {len(head)}")
                return
            total = struct.unpack_from("<I", head, 1)[0]
            if total < LOGIN_HEADER or total > MAX_FRAME:
                self.metrics.log_mgate(f"bad login total {total}")
                return
            body = self._recv_exact(conn, total - LOGIN_HEADER)
            frame = parse_login_frame(head + body)
            login_req = parse_login_json(frame.payload)
            key_blob = extract_session_key(self.private_pem, login_req.login_value)
            session = key_blob.session_key
            self.metrics.inc_mgate_login()
            self.metrics.log_mgate(
                f"login user={login_req.user_id} chard={key_blob.chard_token} SESSION={session.hex()}"
            )

            inner_login = login_req.raw.get("data", {}).get("data", {}) or {}
            acc = (
                self.account_store.resolve_account_by_id(login_req.user_id)
                or self.account_store.resolve_account_by_chard_token(key_blob.chard_token)
            )
            eff_uid = str(acc["user_id"]) if acc else (login_req.user_id or "150226579")
            eff_nick = str(acc["nick"]) if acc else str(inner_login.get("name", "LocalTester"))

            state = RpcState(
                user_id=eff_uid,
                nick=eff_nick,
                chard_token=key_blob.chard_token,
                rooms=self.rooms,
                on_start_session=self._on_start_session if self.battle_bridge is not None else None,
                on_room_closed=self._on_room_closed if self.battle_bridge is not None else None,
            )
            with self.sessions_lock:
                self.sessions[state.user_id_int] = (conn, session, send_lock)
                self.session_states[state.user_id_int] = state
                self.metrics.set_active_sessions(len(self.sessions))

            login_resp, _ = dispatch_rpc(login_req.raw, state)
            if login_resp is not None:
                out = encrypt_payload_frame(encode_rpc_message(login_resp, prefix=PREFIX_RESPONSE), session)
                with send_lock:
                    conn.sendall(out)
                self.metrics.log_mgate(f"SENT login response len={len(out)}")

            conn.settimeout(1.0)
            threading.Thread(
                target=self._heartbeat_loop,
                args=(conn, session, send_lock, conn_stop),
                daemon=True,
            ).start()

            while not self.stop_event.is_set():
                try:
                    hdr = self._recv_exact(conn, ENCRYPTED_HEADER)
                except socket.timeout:
                    continue
                if len(hdr) < ENCRYPTED_HEADER:
                    break
                ln = struct.unpack_from("<I", hdr, 0)[0]
                if ln == 0 or ln > MAX_FRAME:
                    self.metrics.log_mgate(f"NEXT bad len {ln}")
                    break
                iv = hdr[4:16]
                rest = self._recv_exact(conn, ln)
                if len(rest) < ln:
                    self.metrics.log_mgate(f"NEXT truncated {len(rest)} < {ln}")
                    break
                try:
                    pkt = decrypt_encrypted_frame(EncryptedFrame(ln, iv, rest), session)
                    prefix, msg = decode_rpc_message(pkt.payload)
                    rpc_name = str((msg.get("data") or {}).get("name") or "")
                    self.metrics.inc_mgate_rpc(rpc_name)
                    self.metrics.log_mgate(f"C2S prefix=0x{prefix:02x} name={rpc_name} {pkt.json_text}")
                    resp, notifications = dispatch_rpc(msg, state)
                    if resp is not None:
                        out = encrypt_payload_frame(
                            encode_rpc_message(resp, prefix=PREFIX_RESPONSE), session
                        )
                        with send_lock:
                            conn.sendall(out)
                        self.metrics.log_mgate(
                            f"S2C name={rpc_name} id={resp.get('id')} len={len(out)}"
                        )
                    for recipients, note in notifications:
                        note_name = (note.get("data") or {}).get("name")
                        for uid in recipients:
                            self._send_to_user(uid, note, prefix=PREFIX_EVENT)
                        self.metrics.log_mgate(f"NOTIFY name={note_name} recipients={recipients}")
                except Exception as de:
                    self.metrics.log_mgate(f"NEXT-DECRYPT-ERR {de!r}")
        except Exception as exc:
            self.metrics.log_mgate(f"ERROR {exc!r}")
        finally:
            conn_stop.set()
            if state is not None:
                with self.sessions_lock:
                    cur = self.sessions.get(state.user_id_int)
                    if cur is not None and cur[0] is conn:
                        self.sessions.pop(state.user_id_int, None)
                        self.session_states.pop(state.user_id_int, None)
                    self.metrics.set_active_sessions(len(self.sessions))
                if state.current_room_id is not None:
                    rid = state.current_room_id
                    note_payload, recipients = self.rooms.leave_room(rid, state.user_id_int)
                    if note_payload is not None and recipients:
                        leave_note = make_notification("mrooms.on_room_member_leaved", note_payload)
                        for uid in recipients:
                            self._send_to_user(uid, leave_note, prefix=PREFIX_EVENT)
                    if not self.rooms.has_room(rid) and self.battle_bridge is not None:
                        try:
                            self._on_room_closed(rid)
                        except Exception:
                            pass
            try:
                conn.close()
            except Exception:
                pass
            self.metrics.log_mgate("CLOSED")

    def serve_forever(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.listen(32)
        sock.settimeout(0.5)
        self._sock = sock
        try:
            while not self.stop_event.is_set():
                try:
                    conn, addr = sock.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                threading.Thread(
                    target=self._handle_conn, args=(conn, addr), daemon=True
                ).start()
        finally:
            try:
                sock.close()
            except Exception:
                pass
            with self.sessions_lock:
                for conn, _sess, _lock in list(self.sessions.values()):
                    try:
                        conn.close()
                    except Exception:
                        pass
                self.sessions.clear()
                self.metrics.set_active_sessions(0)

    def shutdown(self) -> None:
        self.stop_event.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Unified 2.61 Lobby / Meta-Server for wt-aces-server")
    parser.add_argument("--https-host", default="0.0.0.0")
    parser.add_argument("--https-port", type=int, default=443)
    parser.add_argument("--pubcfg-host", default="0.0.0.0")
    parser.add_argument("--pubcfg-port", type=int, default=43173)
    parser.add_argument("--mgate-host", default="0.0.0.0")
    parser.add_argument("--mgate-port", type=int, default=7853)
    parser.add_argument("--cert-dir", type=Path, default=DEFAULT_CERTS_DIR)
    parser.add_argument("--char-dir", type=Path, default=DEFAULT_CHAR_DIR)
    parser.add_argument("--network-blk", type=Path, default=DEFAULT_NETWORK_BLK)
    parser.add_argument("--rsa-private", type=Path, default=DEFAULT_RSA_PRIV)
    parser.add_argument("--runtime-dir", type=Path, default=LOBBY_DIR.parent / "runtime" / "lobby")
    parser.add_argument("--db", type=Path, default=None)
    parser.add_argument("--auto-register", dest="auto_register", action="store_true", default=True)
    parser.add_argument("--no-auto-register", dest="auto_register", action="store_false")
    parser.add_argument("--battle-bridge", dest="battle_bridge", action="store_true", default=True)
    parser.add_argument("--no-battle-bridge", dest="battle_bridge", action="store_false")
    parser.add_argument("--battle-bind-ip", default="")
    parser.add_argument("--battle-advertise-ip", default="")
    parser.add_argument("--battle-port", type=int, default=20010)
    parser.add_argument("--admin-token", default=os.environ.get("WT_LOBBY_ADMIN_TOKEN", ""))
    parser.add_argument("--aces", default="")
    parser.add_argument("--lan-ip", default="")
    parser.add_argument("--stop-file", type=Path, default=None)
    args = parser.parse_args(argv)

    args.runtime_dir.mkdir(parents=True, exist_ok=True)
    if not args.network_blk.exists():
        raise FileNotFoundError(f"Missing network.blk: {args.network_blk}")

    db_path = args.db if args.db is not None else (args.runtime_dir / "wt_lobby.sqlite3")
    battle_bind_ip = args.battle_bind_ip or args.lan_ip or "127.0.0.1"
    battle_advertise_ip = args.battle_advertise_ip or args.lan_ip or "127.0.0.1"

    ensure_rsa_keypair(args.rsa_private)
    ca_cert, server_cert, server_key = ensure_tls_certs(args.cert_dir, lan_ip=args.lan_ip)
    private_pem = args.rsa_private.read_bytes()

    account_store = AccountStore(
        db_path,
        char_dir=args.char_dir,
        rsa_private_path=args.rsa_private,
    )
    rooms = RoomRegistry(battle_host_urls=[f"{battle_advertise_ip}:{args.battle_port}"])
    battle_bridge: LobbyBattleBridge | None = None
    if args.battle_bridge:
        battle_bridge = LobbyBattleBridge(
            battle_bind_ip=battle_bind_ip,
            battle_advertise_ip=battle_advertise_ip,
            battle_port=args.battle_port,
            econ_url=f"http://127.0.0.1:{args.pubcfg_port}/api/internal/econ-packet",
            aces_path=args.aces,
            runs_root=args.runtime_dir / "battle-runs",
            account_store=account_store,
        )

    metrics = LobbyMetrics(args.runtime_dir, rooms, account_store, battle_bridge)
    if battle_bridge is not None:
        battle_bridge._on_settlement_recorded = lambda _m: metrics.inc_settlement()
    stop_event = threading.Event()

    # 3. TCP mgate server (created before HTTP handlers so nick changes sync live)
    mgate_srv = MgateTcpServer(
        args.mgate_host,
        args.mgate_port,
        private_pem,
        rooms,
        account_store,
        battle_bridge,
        metrics,
        stop_event,
    )
    if battle_bridge is not None:
        battle_bridge.set_session_ended_callback(mgate_srv.notify_session_ended)

    # 1. HTTPS Auth/Char server
    auth_handler = make_auth_handler(
        metrics,
        account_store,
        args.char_dir,
        args.network_blk,
        auto_register=args.auto_register,
        on_nick_changed=mgate_srv.update_user_nick,
    )
    https_srv = ThreadingHTTPServer((args.https_host, args.https_port), auth_handler)
    ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ssl_ctx.load_cert_chain(certfile=str(server_cert), keyfile=str(server_key))
    https_srv.socket = ssl_ctx.wrap_socket(https_srv.socket, server_side=True)

    # 2. HTTP PubCfg + Account/Battle Status API server
    pubcfg_handler = make_pubcfg_handler(
        metrics,
        account_store,
        battle_bridge,
        rooms,
        args.network_blk,
        args.https_port,
        args.pubcfg_port,
        args.mgate_port,
        admin_token=args.admin_token,
        on_nick_changed=mgate_srv.update_user_nick,
    )
    pubcfg_srv = ThreadingHTTPServer((args.pubcfg_host, args.pubcfg_port), pubcfg_handler)

    def _on_signal(_signum, _frame) -> None:
        stop_event.set()

    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)

    threads = [
        threading.Thread(target=https_srv.serve_forever, name="lobby-https", daemon=True),
        threading.Thread(target=pubcfg_srv.serve_forever, name="lobby-pubcfg", daemon=True),
        threading.Thread(target=mgate_srv.serve_forever, name="lobby-mgate", daemon=True),
    ]
    for t in threads:
        t.start()

    admin_host = "127.0.0.1" if args.pubcfg_host in ("0.0.0.0", "") else args.pubcfg_host
    print(
        f"lobby_server READY: https={args.https_host}:{args.https_port} "
        f"pubcfg={args.pubcfg_host}:{args.pubcfg_port} "
        f"mgate={args.mgate_host}:{args.mgate_port} "
        f"db={db_path} battle_bridge={'on' if battle_bridge else 'off'}({battle_bind_ip}:{args.battle_port}) "
        f"advertise={battle_advertise_ip}:{args.battle_port} "
        f"admin_ui=http://{admin_host}:{args.pubcfg_port}/admin "
        f"admin_auth={'on' if args.admin_token else 'off'} "
        f"auto_register={args.auto_register} ca={ca_cert} runtime={args.runtime_dir}",
        flush=True,
    )
    if args.stop_file and args.stop_file.exists():
        try:
            args.stop_file.unlink()
        except OSError:
            pass

    try:
        while not stop_event.is_set():
            if args.stop_file and args.stop_file.exists():
                print("stop-file detected; shutting down lobby_server...", flush=True)
                break
            stop_event.wait(0.25)
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        mgate_srv.shutdown()
        try:
            https_srv.shutdown()
            https_srv.server_close()
        except Exception:
            pass
        try:
            pubcfg_srv.shutdown()
            pubcfg_srv.server_close()
        except Exception:
            pass
        for t in threads:
            t.join(timeout=2.0)
        if battle_bridge is not None:
            battle_bridge.shutdown()
        account_store.close()
        print("lobby_server stopped cleanly.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
