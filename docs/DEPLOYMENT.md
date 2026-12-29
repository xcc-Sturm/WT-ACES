# WT ACES Server 部署与运维手册

> 本项目为独立于 `wt-server` 的原生 `aces.exe` 无渲染局域网权威服务端与一键直连客户端套件，仅依赖 **Python 3.10+ 标准库** 与 **Windows PowerShell 5.1**（零 `pip`/`npm`/外部 CDN 依赖）。

## 1. 环境与基线要求

- **操作系统**：Windows 10 / 11（64 位）或 Windows Server，含 Windows PowerShell 5.1。
- **Python**：Python 3.10+（仅使用标准库；玩家端 GUI 需要内置 `tkinter`）。
- **固定客户端基线（严禁修改）**：
  - 路径（默认）：`D:\Program Files (x86)\WarThunder\win64\aces.exe`（启动参数支持通过 `--aces` 指定其他盘符路径）
  - 文件版本：`2.63.0.47`
  - 文件大小：`138400848` 字节
  - SHA-256：`DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8`
  - 资产目录：`62` 张便携陆战地图 / `1,378` 辆载具预设（`config/maps.json`、`config/vehicles.json`），全载具商店 `3,385` 辆 / `818` 改装件父项
- **零修改红线**：所有运行期日志（`.clog`）、配置写盘（`config.blk`）、`local-play.blk` 沙盒、缓存与崩溃转储均重定向至各自隔离的 `runtime\` 目录，不改动客户端安装目录。

---

## 2. 服务端部署（Full Bundle）

1. 解压 `wt-aces-server-full-v1.0-*.zip` 到任意目录（路径支持空格与中文）。
2. 执行局域网就绪自检（可先用 `-Summary` 查看摘要）：
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Test-LanReadiness.ps1" -GamePort 20010 -ApiPort 18080 -Summary
   ```
3. （跨物理机局域网必需）以管理员权限放行 Windows 防火墙入站规则（UDP 游戏端口 + TCP 管理端口）：
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Test-LanReadiness.ps1" -GamePort 20010 -ApiPort 18080 -ApplyFirewall
   ```
4. 启动控制面守护进程（将 `10.149.172.5` 替换为 `Test-LanReadiness.ps1` 输出的真实局域网 IP）：
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Start-ControlPlane.ps1" --bind-ip 10.149.172.5 --port 20010 --api-host 0.0.0.0 --api-port 18080 --api-token "<admin-token>" --room-key "<optional-room-key>"
   ```
5. 打开浏览器访问 **内置单页 Web 管理台**：
   - 本机：`http://127.0.0.1:18080/`
   - 局域网：`http://<服务端局域网IP>:18080/`
   - 在顶部输入 `--api-token` 后即可查看实时遥测/在线玩家/历史战局、选择现有 `.blk` 或动态生成 `61` 张陆战地图与载具预设、在线切图、停服及原生踢人。
   - **安全说明**：`GET /`、`GET /ui`、`GET /api/join-info`、`POST /api/join` 为公开入口（绝不泄漏 `room_key` 或 `api_token`）；其余全部 `/api/*` 管理接口均强制校验 Bearer / `X-API-Token`。
6. 或使用命令行运维工具（`Invoke-ServerCtl.ps1`）：
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Invoke-ServerCtl.ps1" --api-url http://127.0.0.1:18080 --token "<admin-token>" status
   powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Invoke-ServerCtl.ps1" --api-url http://127.0.0.1:18080 --token "<admin-token>" players
   powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Invoke-ServerCtl.ps1" --api-url http://127.0.0.1:18080 --token "<admin-token>" start --mission b3_poland_4v4.blk
   powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Invoke-ServerCtl.ps1" --api-url http://127.0.0.1:18080 --token "<admin-token>" kick --uid 10001
   powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Invoke-ServerCtl.ps1" --api-url http://127.0.0.1:18080 --token "<admin-token>" stop
   ```

---

## 3. 玩家客户端接入（Client Bundle）

1. 将 `wt-aces-client-v1.0-*.zip` 分发给局域网玩家并解压到任意目录。
2. 先运行 `Get-ClientInfo.ps1` 核验本地 `aces.exe` 为 `2.63.0.47`（启动器在入局前也会自动强制校验 SHA-256）：
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Get-ClientInfo.ps1" -Path "D:\Program Files (x86)\WarThunder\win64\aces.exe"
   ```
