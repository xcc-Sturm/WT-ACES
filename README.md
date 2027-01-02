# WT-ACES Server

基于 War Thunder 原生 `aces.exe`（Dagor 引擎）的**无渲染权威战斗服务端**与**完整车库大厅元服务器**套件。

项目的核心思路是不从零重写弹道、装甲或伤害模型，而是通过无渲染驱动桩（`drv3d_stub`）与运行期内存注入，直接驱动官方原生 `aces.exe` 在无窗口、无 GPU 环境下作为多人战局权威 Host 运行 **100% 原版弹道物理、3D 装甲网格求交、等效厚度/跳弹、穿后破片散射与内构 DamageModel**；同时配合本地大厅元服务器提供账号持久化、全解锁 3D 车库大厅、自定义房选图、选车重生与战后结算闭环。

> [!IMPORTANT]
> **声明与边界**
> - 本项目仅供**局域网联机实验、网络协议研究与技术学习**使用。
> - 本仓库**不包含**任何官方游戏本体、游戏资产文件（`.vromfs.bin` / `content/`）或服务端私钥证书。
> - **零改盘原则**：严禁修改官方游戏客户端文件与系统 `hosts`；所有运行期日志（`.clog`）、配置写盘（`config.blk`）、缓存与 SQLite 数据库均隔离在各自独立的 `runtime/` 目录中。

---

## 核心特性

### 1. 原生无渲染权威战斗服（Headless Host）
- **零窗口、零 GPU 依赖**：通过挂起启动注入 [wt_aces_headless.dll](native/wt_aces_headless.cpp)（250 槽位 `drv3d_stub`），Host 进程 `0` OS 窗口、`0` 图形 DLL（`d3d11.dll` / `d3d12.dll` / `dxgi.dll` / `vulkan-1.dll` / `opengl32.dll` 均不加载）。
- **低 CPU 占用与稳态长跑**：内置高精度定时器 `--tick-hz 60` 限速（2 人局 Host 单核 CPU 约 `7.8%`，4v4 9 端局约 `15.5%`）；30 分钟连续长稳测试零非预期断连、内存斜率 `+0.003 MB/min`。
- **原版物理与内构同步**：完整保留原版 3D 装甲求交、穿后破片与乘员/内构模块状态同步（实测四号 H 型全部 `196` 个 DM 部件在 Host 与受击客户端之间逐字节一致）。
- **多人韧性与原生结算**：支持 32 槽上限、`5s` 断连自动清理残留载具、同 `uid` 断线重连复用槽位、并发握手隔离、击杀扣票 / 限时结束原生 MPI `0xF055` 胜负结算与自动停服释放端口。

### 2. 完整大厅与 3D 车库闭环（Lobby Mode）
- **单进程三端口大厅元服务器**（[lobby/lobby_server.py](lobby/lobby_server.py)）：集成 HTTPS Auth/Char（`:443`）、HTTP 公共配置/Web 管理台（`:43173`）与 TCP `mgate` 加密 RPC 网关（`:7853`）。
- **SQLite 账号与车库持久化**（[lobby/account_store.py](lobby/account_store.py)）：支持注册/登录/改名、银狮/金鹰/研发点、历史战绩与战后结算幂等回写；默认开放全载具目录（`3,385` 辆商店载具 / `3,529` 辆价格目录 / `819` 个改装件父项 / `78` 项成员组技能），支持改装件研发购装、弹药补充与成员组技能/专家/王牌升级。
- **自定义房间联动战斗服**（[lobby/battle_bridge.py](lobby/battle_bridge.py)）：玩家在官服原生 3D 车库大厅创建自定义房间并选图开战后，服务端自动拉起对应地图的无渲染战斗 Host，注入乘员组 `EconomicState` 支持选车、选重生点、跳车换车重生，并在战局结束后自动回写战绩、重置房间，支持单客户端连续切换地图多局连开。
- **内置单页 Web 管理台**（`http://<IP>:43173/admin`）：零外部前端依赖，支持查看账号/房间/战局遥测、在线踢人、强制蓝/红方结算、强停战斗 Host、账号管理与 `-AdminToken` 鉴权。