3. **方式 A：图形界面一键直连器（推荐）**
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Start-ClientLauncher.ps1"
   ```
   - 填写控制面地址（如 `http://10.149.172.5:18080`），点击 **刷新房间信息**。
   - 填写昵称、房间密码（如有）、分辨率/画质/声音选项，点击 **加入战局 (启动 DX11)**。
   - 偏好自动保存在 `runtime\client_prefs.json`（不保存明文密码）。
4. **方式 B：命令行一键直连**
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Join-Server.ps1" --server http://10.149.172.5:18080 --nick Player1 --room-key "<room-key>" --resolution 1280x720 --quality medium --sound
   ```
5. **方式 C：无控制面直连 UDP 回退模式**
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Join-Server.ps1" --connect-ip 10.149.172.5 --port 20010 --session-id 700001 --nick Player1 --room-key "<room-key>" --resolution 1280x720 --quality medium --sound
   ```

---

## 4. A5.2b 跨物理机局域网验收手册（待第二台物理电脑可用后执行）

1. **版本一致性**：在 Host PC 与所有 Peer PC 上分别运行 `tools\Test-LanReadiness.ps1 -Summary`，确认 `aces.exe` 均为 `2.63.0.47` / SHA-256 `DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8`。
2. **防火墙与网卡**：Host PC 使用管理员权限运行 `Test-LanReadiness.ps1 -GamePort 20010 -ApiPort 18080 -ApplyFirewall`；使用真实网卡 IP（禁止 `127.0.0.1`）启动控制面与战局。
3. **跨机链路记录**：记录局域网 `ping` RTT（min/avg/max）、各机系统时钟偏差（`clock_offset_ms`）及是否存在 UDP 丢包/乱序。
4. **功能与同步核对**：
   - 外部 Peer PC 访问 `http://<Host_IP>:18080/` 或用 `Start-ClientLauncher.ps1` 拉取房间信息（免 admin Token）并输入密码加入。
   - 至少两台物理 Peer 分别独立操控载具，核验稳态 3D 位置误差 `<= 0.20m`（按服务端 `mission_time` 对齐）。
   - 验证正常退出、强杀断连（`5s` 后自动清理残留）、同昵称重连复用槽位、自然结算后切回 3D 车库（无中场占位块）与控制面多局自动轮换。
   - 停服后运行 `tools\Test-Cleanup.ps1 -Port 20010` 确认 `cleanup_pass = true`。

---

## 5. 常见故障排查

| 现象 | 原因 | 处理方式 |
| --- | --- | --- |
| 启动器报 `SHA-256 mismatch` | 客户端版本不是 `2.63.0.47` 或文件被改动 | 运行 `Get-ClientInfo.ps1` 核对基准指纹；严禁混用不同版本 |
| 控制面启动报 `UDP port ... is already in use` | 上一局 `aces.exe` 未退出或端口被占用 | 运行 `tools\Test-Cleanup.ps1 -Port 20010` 定位并清理残留进程 |
| 外部电脑连不上 `18080` 或 `20010` | Windows 防火墙拦截或绑定了 `127.0.0.1` | 绑定真实网卡 IP，并以管理员执行 `Test-LanReadiness.ps1 -ApplyFirewall` |
| 控制面接口返回 `401 unauthorized` | 缺少或填错 `--api-token` | 核对控制面启动时的 `--api-token`，Web UI 顶部重新输入并点击连接 |
| 加入战局返回 `403 invalid room_key` | 房间密码错误 | 核对服务端 `--room-key` 配置 |
| 加入战局返回 `409 no running match` | 当前控制面处于 `IDLE` 空闲状态 | 先通过 Web UI 或 `Invoke-ServerCtl.ps1 start` 开启战局 |
| 排查客户端/服务端运行期日志 | `.clog` 为原生加密格式 | 使用 `tools\Read-Clog.ps1 -Path "<runtime>\game_logs\xxx.clog" -Tail 120` 解密查看 |

---

## 6. 完整大厅模式部署与 Web 管理台（Lobby Bundle，2.63.0.47）

### 6.1 服务端（`wt-aces-lobby-full-v2.63.0-*.zip`，公开版默认零私钥/零本地证书）
- 公开版 `lobby-full` 默认不包含任何私钥或本地证书文件（保留 `lobby/data/certs/.gitkeep`）。从 GitHub 克隆或解压后，首次启动 `Start-LobbyServer.ps1` 会自动在 `lobby/data/certs/` 生成本地 TLS 与 RSA 密钥对；原生启动器/DLL 可通过 `native\build.ps1` 与 `native\build_gui.ps1` 编译。
- 独立开服者首次启动后，将本机新生成的 3 个**公钥**文件（`ca.pem`、`test-rsa-public.pem`、`test-rsa-public.der`，**严禁分发私钥**）复制给玩家放入对应目录的 `lobby/data/certs/` 即可匹配连接。
- 解压到部署机任意目录，本机需备一份只读官方未修改版 War Thunder `2.63.0.47`（`win64\aces.exe` SHA-256 `DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8`）。
- 启动大厅服务端（支持 `-BattleBindIp` / `-BattleAdvertiseIp` 双 IP 转发、`-AdminToken` 管理鉴权与 `-AcesPath` 自定义路径；也可设置环境变量 `WT_LOBBY_ADMIN_TOKEN`）：
  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Start-LobbyServer.ps1" `
    -BattleBindIp "<内网/隧道IP>" -BattleAdvertiseIp "<玩家可达IP>" `
    -AdminToken "<admin-token>" -AcesPath "D:\Program Files (x86)\WarThunder\win64\aces.exe" -NoAutoRegister
  ```
- 浏览器访问内置单页 **大厅 Web 管理台**：`http://<IP>:43173/admin`（或 `/`、`/ui`）
  - 支持查看账号/房间/战局总览、在线战斗玩家踢出（`POST /api/battle/kick`）、蓝/红方结算（`POST /api/battle/settle`）、强停战斗 Host（`POST /api/battle/stop`）、开号/改名及历史战绩。
  - 启用 `-AdminToken` 时，全部管理 API 强制校验 `Authorization: Bearer <token>` 或 `X-API-Token`；`GET /health`、`/public-configs/production/network.blk`、`/admin` 与 `/api/admin/auth-info` 保持公开；`/api/internal/*` 仅放行本机回环或持有令牌的请求；`/account/rename` 仅放行合法玩家 `short_token` 或管理员令牌。
  - **跨公网安全提醒**：公网/VPS 转发部署时务必开启 `-AdminToken` 与 `-NoAutoRegister`。

### 6.2 游玩端（`wt-aces-lobby-client-v2.63.0-*.zip`，约 `409 KB`，零私钥）
- 压缩包仅含启动器、DLL、公共 `ca.pem` 与 RSA 公钥、默认配置与启动脚本，**不含任何私钥文件**（如连接自建新服务端，请用该服务端生成的 `ca.pem`、`test-rsa-public.pem`、`test-rsa-public.der` 替换 `lobby/data/certs/` 下对应公钥）。
- 玩家需自备官方未修改版 **`2.63.0.47`**（请勿双击官方 `launcher.exe` 触发升级）。
- 解压后直接双击 **`tools\Launch-LobbyClient.bat`**（零 Python 依赖，自动记住上次服务器 IP 与 `aces.exe` 路径），或命令行运行：
  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Start-LobbyClient.ps1" -ServerIp "<服务器可达IP>"
  ```
  - 未传 `-AcesPath` 时会自动探测常见 `WarThunder-2.63.0.47` / 官方 / Steam 目录，并在启动前强制核验 `2.63.0.47` SHA-256。