### 3. 玩家可视化启动器与零改盘接入
- **原生 WPF 图形启动器**（[native/wt_aces_gui_launcher.cs](native/wt_aces_gui_launcher.cs)）：基于 Windows 内置 .NET Framework 4.x 编译，零第三方依赖，支持服务器地址配置、本地 `aces.exe` 自动探测与 SHA-256 基线核验、分辨率/画质/声音配置。
- **全内存网络重定向**：客户端以 `--role lobby` 启动，在内存中完成 DNS / TLS CA / RSA 公钥重定向，无需修改系统 `hosts` 或替换客户端文件。
- **跨网与转发支持**：支持 `-BattleBindIp` 与 `-BattleAdvertiseIp` 分离，便于搭配局域网、异地组网（Tailscale / ZeroTier / WireGuard / Radmin VPN）或公网端口转发部署。

### 4. 轻量直连控制面模式（可选）
- 若不需要车库大厅，可单独运行纯 Python 标准库编写的直连控制面（[control/](control/)），内置 `62` 张便携陆战地图与 `1,378` 辆载具目录，动态生成零 AI `.blk` 任务并提供 `:18080` Web 管理台与一键直连器。

---

## 系统架构

```mermaid
flowchart LR
    subgraph Client["玩家端 (Windows DX11)"]
        GUI["WT-ACES 启动器<br/>wt_aces_gui_launcher.exe"]
        LClient["aces.exe (--role lobby)<br/>内存重定向 DNS / TLS / RSA"]
        GUI --> LClient
    end

    subgraph Server["服务端主机 (Windows)"]
        subgraph Lobby["lobby_server.py (单进程)"]
            HTTPS["HTTPS :443<br/>Auth / Char / FatBLK"]
            HTTP["HTTP :43173<br/>PubCfg / Web 管理台 / API"]
            MGATE["TCP :7853<br/>mgate 加密 RPC 房间"]
            DB[("SQLite<br/>wt_lobby.sqlite3")]
            HTTPS --- DB
            HTTP --- DB
            MGATE --- DB
        end
        Bridge["battle_bridge.py<br/>战局托管与结算回写"]
        Host["aces.exe (--role host)<br/>wt_aces_headless.dll<br/>无窗口 / 0 GPU DLL / 60Hz"]
        MGATE --> Bridge
        Bridge --> Host
        Host -- "结算回调" --> HTTP
    end

    LClient -- "HTTPS :443 / HTTP :43173" --> HTTPS
    LClient -- "TCP :7853" --> MGATE
    LClient <-- "DaNet UDP :20010<br/>原生物理 / 弹道 / DM 同步" --> Host
```

---

## 环境要求与客户端基线

### 运行环境
- **操作系统**：Windows 10 / 11（64 位）或 Windows Server，含 Windows PowerShell 5.1。
- **Python**（服务端需要，玩家端不需要）：Python 3.10+。
  - 完整大厅模式（`lobby/`）与单元测试（`tests/`）仅依赖一个第三方包：`cryptography`（`pip install cryptography`）。
  - 轻量直连控制面模式（`control/`）仅依赖 Python 标准库。
- **只读客户端基线（必须严格匹配）**：
  - 官方未修改版 War Thunder **`2.63.0.47`**（请勿运行官方 `launcher.exe` 触发自动升级）
  - 文件：`win64\aces.exe`
  - 大小：`138,400,848` 字节
  - SHA-256：`DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8`
  - 注：服务端主机仅需不含高清材质包（`content.hq`）的精简版客户端目录即可完成全部物理与弹道运算。

### 从源码编译要求（仅开发者 / 自行构建时需要）
- **C++ 原生组件**（`wt_aces_headless.dll`、`wt_aces_launcher.exe`）：MinGW-w64 `x86_64-w64-mingw32-g++`（详见 [native/build.ps1](native/build.ps1)）。
- **WPF 图形启动器**（`wt_aces_gui_launcher.exe`）：Windows 自带 `.NET Framework 4.x`（`C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe`，详见 [native/build_gui.ps1](native/build_gui.ps1)）。

---

## 快速开始

### 方式 A：使用 GitHub Releases 预编译包（推荐）

从仓库 **Releases** 页面下载对应版本的压缩包：
- **开服端**：`wt-aces-lobby-full-v2.63.0-*.zip`（完整大厅服务端，**默认零私钥、零本地证书**）
- **玩家端**：`wt-aces-lobby-client-v2.63.0-*.zip`（图形启动器 + 联机组件，**零私钥、不含游戏本体**）

#### 1. 启动服务端
解压 `wt-aces-lobby-full-*.zip`，确认已安装 `cryptography`：

```powershell
pip install cryptography

# 启动大厅服务端（将 IP 与 aces.exe 路径替换为实际值）
powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Start-LobbyServer.ps1" `
  -BattleBindIp "<本机监听IP，如 192.168.1.10>" `
  -BattleAdvertiseIp "<玩家可达IP，公网/组网转发时填写>" `
  -AdminToken "<自定义管理员令牌>" `
  -AcesPath "<你的 WarThunder 2.63.0.47 目录>\win64\aces.exe" `
  -NoAutoRegister
```

- **首次启动自动生成证书与密钥**：程序会自动在 `lobby\data\certs\` 生成本机专属的 TLS 根证书（`ca.pem` / `ca-key.pem`）、服务端证书（`server.pem` / `server-key.pem`）与 RSA 密钥对（`test-rsa-private.pem` / `test-rsa-public.pem` / `test-rsa-public.der`）。
- **浏览器访问 Web 管理台**：`http://<服务端IP>:43173/admin`（启用 `-AdminToken` 后在顶部输入令牌登录管理）。
- **向玩家分发公钥**：将服务端首次生成的 **3 个公钥文件**复制到玩家端的 `lobby\data\certs\` 目录中覆盖（**切勿分发 `*-key.pem` 或 `test-rsa-private.pem`**）：
  - `lobby\data\certs\ca.pem`
  - `lobby\data\certs\test-rsa-public.pem`
  - `lobby\data\certs\test-rsa-public.der`

#### 2. 玩家端接入
将 `wt-aces-lobby-client-*.zip` 解压至任意目录（或直接放到 `WarThunder-2.63.0.47` 游戏目录下），放入上述 3 个公钥文件后任选以下一种方式启动：
- **图形界面（推荐）**：直接运行 `build\wt_aces_gui_launcher.exe`，填写服务器地址与游戏路径后点击启动。
- **批处理一键入口**：双击 `tools\Launch-LobbyClient.bat`（零 Python 依赖，自动记住上次配置）。
- **PowerShell 命令行**：
  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Start-LobbyClient.ps1" `
    -ServerIp "<服务端IP>" `
    -AcesPath "<你的 WarThunder 2.63.0.47 目录>\win64\aces.exe" `
    -Resolution 1920x1080 -Quality medium
  ```

### 方式 B：从源码克隆编译并运行

```powershell
git clone https://github.com/xcc-Sturm/WT-ACES.git
cd WT-ACES
pip install cryptography

# 1. 编译原生注入 DLL、命令行启动器与 WPF 图形启动器（输出到 build\）
powershell -NoProfile -ExecutionPolicy Bypass -File ".\native\build.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File ".\native\build_gui.ps1"

# 2. 核验本地客户端基线版本与 SHA-256
powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Get-ClientInfo.ps1" -Path "<你的目录>\win64\aces.exe"

# 3. 启动本机大厅服务端
powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Start-LobbyServer.ps1" -AcesPath "<你的目录>\win64\aces.exe"
```

### 方式 C：轻量直连控制面模式（无车库大厅）

```powershell
# 启动独立战斗控制面（Web 管理台默认监听 http://<IP>:18080/）
powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Start-ControlPlane.ps1" `
  -BindIp "<服务端局域网IP>" -Port 20010 -ApiHost 0.0.0.0 -ApiPort 18080 -ApiToken "<admin-token>"

# 玩家端一键加入
powershell -NoProfile -ExecutionPolicy Bypass -File ".\tools\Join-Server.ps1" `
  --server http://<服务端局域网IP>:18080 --nick Player1 --resolution 1280x720 --quality medium --sound
```

更完整的部署、跨网安全配置与故障排查请查阅 [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)。

---

## 端口与防火墙清单

| 协议 / 端口 | 用途 | 适用模式 | 说明 |
| :--- | :--- | :--- | :--- |
| `TCP 443` | HTTPS 登录认证与 Char 车库协议 | 大厅模式 | 需放行入站 |
| `TCP 43173` | HTTP 公共配置、Web 管理台与状态 API | 大厅模式 | 公网/跨网部署务必开启 `-AdminToken` |
| `TCP 7853` | `mgate` 加密 RPC 房间与大厅网关 | 大厅模式 | 需放行入站 |
| `UDP 20010` | 原生 Dagor / DaNet 实时战斗同步 | 全部模式 | 战局期间由战斗 Host 绑定，需放行入站 |
| `TCP 18080` | 独立直连控制面 Web UI 与 API | 直连控制面模式 | 仅使用 `Start-ControlPlane.ps1` 时需要 |

---

## 仓库目录结构

```text
WT-ACES/
├── native/          # C++ 无渲染注入 DLL (wt_aces_headless.cpp)、启动器、2.63.0.47 RVA 映射与 C# WPF 图形启动器
├── lobby/           # 完整大厅元服务器 (HTTPS Auth/Char, HTTP PubCfg/Admin UI, TCP mgate, FatBLK, SQLite 账号库, 战局桥接)
├── control/         # 纯标准库独立直连控制面、动态任务生成器与 Web 管理台
├── config/          # 便携陆战地图目录 (62 张) 与载具目录 (1,378 辆)
├── missions/        # 内置零 AI 测试与联机任务 (.blk)
├── tools/           # 启停脚本、客户端基线校验、.clog 解密、价格目录提取、发布打包与自动化验收脚本
├── tests/           # 单元测试套件 (账号/大厅/重生/结算/车库经济/管理鉴权与发布包校验)
├── docs/            # 部署运维手册 (DEPLOYMENT.md) 与早期二进制分析映射
└── LICENSE          # GNU GPLv3 License
```

---

## 测试与发布包构建

```powershell
# 运行全量单元测试（当前 36/36 通过）
python -m unittest discover -s tests -v

# 构建零私钥便携发布包（输出到 dist\ 并生成 manifest.json 逐文件 SHA-256）
python tools/Build-ReleaseBundle.py --version v2.63.0

# 校验解压后的发布包完整性
python tools/Build-ReleaseBundle.py --verify-dir "<解压目录>"
```

---

## 开发与验证进度

| 阶段 | 核心内容 | 状态 | 验证摘要 |
| :--- | :--- | :--- | :--- |
| **A 阶段**（A0–A5.3） | 无渲染核心、双端同步、原生 3D 装甲/内构受击、战局生命周期、本机 LAN 路径与 30 分钟长稳 | ✅ 本机通过 | 0 窗口 / 0 GPU DLL / 0 异常；`196` 部件字节级一致；30 分钟长稳斜率 `+0.003 MB/min`；连续 3 局同端口重建同步误差 `<= 0.02m` |
| **B 阶段**（B1–B3） | `60 Hz` 限速 CPU 治理、断连 `5s` 清理与重连复用、Host 强杀容灾、4v4 多人扩展与原生胜负结算 | ✅ 本机通过 | Host 单核 CPU `311.8% -> 7.8%`；4v4 9 端同步 `<= 0.02m`；击杀扣票与限时结算 `PASS` |
| **C 阶段**（C1–C4） | 直连控制面、62 图/1,378 车动态生成、客户端直连与中场切屏修复、Web 管理台与发布打包 | ✅ 本机通过 | 公开加入/管理鉴权隔离、对局→车库渲染连拍与重定位解压实测全 `PASS` |
| **D 阶段**（D1–D4） | 零改盘大厅元服务器、SQLite 账号与全载具车库持久化、自定义房选车重生/键鼠操控、战后结算回写与连续多局 | ✅ 本机通过 | `SendInput` 真人操控、跳车换车重生、跨局银狮/RP 结算回写与重启持久化全 `PASS` |
| **版本同步**（U0–U4） | 同步迁移至官方 **`2.63.0.47`**、新旧载具改装件/弹药/成员组升级持久化、大厅 Web 管理台与 WPF 图形启动器 | ✅ 本机通过 | 全量单测 `36/36 OK`，A5.1/A3 回归与自定义房实机测试全 `PASS` |
| **A5.2b 跨物理机终验** | 多台独立物理 PC 实测局域网防火墙、真实网卡、RTT、时钟偏差、丢包/乱序与多局轮换 | ⏸️ 暂缓 | 待第二台物理电脑可用后执行（单机多进程实测不等同于跨物理机终验通过） |

---

## 文档与许可证

- 详细部署与运维手册：[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)
- 开源协议：[GNU General Public License v3.0 (GPLv3)](LICENSE)
