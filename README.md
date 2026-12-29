# WT ACES Server

独立预研项目，目标是让 `aces.exe` 作为局域网多人战局的无渲染权威模拟进程。项目从 2026-12-13 开始，独立于 `wt-server`，不依赖原项目的代码、配置、数据库或密钥。

## 当前进度（2026-12-26）

- **当前运行基线**：官方未修改版 **`2.63.0.47`**（`D:\Program Files (x86)\WarThunder\win64\aces.exe`，`138,400,848` B，SHA-256 `DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8`）；全载具目录 `3,385` 辆、价格目录 `3,529` 辆、改装件父项 `819` 个、成员组技能元数据 `4` 档技能点包 / `17` 分类 / `78` 项技能、便携陆战地图 `62` 张 / 陆战载具目录 `1,378` 辆
- **已完成**：**`20` 项 + 版本同步 `U0–U4`**（**A0–A5.1、A5.2a、A5.3、B1–B3、C1–C4、D1–D4** 与 **`2.63.0.47` 同步迁移 `U0–U4`、车库经济/成员组补强及大厅 Web 管理台/发布包** 全部实测 `PASS`；单元测试 `35/35 OK`、A5.1/A3 2 轮全量回归 `PASS`、`U3c` 自定义房重生与纯 `SendInput` 操控 `5/5 PASS`、车库新旧载具改装件/弹药与成员组升级实测通过，目标 `aces.exe` 与 `hosts` SHA-256 零变化）
- **暂缓等待硬件**：**`1` 项**（**A5.2b 跨物理机局域网验证**，待第二台物理电脑可用后执行；当前全部结果均为本机多进程实测，不等同于跨物理机通过）
- **待开发**：**`0` 项**（本机全链路开发与闭环验收已全部收口，剩余仅 **A5.2b 跨物理机终验**）

### 开发流程与进度总表

| 阶段 | 子项 | 核心目标与交付物 | 状态 | 实测结论与本地证据 |
| --- | --- | --- | --- | --- |
| A 阶段<br>无渲染核心与本机基线 | A0 环境与基线固化 | 只读勘察 `aces.exe` 指纹、依赖与目录边界，建立零修改红线与清理/指纹脚本 | ✅ 已完成 | 基准 `2.61.0.64` / `134,901,760` B / SHA-256 全程零变化（[Get-ClientInfo.ps1](tools/Get-ClientInfo.ps1)、[Test-Cleanup.ps1](tools/Test-Cleanup.ps1)） |
| A 阶段 | A1 无渲染运行 | 注入 `wt_aces_headless.dll`，阻塞窗口/GPU 初始化并驱动任务加载与模拟时钟推进 | ✅ 已完成 | Host 0 OS 窗口、0 受监测图形 DLL、0 异常，`mission_time` 连续推进（[当前探测报告](runtime/a1-probe/a1-probe-report.json)） |
| A 阶段 | A2 双客户端 | 权威端网络握手、`NetRole=5` 角色修正、消除 `isolatedMode`、无头三端与双 DX11 窗口联调 | ✅ 已完成 | 错时操控零串控，三端同步误差 `0.0000–0.0203m`（[Host 报告](runtime/a2-vis-host/a1-probe-report.json)、[双窗口截图](runtime/a2-vis-host/dual_clients_desktop.png)） |
| A 阶段 | A3 静态目标受击 | 零 AI 静态目标实弹开火，核验原生 3D 装甲求交、穿后破片与内构 DM 同步 | ✅ 已完成 | 首测及重建后复测，`Host↔Peer2` 全部 `196` 部件 `hpFixed` 逐字节一致，三端击毁同步（[首次报告](runtime/dmg-run1-host/a1-probe-report.json)、[复测报告](runtime/dmg-run2-host/a1-probe-report.json)） |
| A 阶段 | A4 战局生命周期 | 双端退出后 0 玩家持续推进；停服释放 UDP `20010` 并同端口重建新局 | ✅ 已完成 | 0 玩家净推进 `+32.183s`，同端口重建同步误差 `0.0030–0.0078m`（[退出标记](runtime/lc-host/zero_player_marker.json)、[时钟日志](runtime/lc-host/headless.log)、[重建报告](runtime/lc-rebuild-host/a1-probe-report.json)） |
| A 阶段 | A5.0 基础观测与准入 | `.clog` 截断治理（`0.606–0.753 MiB`）、`onDisconnect` 与连接/残留拆分、5s `metrics.jsonl`、便携任务路径 | ✅ 已完成 | `CLOSED/LOST` 准确分离、34 条 5 秒采集与端口清理、跨目录加载 `0.0000m`（[A5.0.1](runtime/a50-1-host/a1-probe-report.json)、[A5.0.2](runtime/a50-2-host/metrics.jsonl)、[A5.0.3](runtime/a50-3-host/metrics.jsonl)、[A5.0.4](runtime/a50-4-host/a1-probe-report.json)） |
| A 阶段 | A5.1 本机回归基线 | 固化“主流程 + 双断开 + 0 玩家 + 同端口重建 + A3 受击 + 分层环境快照”回归脚本 | ✅ 已完成（持续回归） | 连续 2 轮 + 历次迭代后置回归全 `PASS`，稳态误差 `0.0000–0.0194m`（[批次汇总](runtime/a51-runs/a51-20261214-161801-batch-summary.json)、[第 1 轮](runtime/a51-runs/a51-20261214-161801-r1/run_summary.json)、[第 2 轮](runtime/a51-runs/a51-20261214-161801-r2/run_summary.json)、[最新回归](runtime/a51-runs/a51-20261225-195837-r1/run_summary.json)） |
| A 阶段 | A5.2a 单机 LAN 路径 | 实绑真实网卡 `WLAN 2` `10.149.172.5:20010`（非回环），主流程 + 双断开 + 重建 + 双 DX11 窗口 | ✅ 已完成（本机口径） | `LocalAddress=10.149.172.5`，稳态误差 `0.0050–0.0207m`（[A5.2a 汇总](runtime/a52a-runs/a52a-20261215-201629/run_summary.json)、[实时端点](runtime/a52a-runs/a52a-20261215-201629/phase1-lan-main/live-udp-endpoint.json)、[环境核对](runtime/a52a-runs/a52a-20261215-201629/env_diff.json)） |
| A 阶段 | A5.2b 跨物理机 LAN 验证 | 独立 Host PC + 外部 Peer PC 实测防火墙、真实网卡、RTT、时钟偏差、丢包/乱序与双端实操 | ⏸️ 暂缓 | 待第二台物理电脑可用后执行（单机多进程不替代跨物理机通过） |
| A 阶段 | A5.3 30 分钟长稳与重建 | 基于 `WLAN 2` 完成 30 分钟双端长稳 + 连续 3 局同端口重建 | ✅ 已完成（本机口径） | 在线 `1819.703s`（0 非预期断连，Host 内存斜率 `+0.00315 MB/min`，`.clog 2.889 MiB`）+ 3 局重建 `0.0177–0.0194m`（[A5.3 汇总](runtime/a53-runs/a53-20261215-203101/run_summary.json)、[A5.3 报告](runtime/a53-runs/a53-20261215-203101/run_summary.md)、[Host 曲线](runtime/a53-runs/a53-20261215-203101/part1-endurance-30m/host/metrics.jsonl)、[环境核对](runtime/a53-runs/a53-20261215-203101/env_diff.json)） |
| B 阶段<br>工程化与核心多人能力 | B1 帧率限速与 CPU 治理 | 无渲染默认 `60 Hz` 高精度定时器限速（`--tick-hz`，`--windowed` 保持 `0`）+ DX11 `daskies` 守卫 | ✅ 已完成 | Host 单核 CPU `311.81% → 7.77%`（`-97.51%`）；`60 Hz` 下 A5.1/A3 与 A5.2a 均 `PASS`（[B1 对比报告](runtime/b1-runs/b1-20261220-153855/b1_benchmark_summary.md)、[60Hz A5.1](runtime/a51-runs/a51-20261220-154532-r1/run_summary.json)、[60Hz A5.2a](runtime/a52a-runs/a52a-20261220-162748/run_summary.json)） |
| B 阶段 | B2 断连清理、重连与容灾 | `5s` 自动清理残留实体（`--disconnect-cleanup-sec`）、线程安全 4 优先级 `0x60` 槽位复用、并发握手与 Host 强杀自退 | ✅ 已完成 | 3 端 `0ms` 并发握手无冲突、同 `uid` 重连复用 `pid=1`、Host 强杀后双无头 Peer 自退并同端口重建（[B2 报告](runtime/b2-runs/b2-20261220-165850/run_summary.md)、[B2 汇总](runtime/b2-runs/b2-20261220-165850/run_summary.json)、[后置 A5.1/A3](runtime/a51-runs/a51-20261220-172016-r1/run_summary.json)） |
| B 阶段 | B3 多人扩展与战局自然结算 | Host + 8 Peer `4v4`（32 槽上限）、实弹击杀扣票与 `timeExpires` 限时结算、原生 MPI `0xF055` 胜负广播与自动退出 | ✅ 已完成 | `4v4` 9 端同步 `<= 0.0200m`（Host `15.53%` CPU / `60.0 Hz` / `899.61 MB`），击杀与限时结算均 `PASS`（[B3 报告](runtime/b3-runs/b3-20261220-215845/run_summary.md)、[B3 汇总](runtime/b3-runs/b3-20261220-215845/run_summary.json)、[后置 A5.1/A3](runtime/a51-runs/a51-20261220-220620-r1/run_summary.json)） |
| C 阶段<br>控制面、配置化与接入闭环 | C1 服务端控制面与运维 API | 零依赖 Python stdlib HTTP/CLI 守护进程（`control/`）、无期限常驻、`live_state.json`、`enet_peer_disconnect` 踢人、在线切图与自动轮换 | ✅ 已完成 | 鉴权隔离、原生踢人、在线切图与结算自动轮换均 `PASS`（[C1 报告](runtime/c1-runs/c1-20261220-223310/run_summary.md)、[C1 汇总](runtime/c1-runs/c1-20261220-223310/run_summary.json)、[后置 A5.1/A3](runtime/a51-runs/a51-20261220-223650-r1/run_summary.json)） |
| C 阶段 | C2 多地图/多任务与载具配置化 | 只读提取 `61` 陆战地图 / `1355` 载具 / `6` 预设，动态生成零 AI 便携 `.blk` 并集成控制面；全模式 `daskies` 守卫 | ✅ 已完成 | 东欧 `Panther D vs T-34-85`（`0.0085m`）与柏林在线切图限时结算均 `PASS`（[C2 报告](runtime/c2-runs/c2-20261220-225543/run_summary.md)、[C2 汇总](runtime/c2-runs/c2-20261220-225543/run_summary.json)、[后置 A5.1/A3](runtime/a51-runs/a51-20261220-225858-r1/run_summary.json)） |
| C 阶段 | C3 客户端接入闭环与切换渲染修复 | 免 Token 公开加入接口 `/api/join-info` 与 `/api/join`、一键直连 CLI + `tkinter` GUI、`--sound`/`--quality`、窗口端结算透传与 3D 车库渲染、**沙盒重定向 `offline/local-play.blk` 修复中场切屏加载画面** | ✅ 已完成 | GUI 冒烟、公开加入鉴权、实机画面、**对局→车库 4 帧连拍**与 3D 车库均 `PASS`（0 异常 0 `.dmp`，[C3 汇总](runtime/c3-runs/c3-20261220-234821/run_summary.json)、[入局加载截图](runtime/c3-runs/c3-20261220-234821/c3_dx11_loading_enter.png)、[实机截图](runtime/c3-runs/c3-20261220-234821/c3_dx11_ingame.png)、[中场切换帧](runtime/c3-runs/c3-20261220-234821/c3_dx11_transition_1.png)、[结算车库截图](runtime/c3-runs/c3-20261220-234821/c3_dx11_debriefing.png)、[后置 A5.1/A3](runtime/a51-runs/a51-20261220-235156-r1/run_summary.json)） |
| C 阶段 | C4 联机部署打包与交付收尾 | 路径可移植化、内置零依赖单页 Web 管理台、局域网自检与防火墙脚本、Full/Client 发布包（含 `manifest.json` SHA-256 校验）、运维手册与一键验收脚本 | ✅ 已完成 | 自检、重定位解压校验、Web UI（`200 text/html` 无泄漏）及解压包双端实测（`0.0059m/0.0075m`、`0` 异常）全 `PASS`，后置 A5.1/A3 回归 `PASS`（[C4 汇总](runtime/c4-runs/c4-20261221-133522/run_summary.json)、[部署手册](docs/DEPLOYMENT.md)、[发布清单](dist/latest_release.json)、[后置 A5.1/A3](runtime/a51-runs/a51-20261221-133700-r1/run_summary.json)） |
| D 阶段<br>大厅融合与官方体验闭环 | D1 零改盘大厅客户端与元服务器 | 复用 `wt-server` 的 `2.61` Auth/Char/`mgate` 栈整合为单进程 [lobby_server.py](lobby/lobby_server.py)；新增 `--role lobby`，全内存重定向 DNS/TLS/RSA/原版 VROMFS 并解锁 `disableNetwork`/`offlineConfigs`，**零改盘** `E:\WTX` 与 `hosts` 进入官服 3D 车库大厅 | ✅ 已完成 | `11/11` 全 `PASS`：`pubcfg=2` → `login=1` → `char=89` → `mgate_logins=1`（7 类大厅 RPC），0 TLS 错误 / 0 WTX 报错 / 0 异常 / 环境哈希不变（[D1 汇总](runtime/d1-runs/d1-20261221-144448/run_summary.json)、[登录截图](runtime/d1-runs/d1-20261221-144448/d1_login.png)、[3D 车库截图](runtime/d1-runs/d1-20261221-144448/d1_hangar.png)、[后置 A5.1/A3](runtime/a51-runs/a51-20261221-144615-r1/run_summary.json)） |
| D 阶段 | D2 账号持久化与房间联动 | 纯 Python FatBLK v1/`0x4C` LZ4 编解码器（[fatblk.py](lobby/fatblk.py)）、SQLite 账号注册/验证与全解锁车库/乘员组持久化（[account_store.py](lobby/account_store.py)）；`mrooms.start_session` 通过 [battle_bridge.py](lobby/battle_bridge.py) 自动拉起对应地图无渲染 Host 并下发 `sessionId` + 16 字节 `room_key` + `connect-allowed` | ✅ 已完成 | 单测 `8/8 OK`（[test_d2_lobby.py](tests/test_d2_lobby.py)），实机 `10/10 PASS`（`1,388` 辆载具、`99,999,999` SL / `999,999` GE、`hangar∩unitResearch=0`、重启持久化、`27.52s` 自动拉起 `eastern_europe` Host、离房自动停服释放 `20010`，[D2 汇总](runtime/d2-runs/d2-20261221-150828/run_summary.json)、[3D 车库截图](runtime/d2-runs/d2-20261221-150828/d2_hangar.png)、[后置 A5.1/A3](runtime/a51-runs/a51-20261221-151017-r1/run_summary.json)） |
| D 阶段 | D3 选车、重生点与真人键鼠操控 | 无渲染 Host `--respawn-mode` 注入乘员组 `EconomicState`（`0x5801/0xB0B7`）与原生 `RespawnBase`，按标准 `IN_RESPAWN` 响应选车/选点/换车重生，纯 Win32 `SendInput` 验收真人 WASD + 鼠标瞄准开火 + 原生 HUD / X-Ray | ✅ 已完成 | 单测 `14/14 OK`（[test_d3_respawn.py](tests/test_d3_respawn.py)）；实机 `5/5 PASS`（`us_m2a4` 波兰 `c6` 出车、WASD 位移 `9.585m`、`awish_delta=333.92`、`rx_fire=4`、X-Ray 透视、`J` 跳车换 `us_lvt_a_1` 二次行驶 `15.226m`，Host `0` 窗/`0` GPU DLL/`0` 异常，[D3 汇总](runtime/d3-runs/d3-accept-20261225-193457/run_summary.json)、[重生界面](runtime/d3-runs/d3-accept-20261225-193457/d3_respawn_screen.png)、[战局 HUD](runtime/d3-runs/d3-accept-20261225-193457/d3_inflight_hud.png)、[X-Ray](runtime/d3-runs/d3-accept-20261225-193457/d3_xray_hud.png)、[换车二次出车](runtime/d3-runs/d3-accept-20261225-193457/d3_second_tank_hud.png)、[后置 A5.1/A3](runtime/a51-runs/a51-20261225-193749-r1/run_summary.json)） |
| D 阶段 | D4 战后结算回写与多局闭环 | 无渲染 Host 战绩统计与原生 `endFinally` / `0xF055` 结算、SQLite 幂等回写银狮/研发点/胜负与 `/char` 即时刷新、退服重置房间并支持单客户端连续切换地图连开多局 | ✅ 已完成 | 单测 `18/18 OK`（[test_d4_settlement.py](tests/test_d4_settlement.py)）；实机连续两局 `5/5 PASS`（第 1 局波兰胜利 `9.326m` → 结算页 → 退回大厅刷新银狮 `100,005,699` → 同客户端无缝进第 2 局东欧行驶 `23.391m` 败北结算 → 重启重开 SQLite 持久化 `2` 局/`1 胜 1 负`/`100,008,399 SL`/`2,520 RP`，两局 Host 均 `0` 窗/`0` GPU DLL/`0` 异常，[D4 汇总](runtime/d4-runs/d4-accept-20261225-195458/run_summary.json)、[胜利横幅](runtime/d4-runs/d4-accept-20261225-195458/d4_match1_banner.png)、[结算页](runtime/d4-runs/d4-accept-20261225-195458/d4_match1_debrief.png)、[退回大厅](runtime/d4-runs/d4-accept-20261225-195458/d4_match1_hangar_return.png)、[第2局东欧实战](runtime/d4-runs/d4-accept-20261225-195458/d4_match2_inflight.png)、[后置 A5.1/A3](runtime/a51-runs/a51-20261225-195837-r1/run_summary.json)） |
| 终验阶段<br>版本同步 | U0–U4 同步升级至 `2.63.0.47` | 切换官方未修改版 `D:\Program Files (x86)\WarThunder\win64\aces.exe`（`2.63.0.47`）：更新 `rva_263_0_47.h`、DX11 `Driver3dDesc*` ABI、`BaseTexture` vtable[8]、DaNet 包 ID `+3` 偏移（`0x5A/0x5B/0x63/0x66`）、`0x4657` 协议号、`OpenMutexA`/`CreateMutexA` 多开隔离、`RVA_WORLD_AIM_TARGET=0x8059780`、`dm_data->parts/pcount=+0x4A8/+0x4B0`、`MPlayer::respawnBaseId=0xC10`、`.clog` 密钥 `0x7244140` 与资产目录；补充 `Build-PriceCatalog.py` 重建 `cln_get_price_ex.bin`（`3,529` 载具）、`mod_children.json`（`819` 父项）与 `crew_skills.json`（`78` 技能），接入 `cln_purchase_skill_points` / `cln_upgrade_crew` / `cln_specialize_crew` 成员组升级持久化 | ✅ 已完成 | 单元测试 `32/32 OK`；A5.1/A3 2 轮回归 `overall_pass=True`（`gm_on_hit=79/78`，四号 H `196` 部件三端一致，`env_pass=True`，[批次汇总](runtime/a51-runs/a51-20261226-024326-batch-summary.json)）；`U3c` 自定义房重生与纯 `SendInput` 操控 `5/5 PASS`（`us_m2a4` 位移 `8.84m` / `awish_delta=1.11` / `rx_fire=2` / `J` 跳车换 `us_lvt_a_1` 行驶 `14.18m`，[U3c 汇总](runtime/d3-runs/d3-accept-20261226-030844/run_summary.json)）；车库新旧载具改装件/弹药与成员组升级实测无新问题 |
| 终验阶段<br>跨物理机收口 | A5.2b 跨机终验 | 使用交付包在多台物理 PC 上实测控制面发房、外部接入、防火墙、LAN RTT、时钟偏差、同步误差 `<= 0.20m` 与多局轮换 | ⏸️ 待第二台电脑 | 完成后升级为“跨物理机局域网联机正式通过” |

## 快速上手

```powershell
# 1. 启动控制面守护进程（示例：绑定局域网网卡 10.149.172.5:20010，控制面监听 18080）
powershell -NoProfile -ExecutionPolicy Bypass -File "E:\GPT Work\wt-aces-server\tools\Start-ControlPlane.ps1" -BindIp 10.149.172.5 -Port 20010 -ApiHost 0.0.0.0 -ApiPort 18080 -ApiToken "<admin-token>"

# 2. 通过运维 CLI 查看状态 / 生成并启动对局
powershell -NoProfile -ExecutionPolicy Bypass -File "E:\GPT Work\wt-aces-server\tools\Invoke-ServerCtl.ps1" --api-url http://127.0.0.1:18080 --token "<admin-token>" status

# 3. 玩家端：打开图形界面一键直连器（零依赖 tkinter GUI）
powershell -NoProfile -ExecutionPolicy Bypass -File "E:\GPT Work\wt-aces-server\tools\Start-ClientLauncher.ps1"

# 4. 玩家端：或通过命令行一键接入（自动拉取加入凭据并校验 SHA-256）
powershell -NoProfile -ExecutionPolicy Bypass -File "E:\GPT Work\wt-aces-server\tools\Join-Server.ps1" --server http://10.149.172.5:18080 --nick Player1 --resolution 1280x720 --quality medium --sound

# 5. D1–D4 零改盘完整大厅模式（SQLite 账号/全解锁 3D 车库/选车重生/结算回写/连续多局）
powershell -NoProfile -ExecutionPolicy Bypass -File "E:\GPT Work\wt-aces-server\tools\Start-LobbyServer.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File "E:\GPT Work\wt-aces-server\tools\Start-LobbyClient.ps1" -ServerIp 127.0.0.1 -Resolution 1280x720 -Quality medium
```

## A5 阶段规划与进度

按 **A5.0 → A5.1 → A5.2a → A5.3** 推进本机与网络路径验证，**A5.2b（跨物理机局域网验证）** 暂缓至获得第二台电脑后执行（不将单机多进程结果等同于跨机通过）。

### A5.0 前置基础补强（已通过）
1. **A5.0.1 无头 `.clog` 60 MiB 截断治理（已通过）**：65s Host 实测 `.clog = 0.606 MiB`（`635,454` B），零 `strmQuota=-513M+512M` 刷屏，零异常零 `.dmp`。
2. **A5.0.2 断开事件 Hook、连接/残留拆分与双退出模式（已通过）**：实测捕获 `pid=1` 正常退出 `DC_CONNECTION_CLOSED`（`reason=1`）与 `pid=2` 强杀超时 `DC_CONNECTION_LOST`（`reason=0`），`active_connected_clients`（`0→2→1→0`）与 `residual_world_units`（`0→2`）准确分离。
3. **A5.0.3 长周期时间序列采集与清理核验（已通过）**：165s Host 产出 34 条 5 秒 `metrics.jsonl` 采样、`mission_time_samples = 142`，停服后 `Test-Cleanup.ps1` 验证零进程零端口占用。
4. **A5.0.4 跨机任务路径兼容（已通过）**：`mission_desc.blk` 写入便携 `mis_file:t="wt_aces_missions/a2_poland_tanks.blk"`，Host 先后从两独立目录加载并核对稳态同步 `0.0000m`。

### A5.1 固化本机回归流程（已通过）
- **连续 2 轮完整回归均 `PASS`**：[a51-20261214-161801-batch-summary.json](runtime/a51-runs/a51-20261214-161801-batch-summary.json)（[第 1 轮](runtime/a51-runs/a51-20261214-161801-r1/run_summary.json)、[第 2 轮](runtime/a51-runs/a51-20261214-161801-r2/run_summary.json)），每轮依次通过联机与 Peer 双断开主流程（0 玩家推进 `+43.98s` / `+40.598s`）、同端口 `20010` 重建、A3 静态受击（`Host ↔ Peer2` 196 部件逐字节一致、三端击毁同步）以及分层环境快照比对（`env_check_pass = true`，仅白名单目录 `binary.2.61.0` 与 `vpacks` 的 `mtime` 触碰）。

### A5.2 局域网路径与跨机验证（拆分推进）
- **A5.2a 单机局域网路径验证（已通过）**：
  - 已在本机 `WLAN 2`（`10.149.172.5:20010`）完成验证（[a52a-20261215-201629/run_summary.json](runtime/a52a-runs/a52a-20261215-201629/run_summary.json)）：实时 `Get-NetUDPEndpoint` 核验 `LocalAddress = 10.149.172.5`（非回环）；覆盖主流程与双断开（`pid=1 CLOSED` / `pid=2 LOST`，0 玩家推进 `+47.294s`，稳态误差 `0.0207m` / `0.0050m`）、同端口 `20010` 重建（`0.0200m`）及双 DX11 窗口客户端接入（`0.0182m`）；全阶段停服清理 `cleanup_pass = true`、`env_check_pass = true`。
  - **验收结论口径**：**“单机多进程及本机 LAN 路径验证通过；跨物理机局域网联机待执行”**（不等同于跨物理机验证）。
- **A5.2b 跨物理机局域网验证（暂缓，待另一台电脑可用后执行）**：
  - **部署前置**：Host 独占一台 PC（绑定局域网地址并放行 UDP `20010`），两个 Peer 运行在其他物理 PC 上；运行前核验各机 `aces.exe`（`2.61.0.64`）与任务文件 SHA-256 一致，实测检查 Windows 防火墙、真实网卡绑定、局域网 RTT（min/avg/max）、跨机时钟偏差（`clock_offset_ms`）、UDP 丢包与乱序及跨机资源一致性。
  - **跨机核对**：完成跨机无头自动化核对（双场景单端退出、三端稳态误差 `<= 0.20m`、0 玩家推进 `>= 30s`）与跨机双 DX11 窗口客户端输入/画面实操（不重复跑 A3 受击子项）。

### A5.3 持续运行与重复开局（本机 LAN 路径已通过）
- **实测结果（`PASS`）**：基于本机真实局域网地址 `WLAN 2`（`10.149.172.5:20010`）通过 [Invoke-A53Endurance.ps1](tools/Invoke-A53Endurance.ps1) 完成完整长稳与重复开局验证（[a53-20261215-203101/run_summary.json](runtime/a53-runs/a53-20261215-203101/run_summary.json)、[run_summary.md](runtime/a53-runs/a53-20261215-203101/run_summary.md)），本阶段未重复跑 A3 受击子项：
  - **1 次 30 分钟持续联机**（`part1-endurance-30m`，使用 60 分钟时限任务 [a53_poland_endurance.blk](missions/a53_poland_endurance.blk)）：
    - **连通性与仿真时钟**：双端持续在线 `1819.703s`（357 条连续 5s 采样全程 `active=2` 且 `mp_state=7`），`unexpected_disconnect_count = 0`（仅末段 2 条优雅退出 `DC_CONNECTION_CLOSED`）；仿真时钟单调推进 `1904.479s`，无卡死（`stall=0`）；开局稳态同步最大误差 `0.0207m`。
    - **Host 私有内存趋势**（5s 采样，前 10 分钟预热，10–30 分钟稳态窗共 234 点）：`W1 (10–20m) = 866.604 MB`、`W2 (20–30m) = 866.634 MB`，均值差 `+0.030 MB <= 64.0 MB`；线性斜率 `+0.00315 MB/min <= 2.0 MB/min`；4 个 5 分钟窗净增依次为 `+0.01 / 0.00 / +0.02 / 0.00 MB`（无连续 3 窗 `> 25 MB`），3 项内存判据全部通过（按 `mp_state==7` 锚点复核同样通过，斜率 `+0.00301 MB/min`）。
    - **全局底线与日志**：Host `win=0`、0 受监测图形 DLL；三端 `exception_count = 0`、`.dmp = 0`、`exit_code = 0x00000000`；`.clog` 体积为 Host `2.889 MiB` / Peer1 `3.011 MiB` / Peer2 `3.045 MiB`（远低于 60 MiB 截断上限，且 `strmQuota=-513M+512M = 0`）；停服清理 `cleanup_pass = true`。
  - **连续 3 局同端口（`20010`）正常停服重建**（`part2-rebuild-1..3`）：3 局均成功绑定 `10.149.172.5:20010` 并双端接入，稳态同步误差分别为 `0.0194m`、`0.0177m`、`0.0188m`（均 `<= 0.05m`），全部 9 个进程零异常优雅退出（Host `.clog 0.676–0.713 MiB`），每局停服后 `cleanup_pass = true`（0 残留进程、UDP `20010` 释放）。
  - **环境与基准核对**：`env_check_pass = true`（[env_diff.json](runtime/a53-runs/a53-20261215-203101/env_diff.json)），仅白名单目录 `binary.2.61.0` 与 `vpacks` 的 `mtime` 触碰；`E:\WTX\win64\aces.exe` SHA-256 保持基准值不变。
- **验收结论口径**：**“本机 LAN 路径长稳通过；待 A5.2b 具备第二台电脑后补跨机复核”**。

## B 阶段进展

### B1 无渲染帧率限速与 CPU 治理（已通过）
- **根因定位**：无渲染 stub 中 `d3di::update_screen`（slot 114）直接 `return 1`，导致主循环以 `~6,755–9,256 Hz` 空转，2 人局 Host/Peer 单核 CPU 高达 `~300–316%`。
- **改动**：在 [wt_aces_launcher.cpp](native/wt_aces_launcher.cpp) 与 [wt_aces_headless.cpp](native/wt_aces_headless.cpp) 新增 `--tick-hz`（无渲染默认 `60 Hz`，`0` 不限速；`--windowed` DX11 客户端保持 `0` 不干预），基于 `CreateWaitableTimerExW`（高精度定时器）在 `detour_act_scene` 末尾做无漂移限速，并在 `metrics.jsonl` 追加 `act_scene_hz` 与 `tick_hz_target`。
- **三档 A/B 对比（[b1-20261220-153855/b1_benchmark_summary.md](runtime/b1-runs/b1-20261220-153855/b1_benchmark_summary.md)）**：

| 档位 | Boot(s) | Host Hz (mean/p95/max) | Host 单核 CPU% (mean/p95/max) | Peer1/Peer2 单核 CPU% | `.clog` (MiB) | 同步误差(m) |
| --- | ---: | --- | --- | ---: | ---: | ---: |
| `hz-0`（基线） | 27.16 | `9255.62` / `11541.18` / `11636.13` | `311.81%` / `334.73%` / `337.59%` | `316.37%` / `309.32%` | `0.719` | `0.0194` |
| **`hz-60`（默认）** | **20.48** | **`60.00` / `60.21` / `60.22`** | **`7.77%` / `12.11%` / `20.64%` (`-97.51%`)** | **`4.70%` / `9.61%`** | **`0.553`** | **`0.0194`** |
| `hz-30` | 20.49 | `30.00` / `30.01` / `30.10` | `6.07%` / `8.07%` / `9.94%` | `7.28%` / `6.26%` | `0.551` | `0.0154` |

- **DX11 加载竞态修复**：`60 Hz` 释放 CPU 后在 A5.2a 首测（失败现场保留于 [a52a-20261220-155256](runtime/a52a-runs/a52a-20261220-155256/run_summary.json)）暴露出 DX11 `Peer1W` 在后台 `$09` 线程完成 `initing daskies` 前调用 `RVA 0x1717210` 解引用空指针 `[0x809DAF8]+0xC` 的竞态；已仅对 `g_windowed_mode` 增加 `RVA 0x1717210` 最小空指针守卫（保留 `WorldRenderer::render` 原生初始化路径）。同时确认双 `800×600` 居中窗口重叠会触发 `DXGI_STATUS_OCCLUDED`（`occluded=1/1`），已在 [Invoke-A52aLanPath.py](tools/Invoke-A52aLanPath.py) 将 `dx11_render_resumed` 记为观测字段。
- **全量回归结果**：
  - `60 Hz` **A5.1 回归**（[a51-20261220-154532-r1/run_summary.json](runtime/a51-runs/a51-20261220-154532-r1/run_summary.json)）：`PASS`（`phase1=0.0146m`、`phase2=0.0147m`、`phase3` A3 受击 `gm_on_hit=74`、`Host↔Peer2` 196 部件 `[196,44,9]` 逐字节一致、三端击毁同步、`env_check_pass=true`）。
  - `60 Hz` **A5.2a 回归**（[a52a-20261220-162748/run_summary.json](runtime/a52a-runs/a52a-20261220-162748/run_summary.json)）：`PASS`（`phase1 w1=0.0146m/w2=0.0000m`、0 玩家 `+48.8s`；`phase2=0.0146m`；`phase3` 双 DX11 窗口接入 `0.0182m`，`dx11_render_resumed={peer1w:false(occluded), peer2w:true}`，零异常、`cleanup_pass=true`、`env_check_pass=true`）。

### B2 断连残留清理、重连槽位复用与 Host 强杀恢复（已通过）
- **原生改造**（[wt_aces_launcher.cpp](native/wt_aces_launcher.cpp)、[wt_aces_headless.cpp](native/wt_aces_headless.cpp)）：
  - 新增 `--disconnect-cleanup-sec`（默认 `5s`）：主线程 `detour_act_scene` 在断连超时后执行 `DISCONNECT_CLEANUP`，调用原生 `Unit::setDelayed(1)`（`RVA 0x0B0BC80`）+ `MPlayer::setState(NOT_EXISTS)`（`RVA 0x05989E0`）并清除 `pl+0x90 & 0x100`，同步将 `residual_world_units` 口径收敛为未延迟活跃单位。
  - 在 `g_host_mp_cs` 下实现线程安全 4 优先级 `0x60` 槽位分配器（同 `conn_id` → 同 `uid` JIP 重连复用并清 `pl+0x90 & 0x100` 以触发 `srvDoStartLoading` → 未使用预设单位槽位 → 离线预设槽位 → 任意离线槽位 → `SERVER_FULL`）。
  - 无头 Peer 在 `detour_net_observer_on_disconnect` 捕获 `DC_CONNECTION_LOST` 后置位 `g_peer_host_lost_stop` 并跳过 `mp_on_disc`，由主线程刷盘后调用原生 `quit_game(0, NULL)` 优雅自退，避免返回无头机库触发 `0x51764A7` 崩溃。
- **三场景韧性验证**（[Invoke-B2Resilience.ps1](tools/Invoke-B2Resilience.ps1)，基于 `10.149.172.5:20010`，[b2-20261220-165850/run_summary.md](runtime/b2-runs/b2-20261220-165850/run_summary.md)、[run_summary.json](runtime/b2-runs/b2-20261220-165850/run_summary.json)，`env_check_pass=true`）：
  - `b2-1-cleanup-and-reconnect`（`PASS`）：`disconnect_cleanups=3`、`reconnect_reuses=1`、`mid_clean_rows_count=18`（`active=1 && residual=1`），`sync_1a=0.0194m`，`Peer1B` 同 `uid` 重连复用 `pid=1` 并行驶 `22.6434m`（`sync_1b=0.0146m`），终态 `residual=0`。
  - `b2-2-concurrent-join`（`PASS`）：3 个 Peer `0ms` 间隔并发接入，无冲突分配 `{1001:3, 1002:1, 1003:2}`，`peak_active=3`、`peak_residual=3`，四端稳态同步最大误差 `0.0195m`，退服后 `disconnect_cleanups=3`、`residual=0`。
  - `b2-3-host-kill-recovery`（`PASS`）：`HostA` 被强杀后双无头 Peer 均捕获 `DC_CONNECTION_LOST`（`peer_host_lost_stops=1`）并零异常优雅自退（`exit=0x0`、`exc=0`、`.dmp=0`），UDP `20010` 释放后 `HostB` 同端口重建接入，稳态同步误差 `0.0146m`、`cleanup_pass=true`。
- **后置 A5.1/A3 兼容性回归（`PASS`）**：[a51-20261220-172016-r1/run_summary.json](runtime/a51-runs/a51-20261220-172016-r1/run_summary.json)（`phase1 w1=0.0207m/w2=0.0000m`、0 玩家 `+45.917s`；`phase2=0.0155m`；`phase3` A3 受击 `gm_on_hit=85`、`Host↔Peer2` 按 `mission_time` 对齐 `dt=0.497s` 下 196 部件 `[196,47,9]` 逐字节一致、三端击毁同步；`env_check_pass=true`、`aces.exe` SHA-256 未变）。其中 [Invoke-A51Regression.py](tools/Invoke-A51Regression.py) 已修复 `phase3-damage` 退出时差导致的散热器损毁后引擎过热误报（已对保留现场 [a51-20261220-170912-r1](runtime/a51-runs/a51-20261220-170912-r1/run_summary.json) 验证对齐 `dt=0.286s` 下 196 部件 `[196,47,9]` 100% 一致）。

### B3 多人扩展与战局自然结算（已通过）
- **原生改造与任务**（[wt_aces_launcher.cpp](native/wt_aces_launcher.cpp)、[wt_aces_headless.cpp](native/wt_aces_headless.cpp)）：
  - 启动器新增 `--max-players <N>`（默认 `32`，范围 `2..32`）与 `--exit-on-settle-sec <N>`（结算后自动退出秒数，默认 `-1`）。
  - `MAX_TRACKED_UNITS` 由 `8` 扩至 `32`，遥测新增 `army` 字段；Host 在提升 `mp_state 3→7` 前通过原生 `MPlayer::setTeam(p0, 0, ...)`（`RVA 0x0593750`）将占位 `pid:0` 置为中立队，并调用 `DeclMission::onFlightStart`（`RVA 0x11E9270`）激活原生 `.blk` 触发器。
  - 在 Host 侧拦截并抑制 `mp_game_over`（`RVA 0x11C64E0`），防止空房/单端测试提前判负；拦截 `AcesMission::endFinally`（`RVA 0x1125010`）钳制无渲染 `debriefingTimer`，结算时通过原生 MPI `0xF055`（`MISSION_FAIL_OR_SUCCESS`、`RVA 0x6E635B8` / `0x049C550` / `0x30A0750`）向全端广播分阵营胜负（绕过仅限合作模式的 `gt_cooperative` 判定）。
  - 无渲染模式拦截 `AcesApp::setQuitToDebriefing`（`RVA 0x0C70700`）防止进无头机库触发 `0x51764A7` 崩溃（`--windowed` 客户端保持原样进入官方结算界面）；新增 `SETTLED_AUTO_EXIT` 刷盘后调用原生 `quit_game(0, NULL)` 优雅退出，并在 `DLL_PROCESS_DETACH` 阶段保留末次有效票数与结算状态缓存。
  - 新增 3 个零 AI 任务的 `.blk`：[b3_poland_4v4.blk](missions/b3_poland_4v4.blk)、[b3_poland_settle_combat.blk](missions/b3_poland_settle_combat.blk)（移除提前切机库的 `missionDebriefing{}`）、[b3_poland_settle_timelimit.blk](missions/b3_poland_settle_timelimit.blk)（`timeExpires { time:r=60.0 }`）。
- **全量三场景验证**（[Invoke-B3ScaleAndSettle.ps1](tools/Invoke-B3ScaleAndSettle.ps1)，基于 `10.149.172.5:20010`，[b3-20261220-215845/run_summary.md](runtime/b3-runs/b3-20261220-215845/run_summary.md)、[run_summary.json](runtime/b3-runs/b3-20261220-215845/run_summary.json)，`verdict=PASS`、`env_check_pass=true`）：
  - `b3-1-4v4-scale`（`PASS`）：8 个无头 Peer 全部接入并平衡分队 `{1:4, 2:4}`，`peak_active=8`、`peak_residual=8`，退服后 `disconnect_cleanups=8`、`final_residual=0`；8 人满载时 Host 单核 CPU 均值 `15.53%`（峰值 `22.67%`）、帧率 `60.0 Hz`、私有内存均值 `899.61 MB`（峰值 `949.61 MB`）；9 端稳态 3D 同步最大误差 `0.0200m`（6 台静置载具 `post_settle_disp=0.0m`），全部 9 进程 `0` 异常、`0` `.dmp`。
  - `b3-2-combat-settle`（`PASS`）：Part A 实弹命中 `gm_on_hit=80`，三端票数原生同步 `1000/1000 → 1000/0`，`mt=51.575s` 触发 `endFinally` 并广播 `0xF055`（`team1_win=1, team2_win=0`），`Peer1(army=2)` 收 `FAIL(3)`、`Peer2(army=1)` 收 `SUCCESS(2)`，三端均 `settled_auto_exit=1` 零异常退出；Part B 同端口 `20010` 立即重建接入并行驶 `22.1678m`，稳态误差 `0.0146m`，零异常。
  - `b3-3-timelimit-settle`（`PASS`）：`mt=62.305s` 由原生 `timeExpires` 触发结算，三端票数原生同步 `500/1000 → 0/1000`，广播 `0xF055`（`team1_win=0, team2_win=1`），`Peer1(army=1)` 收 `FAIL(3)`、`Peer2(army=2)` 收 `SUCCESS(2)`，三端均 `settled_auto_exit=1` 零异常退出。
- **后置 A5.1/A3 兼容性回归（`PASS`）**：[a51-20261220-220620-r1/run_summary.json](runtime/a51-runs/a51-20261220-220620-r1/run_summary.json)（`phase1` 0 玩家推进 `+49.184s`、`phase2` 同端口重建稳态误差 `0.0200m`、`phase3` A3 受击 `gm_on_hit=85` / 对齐 `dt=0.286s` 下 `Host↔Peer2` 196 部件 `[196,50,8]` 逐字节一致 / 三端击毁同步；`env_check_pass=true`、`aces.exe` SHA-256 未变、UDP `20010` 清理通过）。
- **备注（保留现场）**：前序开发与冷启动验证的失败现场均完整保留未删（`b3-20261220-175336`、`175654`、`180552`、`180903`、`182156`、`182712`、`183157`、`215532`；其中 `215532` 为 `peer8` 冷启动加载期偶发 `rva=0x5B72E63` 异常）。

## C 阶段进展

### C1 服务端控制面与运维 API（已通过）
- **原生最小增强**（[wt_aces_launcher.cpp](native/wt_aces_launcher.cpp)、[wt_aces_headless.cpp](native/wt_aces_headless.cpp)）：
  - 启动器 `--timeout-sec 0` 支持守护进程无期限常驻，并在启动时清理残留 `control.cmd` 与 `live_state.json`。
  - 无渲染 Host 每 `1s` 原子写入 `live_state.json`（含 `mission_time`、`mp_state`、票数、`active_connected_clients`、`residual_world_units`、`kicks_issued` 及在线玩家 `pid/uid/nick/army/unit/pos/dm`）。
  - 无渲染 Host 每 `250ms` 轮询 `control.cmd`，支持 `kick_pid` / `kick_uid` 调用原生 `enet_peer_disconnect`（`RVA 0x4C655E0`）断开目标连接并触发自动残留清理。
- **零依赖控制面与运维 CLI**（仅用 Python 3 标准库，独立于 `wt-server`）：
  - [control/manager.py](control/manager.py)：封装 `MatchManager`（`aces.exe` SHA-256 预检、UDP `SO_EXCLUSIVEADDRUSE` 端口占用快检、任务目录扫描与校验、局内配置校验、启停局/切图/踢人、后台监督线程与结算自动轮换）。
  - [control/http_server.py](control/http_server.py)：提供 `ThreadingHTTPServer` 与可选 `--api-token` Bearer/`X-API-Token` 鉴权（`/api/health`、`/api/status`、`/api/players`、`/api/metrics`、`/api/missions`、`/api/config`、`/api/history`、`/api/match/start|stop|switch`、`/api/players/kick`）。
  - [control/cli.py](control/cli.py) 与 PowerShell 封装 [Start-ControlPlane.ps1](tools/Start-ControlPlane.ps1)、[Invoke-ServerCtl.ps1](tools/Invoke-ServerCtl.ps1)。
- **端到端验证**（[Invoke-C1ControlPlaneTest.ps1](tools/Invoke-C1ControlPlaneTest.ps1)，[c1-20261220-223310/run_summary.md](runtime/c1-runs/c1-20261220-223310/run_summary.md)、[run_summary.json](runtime/c1-runs/c1-20261220-223310/run_summary.json)，`verdict=PASS`、`env_check_pass=true`）：
  - `c1-1-lifecycle-and-kick`（`PASS`）：鉴权返回 `401/401`、扫描 `6` 个任务、通过 PS1 CLI 启局绑定 `10.149.172.5:20010`（`sid=700001`）、实时 `/api/players` 与 `/api/metrics` 正常；`POST /api/players/kick` 原生踢出 `uid=1001` 后 `Peer1` 零异常退出（`exit=0`），`active=1`、`residual=1`、`kicks_issued=1`、`disconnect_cleanups=1` 且 `Peer2` 保持在线；非法切图返回 `404` 不中断现局，合法切图切换至 `b3_poland_4v4.blk`（`sid=700002`）并归档历史；停服后 `cleanup_pass=true`。
  - `c1-2-auto-rotate-on-settle`（`PASS`）：启动 `b3_poland_settle_timelimit.blk`（`sid=700003`，`exit_on_settle_sec=4`，`auto_rotate=true`），自然到期结算（`status=3`、`0/1000`、`settled_auto_exit=1`）后控制面自动拉起下一局 `a2_poland_tanks.blk`（`sid=700004`，`mp_state=7`），新 Peer `uid=2001` 成功接入；全部 5 个进程 `0` 异常、`0` `.dmp`、`cleanup_pass=true`。
- **后置 A5.1/A3 兼容性回归（`PASS`）**：[a51-20261220-223650-r1/run_summary.json](runtime/a51-runs/a51-20261220-223650-r1/run_summary.json)（`phase1` 0 玩家推进 `+49.1s`、`phase2` 同端口重建误差 `0.0155m`、`phase3` 受击 `gm_on_hit=81` / 对齐 `dt=0.084s` 下 `Host↔Peer2` 196 部件 `[196,47,8]` 逐字节一致；`env_check_pass=true`、`aces.exe` SHA-256 未变、UDP `20010` 清理通过）。
- **备注（保留现场）**：前序调试现场 `c1-20261220-222511`、`c1-20261220-222905` 均完整保留未删（`222511` 暴露测试脚本在 Peer 加载期提前踢人/停服竞态，已改为等待单位生成完毕后再操作）。

### C2 多地图/多任务与载具配置化自动生成（已通过）
- **只读资产目录提取**（[Build-AssetCatalog.ps1](tools/Build-AssetCatalog.ps1) / [Build-AssetCatalog.py](tools/Build-AssetCatalog.py)，调用 `E:\WTX\.wtx\python\python.exe` 只读解析 `E:\WTX\mis.vromfs.bin`、`aces.vromfs.bin` 与 `levels\avg_*.bin`）：
  - [config/maps.json](config/maps.json)：收录 `61` 张实存陆战地图及官方 `t1_spawn` / `t2_spawn` 出生点（含 `poland`、`eastern_europe`、`berlin`、`normandy`、`abandoned_factory` 等）。
  - [config/vehicles.json](config/vehicles.json)：收录 `1355` 辆可用 `tankModels` 载具与 `6` 组已核验预设（`poland_duel`、`ww2_mid`、`ww2_heavy`、`ww2_west`、`coldwar`、`modern`）。
- **动态任务生成与控制面集成**：
  - [control/mission_gen.py](control/mission_gen.py)：纯标准库实现零 AI 便携 `.blk` 生成器，自动按两队出生点朝向排布槽位、抬高 `+0.5m` 防卡地，并支持载具/弹量/时段/天气/票数/`timeExpires` 限时结算触发器配置。
  - [wt_aces_launcher.cpp](native/wt_aces_launcher.cpp)：新增 `--environment` 与 `--weather` 写入 `mission_desc.blk`。
  - [wt_aces_headless.cpp](native/wt_aces_headless.cpp)：将 `RVA_DASKIES_SHADER_UPDATE`（`0x1717210`）空指针守卫由仅窗口模式改为**全模式启用**，修复柏林等地图无头加载期 `[0x809DAF8]+0xC` 崩溃。
  - [control/manager.py](control/manager.py)、[control/http_server.py](control/http_server.py)、[control/cli.py](control/cli.py)：新增 `GET /api/maps`、`GET /api/vehicles`、`POST /api/missions/generate`，`start/switch` 自动透传 `--level/--mission-type/--environment/--weather` 并支持内联 `mission_spec`。
- **端到端验证**（[Invoke-C2ConfigMissionTest.ps1](tools/Invoke-C2ConfigMissionTest.ps1)，[c2-20261220-225543/run_summary.md](runtime/c2-runs/c2-20261220-225543/run_summary.md)、[run_summary.json](runtime/c2-runs/c2-20261220-225543/run_summary.json)，`verdict=PASS`、`env_check_pass=true`）：
  - `c2-1-eastern-europe-ww2-mid`（`PASS`）：资产目录校验（`61` 图 / `1355` 车 / `6` 预设，非法参数返回 `400/400`），CLI 自动生成并在 `levels/avg_eastern_europe.bin` 启动，双端精确生成 `germ_pzkpfw_v_ausf_d_panther` 与 `ussr_t_34_85_zis_53`；`Peer1` 行驶 `22.8511m`，`Host↔Peer1=0.0085m`、`Host↔Peer2=0.0000m`（远距 `1165m` 触发原版 `flags & 0x80000000` 反透视剔除）；全部进程 `0` 异常、`0` `.dmp`。
  - `c2-2-berlin-switch-and-settle`（`PASS`）：在线内联 `mission_spec` 切换至 `levels/avg_berlin.bin`（`ww2_west`），双端精确生成 `germ_pzkpfw_iv_ausf_h` 与 `us_m4a3e8_76w_sherman`；`mt=62.911s` 触发 `timeExpires` 结算，三端票数同步 `(0, 1000)` 并通过 `0xF055` 收到分阵营 `FAIL(3)` / `SUCCESS(2)`，全部进程 `0` 异常、`0` `.dmp`、`cleanup_pass=true`。
- **后置 A5.1/A3 兼容性回归（`PASS`）**：[a51-20261220-225858-r1/run_summary.json](runtime/a51-runs/a51-20261220-225858-r1/run_summary.json)（`phase1` 0 玩家推进 `+49.116s`、`phase2` 同端口重建误差 `0.017m`、`phase3` 受击 `gm_on_hit=84` / 对齐 `dt=0.281s` 下 `Host↔Peer2` 196 部件 `[196,46,8]` 逐字节一致；`env_check_pass=true`、`aces.exe` SHA-256 未变、UDP `20010` 清理通过）。
- **备注（保留现场）**：首轮失败现场 `c2-20261220-225109` 完整保留未删（精准定位柏林无头 `rva=0x17183C7` 空指针与东欧远距 `0x80000000` 剔除）。

### C3 客户端接入闭环：一键直连 DX11 启动器与窗口端自然结算（已通过）
- **原生增强**（[wt_aces_launcher.cpp](native/wt_aces_launcher.cpp)、[wt_aces_headless.cpp](native/wt_aces_headless.cpp)）：
  - 启动器新增 `--sound`（默认关闭声音，人工窗口联机可选启用 FMOD）、`--quality <ultralow|low|medium|high>`、`--resolution <W>x<H>` 自动归一化为 `<W> x <H>`，并在 `main()` 启用 `setvbuf(stdout, NULL, _IONBF, 0)` 确保重定向时 `Child PID=` 实时落盘（无渲染分支完全不变）。
  - 无头 DLL 新增 `quit_to_debriefing_passed` 计数（与 `quit_to_debriefing_suppressed` 成对输出到报告）；`detour_world_renderer_render` 改为 `ready = (g_draw_resumed_logged != 0)`，确保自然结算切回 3D 车库（`LOCAL_HERO == NULL`）后原生 DX11 渲染不中断。
  - **中场切屏加载画面修复（零修改 `E:\WTX`）**：因 `E:\WTX\gui.vromfs.bin` 中 `scripts/user/features.nut:284` 无存在性检查直接加载 `offline/local-play.blk`，缺失时在启动、入局及**对局→车库**的 `LoadingHandler.initScreen()` / `animbg.nut:85` 抛 Squirrel 异常并留下品红/黄/青占位块。启动器已在每个隔离 `runtime_dir` 写入 `local-play.blk`（`localPlay:b=no`），DLL 在 `try_redirect_path_u8` 将 `offline/local-play.blk` 重定向至 `g_runtime_dir\local-play.blk`。
- **控制面公开加入接口**（[control/manager.py](control/manager.py)、[control/http_server.py](control/http_server.py)）：
  - `GET /api/join-info`（免 admin Token）：返回 `{ok, ready, state, connect_ip, port, session_id, mission, level, mission_time, active_players, max_players, requires_key, aces_version, aces_sha256}`，**绝不泄漏 `room_key`**。
  - `POST /api/join`（免 admin Token）：校验开局态（非 `RUNNING` 返回 `409`）、房间密码（错误返回 `403`）、昵称合法性与人数上限，生成稳定确定性 `user_id`（`10000..899999`，支持同昵称重连槽位复用）并返回连接凭据；其余管理端点继续严格受 `--api-token` 保护。
- **一键直连客户端启动器**（纯标准库，零额外依赖）：
  - [control/client_join.py](control/client_join.py)：支持控制面自动加入（`--server`）与直连 UDP 回退模式（`--connect-ip/--port/--session-id`），启动前强制核验本地 `aces.exe` SHA-256，支持 CLI、图形界面（`tkinter`，偏好持久化到 `runtime\client_prefs.json`，不保存明文密码）及 `--gui-smoke-test`。
  - PowerShell 包装入口：[Join-Server.ps1](tools/Join-Server.ps1)（命令行一键接入）、[Start-ClientLauncher.ps1](tools/Start-ClientLauncher.ps1)（双击/命令行打开 GUI）。
- **最新端到端验证（含中场切屏 4 帧连拍与 `.clog` 断言）**（[Invoke-C3ClientJoinTest.ps1](tools/Invoke-C3ClientJoinTest.ps1)，[c3-20261220-234821/run_summary.json](runtime/c3-runs/c3-20261220-234821/run_summary.json)，`verdict=PASS`、`gui_smoke_ok=true`、`cleanup_pass=true`、`env_check_pass=true`）：
  - `c3-1-join-api-and-dx11-play`（`PASS`）：鉴权隔离验证通过（`/api/status` 无 Token `401`、`/api/join-info` 空闲 `200` 且无 `room_key` 泄漏、`/api/join` 空闲 `409` / 错密 `403` / 正密 `200`）；经 `Join-Server.ps1` 拉起 DX11 窗口端（`AliceDX11`，`800 x 600`）与无头端（`BobHeadless`）；入局加载截图 [c3_dx11_loading_enter.png](runtime/c3-runs/c3-20261220-234821/c3_dx11_loading_enter.png)（`1,181,485` B，官方原画与中文提示完整）、实机截图 [c3_dx11_ingame.png](runtime/c3-runs/c3-20261220-234821/c3_dx11_ingame.png)（`974,279` B，黑豹 D 与波兰农场）；`.clog` 核验 `local_play_err_count=0`、`loading_handler_err_count=0`，全节点 `0` 异常、`0` `.dmp`、`exit_code=0`。
  - `c3-2-windowed-dx11-natural-settlement`（`PASS`）：切至 `b3_poland_settle_timelimit.blk`，在 `PASSTHROUGH setQuitToDebriefing` 触发瞬间用单进程预编译 PowerShell 连拍 4 帧中场切屏（`+291ms / +695ms / +1090ms / +1491ms`）：[transition_0](runtime/c3-runs/c3-20261220-234821/c3_dx11_transition_0.png)（`652,009` B 淡入）→ [transition_1](runtime/c3-runs/c3-20261220-234821/c3_dx11_transition_1.png)（`1,116,789` B）→ [transition_2](runtime/c3-runs/c3-20261220-234821/c3_dx11_transition_2.png)（`1,116,786` B）→ [transition_3](runtime/c3-runs/c3-20261220-234821/c3_dx11_transition_3.png)（`1,116,783` B），全部完整渲染官方加载原画，无品红/黄/青占位块；结算后 3D 车库 [c3_dx11_debriefing.png](runtime/c3-runs/c3-20261220-234821/c3_dx11_debriefing.png)（`982,044` B）；`.clog` 核验 `local_play_err_count=0`、`loading_handler_err_count=0`（另记录 `debrief_err_count=1`，为既有离线 `missionCustomState.nut:44` `getCurMissionRules()` 空规则告警，无渲染异常）；全节点 `0` 异常、`0` `.dmp`、`exit_code=0`。
- **后置 A5.1/A3 兼容性回归（`PASS`）**：[a51-20261220-235156-r1/run_summary.json](runtime/a51-runs/a51-20261220-235156-r1/run_summary.json)（`phase1` 0 玩家推进 `+51.517s` / `w1=0.0146m` / `w2=0.0000m`、`phase2` 同端口重建误差 `0.0146m`、`phase3` 受击 `gm_on_hit=79` / 对齐 `dt=0.215s` 下 `Host↔Peer2` 196 部件 `[196,45,8]` 逐字节一致 / 三端击毁同步；`env_check_pass=true`、`aces.exe` SHA-256 未变、UDP `20010` 清理通过）。
- **备注（保留现场）**：前序调试与阶段现场 `c3-20261220-231358`、`c3-20261220-231448`、`c3-20261220-232203`（修复 `local-play.blk` 前）、`c3-20261220-234214`（`debrief_err_count` 改为信息记录前）及对应 A5.1 `a51-20261220-232527-r1` 均完整保留未删。

### C4 联机部署打包、Web 管理台与交付收尾（已通过）
- **路径可移植化**：移除 `control/manager.py`、`control/mission_gen.py` 及 `Start-ControlPlane.ps1`、`Invoke-ServerCtl.ps1`、`Join-Server.ps1`、`Start-ClientLauncher.ps1` 中的硬编码仓库路径，支持解压到任意目录即开即用。
- **内置零依赖单页 Web 管理台**（[control/web_ui.py](control/web_ui.py)、[control/http_server.py](control/http_server.py)）：
  - `GET /`、`GET /ui` 提供纯标准库内嵌 HTML/CSS/JS 单页管理台（无 CDN/外部资源，无内嵌密钥）：公开自动刷新房间状态、输入 Admin Token 后支持查看遥测/在线玩家/历史战局、选择现有 `.blk` 或动态生成 `61` 张陆战地图与预设、启停/切图及原生踢人。
- **运维自检、分发打包与手册**：
  - [Test-LanReadiness.ps1](tools/Test-LanReadiness.ps1)：检查 `aces.exe` 基线 SHA-256、构建产物与资产目录、Python/`tkinter`、真实网卡 IPv4、UDP/TCP 端口空闲与防火墙规则（支持 `-Summary` 及提权 `-ApplyFirewall`）。
  - [Build-ReleaseBundle.py](tools/Build-ReleaseBundle.py) / [Build-ReleaseBundle.ps1](tools/Build-ReleaseBundle.ps1)：构建 Full 与 Client 两个便携 `.zip` 分发包（附 `manifest.json` 逐文件 SHA-256 清单与 `--verify-dir` 校验），正式产物位于 [dist/latest_release.json](dist/latest_release.json)（Full `436,258` B / `28` 文件；Client `375,164` B / `11` 文件）。
  - [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)：服务端部署、玩家端接入、故障排查及 **A5.2b 跨物理机局域网验收清单**。
  - [Invoke-FullAcceptance.ps1](tools/Invoke-FullAcceptance.ps1)：一键串行执行就绪自检 → C4 重定位验收 → A5.1/A3 回归 → 基线核验 → 端口清理。
- **端到端验证**（[Invoke-C4DeliveryTest.ps1](tools/Invoke-C4DeliveryTest.ps1)，[c4-20261221-133522/run_summary.json](runtime/c4-runs/c4-20261221-133522/run_summary.json)，`verdict=PASS`、`cleanup_pass=true`、`env_check_pass=true`）：
  - `c4-1-lan-readiness`（`PASS`）：`ready=true`、`py=3.10.11`、`tkinter=true`，识别 `WLAN 2=10.149.172.5` 与 `Radmin VPN=26.x.x.x`（注：防火墙检查中程序级 `Any` 端口规则也会命中，跨机前建议按手册显式执行 `-ApplyFirewall` 放行 UDP `20010` / TCP `18080`）。
  - `c4-2-bundle-and-relocated-verify`（`PASS`）：Full 包 `28` 文件与 Client 包 `11` 文件 `manifest.json` SHA-256 校验通过；重定位 GUI 冒烟 `rc=0`；dry-run 准确指向解压目录内 `wt_aces_launcher.exe`。
  - `c4-3-relocated-live-e2e-and-webui`（`PASS`）：从解压目录拉起控制面，`GET /` 与 `/ui` 返回 `200 text/html`（`19,787` B，无密钥泄漏），`/api/status` 无 Token `401`、`/api/join-info` `200`；解压目录 CLI 查询 `state=RUNNING`；从解压客户端包拉起双无头 Peer 联机，`Host↔RelocP1=0.0059m`、`Host↔RelocP2=0.0075m`，全节点 `0` 异常、`0` `.dmp`、`cleanup_pass=true`。
- **后置 A5.1/A3 兼容性回归（`PASS`）**：[a51-20261221-133700-r1/run_summary.json](runtime/a51-runs/a51-20261221-133700-r1/run_summary.json)（`phase1` 0 玩家推进 `+49.867s` / `w1=0.0146m` / `w2=0.0040m`、`phase2` 同端口重建误差 `0.0146m`、`phase3` 受击 `gm_on_hit=78` / 对齐 `dt=0.48s` 下 `Host↔Peer2` 196 部件 `[196,46,8]` 逐字节一致 / 三端击毁同步；`env_check_pass=true`、`aces.exe` SHA-256 未变、UDP `20010` 清理通过）。

## D 阶段规划与进度（大厅融合 + 原生权威战斗服）

目标架构：**复用 `wt-server` 已验证的 `2.61` Auth / Char / `mgate` 自定义房间前端大厅栈 + `wt-aces-server` 无渲染原生 Dagor 权威战斗服**（默认开放多载具便于局域网直接组队，同时保持零修改 `E:\WTX` 硬盘文件与 `hosts`）。

### D1 零改盘大厅客户端与整合元服务器（已通过）
- **自包含整合栈**（不绑定 UDP `20010`，保留给后续原生战斗 Host）：
  - 复用 `wt-server` 的 `gateway/`（不含 `enet_probe.py`/`ballistics.py`）与 `server/`、`char-261`（13 个二进制响应）、测试 RSA 密钥（另生成精确 `294` B `test-rsa-public.der`）及 `2.61` 签名 `official-production-network.blk`（`2,975` B），统一封装进单进程多监听 [lobby/lobby_server.py](lobby/lobby_server.py)（HTTPS `:443` 含 `/production/network.blk`、HTTP `:43173` 含 `/api/lobby-status`、TCP `mgate :7853`）。
  - 扩展 `server.pem` SAN 覆盖 `public-configs.warthunder.com`、`public-configs-warthunder-gcore.cdn.gaijin.net`、`newsfeed.gap.gaijin.net`、`*.gap.gaijin.net` 等域名（保持既有 `ca.pem`/`ca-key.pem` 不变）。
  - 拷入干净原版 `2.61` 协议 `436` 的 `gui`/`game`/`char`/`aces.vromfs.bin` 至 `assets/vanilla-261/`。
- **零改盘原生 `--role lobby` 模式**（[wt_aces_headless.cpp](native/wt_aces_headless.cpp)、[wt_aces_launcher.cpp](native/wt_aces_launcher.cpp)、[build.ps1](native/build.ps1)）：
  - 仅在 `ROLE_LOBBY` 下启用（完全不影响 `host`/`peer`/`offline`）：`WS2_32.dll!getaddrinfo` 进程内 DNS 重定向、`ca-bundle.crt` / 隔离 `config.blk` / 4 个原版 `vromfs` 文件重定向、内存态替换 RSA-2048 公钥（`RVA 0x72A6C70` DER `294` B、`RVA 0x73526A0` PEM `450/451` B），并基于反汇编确认将 WTX 强制写死的 `disableNetwork=true`（`RVA 0x0EF7ECB`）与 `offlineConfigs=true`（`RVA 0x0EF7EF2`）仅在内存态还原为 `0x00`。
  - 配套启动脚本：[Start-LobbyServer.ps1](tools/Start-LobbyServer.ps1)、[Start-LobbyClient.ps1](tools/Start-LobbyClient.ps1)、[Invoke-D1Acceptance.py](tools/Invoke-D1Acceptance.py)。
- **实测验收（`11/11 PASS`）**：[d1-20261221-144448/run_summary.json](runtime/d1-runs/d1-20261221-144448/run_summary.json)
  - 完整链路：`pubcfg_hits=2`（`production/network.blk` `2,975` B）→ `login_ok_count=1` → `char_total_hits=89`（含 `cln_get_initial_meta`/`cln_get_meta_blk`/`cln_get_binary`/`GetInventory`/`GetUnlocks` 等）→ `mgate_accepts=1, mgate_logins=1`（7 类大厅 RPC：`wtmm_static.*`、`hmanager.fetch_hosts_list`、`match.*`、`msquad.get_info`）。
  - 进程内指标：`dns_redirects=15`、`lobby_vrom_redirects=37`、`ca_bundle_redirects=1`、`config_blk_redirects=81`、`rsa_der_patched=1`、`rsa_pem_patched=1`、`hangar_hits=659`、`exception_count=0`、`wtx_local_play_errors=0`、`tls_errors=0`。
  - 视觉核验：[d1_login.png](runtime/d1-runs/d1-20261221-144448/d1_login.png)（官方 `2.61.0.64` 登录界面）与 [d1_hangar.png](runtime/d1-runs/d1-20261221-144448/d1_hangar.png)（官方 3D 车库大厅，`M2A4`、科技树、10 国乘员组槽位、编组预设完整呈现）。
  - 安全与清理：`env_unchanged=true`（`E:\WTX\*` 与 `hosts` SHA-256 零变动）、`remaining_aces_count=0`、端口 `443`/`43173`/`7853` 全释放。
- **后置 A5.1/A3 兼容性回归（`PASS`）**：[a51-20261221-144615-r1/run_summary.json](runtime/a51-runs/a51-20261221-144615-r1/run_summary.json)（[批次汇总](runtime/a51-runs/a51-20261221-144615-batch-summary.json)，`phase1-main`/`phase2-rebuild`/`phase3-damage` 全 `PASS`，`env_diff.pass=true`，`aces.exe` SHA-256 未变）。
- **备注（保留现场）**：前序调试现场 `d1-20261221-142836`、`142853`、`143150`、`143751`、`144115`、`144301` 均完整保留未删。

### D2 SQLite 账号持久化、全解锁车库与房间联动无渲染 Host（已通过）
- **纯 Python FatBLK v1 & `0x4C` LZ4 编解码器**（[lobby/fatblk.py](lobby/fatblk.py)）：零外部依赖（仅 Python 标准库），支持全部 12 类 FatBLK 参数类型与 `0x80000000` 名称表字符串引用，BFS 块序序列化；已对 4 个 `char-261/*.bin` 模板完成 100% 结构等价往返验证。
- **SQLite 账号与动态档案引擎**（[lobby/account_store.py](lobby/account_store.py)，复用 [security.py](lobby/server/security.py)）：
  - PBKDF2-SHA256 密码哈希校验、拒绝错误密码（`status=ERROR`）、RS256 签发每账号独立 JWT 与 64 位 `chard_token`（默认 `--auto-register` 便于局域网首次登录自动建号）。
  - 选项 (a) 默认全解锁：`config/vehicles.json` 全部 `1,349` 辆真实陆战载具 + 模板载具共 **`1,388` 辆**写入 `hangar`（严格保持 `hangar ∩ unitResearch = ∅` 官方 `2.61` 契约），初始 `99,999,999` 银狮 / `999,999` 金鹰、`unitMaxRank=8` 与全 10 国 `eras=8`。
  - 完整持久化：`cln_set_general_blk` / `cln_get_general_blk`、21 个乘员组槽位（`c0..c20`）与拥有载具列表均落库 SQLite，重启服务不丢失。
  - HTTP 管理接口（`:43173`）：`GET/POST /api/accounts`、`/api/accounts/register`、`/api/accounts/login`、`/api/accounts/<uid>/crews`、`/api/battle-status`、`/api/battle/stop`。
- **房间 → 无渲染 Dagor Host 自动桥接**（[lobby/battle_bridge.py](lobby/battle_bridge.py)、[control/manager.py](control/manager.py)、[lobby/gateway/rooms.py](lobby/gateway/rooms.py)、[lobby/gateway/rpc.py](lobby/gateway/rpc.py)、[lobby/lobby_server.py](lobby/lobby_server.py)、[tools/Start-LobbyServer.ps1](tools/Start-LobbyServer.ps1)）：
  - `resolve_room_map` 映射 `61` 张陆战地图与模式后缀（`Dom`/`Bttl`/`Conq`），`resolve_room_vehicles` 提取房间成员 `selAirs` 载具；`room_key` 收敛为 16 位 ASCII hex 精确匹配 `wt_aces_headless.cpp` 的 `g_room_key[16]`。
  - `mrooms.start_session` 自动生成零 AI `.blk` 并调用 `MatchManager.start_match(session_id=...)` 拉起无渲染 Host，等待 `mp_state=7` 后下发 `on_room_attributes_changed`、`on_room_member_joined`（真实 `serverURLs`）与 `on_host_notify(connect-allowed)`；末位真人 `leave_room` / `destroy_room` 或停服时自动回收 Host 并释放 UDP `20010`。
- **验证证据**：
  - **单元测试（`8/8 OK`，`0.636s`）**：[tests/test_d2_lobby.py](tests/test_d2_lobby.py)
  - **实机 E2E 验收（`10/10 PASS`）**：[d2-20261221-150828/run_summary.json](runtime/d2-runs/d2-20261221-150828/run_summary.json)
    - 阶段 1：注册 2 个独立账号、错密被拒、修改成员组 `c2=germ_pzkpfw_v_ausf_d_panther` 与自定义 `general_blk` 后重启 `lobby_server.py`，全部字段完整持久化；`cln_upd_entitlements_full`（`111,809` B）核验 `charDrivenNick=CmdrAlpha`、`warpointsPos=99999999`、`goldBalance=999999`、`hangar=1388`、`unitResearch=386`、`hangar∩unitResearch=0`。
    - 阶段 2：零改盘 `E:\WTX\win64\aces.exe`（`ROLE_LOBBY`）携 D2 档案进入官方 3D 车库（`rc=0`、`tls_errors=0`、`exception_count=0`、`hangar_hits=429`、`lobby_char_hits=91`、`mgate_logins=1`，[d2_hangar.png](runtime/d2-runs/d2-20261221-150828/d2_hangar.png) 界面比例弹窗已关闭、新手教程框覆盖于 3D 车库之上）。
    - 阶段 3：加密 `mgate` 客户端（账号 B）创建 `avg_eastern_europe_Dom` 房间并选择 `germ_pzkpfw_v_ausf_d_panther`，触发 `mrooms.start_session` 在 **`27.52s`** 内自动拉起无渲染 Host（`sid=1308065`、`room_key_len=16`、`server_urls=["127.0.0.1:20010"]`、`mp_state=7`、`udp_20010_bound=true`、`gpu_dlls_zero=true`、`live_exception_count=0`）并收到 3 类下发通知；`leave_room` 后自动停服释放 UDP `20010`。
    - 阶段 4：`env_unchanged=true`（`E:\WTX\*` 与 `hosts` SHA-256 零变动）、`cleanup_pass=true`（`0` 残留进程、全端口释放）。
  - **后置 A5.1/A3 兼容性回归（`PASS`）**：[a51-20261221-151017-batch-summary.json](runtime/a51-runs/a51-20261221-151017-batch-summary.json)（[run_summary.json](runtime/a51-runs/a51-20261221-151017-r1/run_summary.json)，`phase1-main`/`phase2-rebuild`/`phase3-damage` 全 `PASS`，`env_pass=true`、`aces.exe` SHA-256 未变）。
- **备注（保留现场）**：前序调试现场 `d2-20261221-150522`、`d2-20261221-150604`（`9/10 PASS`）均完整保留未删。

### D3 选车、重生点、换车重生与真人键鼠操控（已通过）
- **核心架构与零侵入隔离**：所有 D3 逻辑严格限定于 `g_role == ROLE_HOST && g_respawn_mode`（`--respawn-mode` 默认关闭），确保原有 `preset` 模式与 A5.1/A3 回归零影响。
- **元服务器与协议层**（[lobby/econ_packet.py](lobby/econ_packet.py)、[lobby/account_store.py](lobby/account_store.py)、[lobby/battle_bridge.py](lobby/battle_bridge.py)、[lobby/gateway/rooms.py](lobby/gateway/rooms.py)、[control/manager.py](control/manager.py)）：
  - 新增纯 Python `EconomicState` MPI（`0x63 / 0x5801 / 0xB0B7`）构造器，直接从 SQLite `AccountStore.get_account_crews` 生成含 `hangar`、`weapons` 与 `crews`（默认美系 `us_m2a4`、`us_lvt_a_1`、`us_m2a4_1st_armor_div`）的 `PBBD` LZ4 载荷，由 `lobby_server.py` 暴露 `/api/econ-packet` 供无渲染 Host 按玩家 UID 拉取。
  - `LobbyBattleBridge` 默认启用 `respawn_mode=True` 并透传 `--respawn-mode` 与 `--econ-url` 加载官方 `gamedata/missions/cta/tanks/poland/poland_dom.blk`；`RoomRegistry` 补全 `players` / `mission.maxPlayers` 保障客户端房间列表正常显示。
- **无渲染 Host 原生重生与权限闭环**（[native/wt_aces_headless.cpp](native/wt_aces_headless.cpp)、[native/wt_aces_launcher.cpp](native/wt_aces_launcher.cpp)，基于 `2.61.0.64` RVAs）：
  - 通过 `get_all_players_ecs_query`（`0x7B94D18` / `0x33FBD10` / `0x8038070`）同步写入 `daECS` 玩家 `connId`（断连时复原为 `-1`），并在 `HOST_ECON_SENT` 后调用 `PropsManager::flushFull`（`0x02C3730`）消除客户端 `[props]` session uid 失配告警。
  - 解码 `0x5808 / 0xB01D` IdField32 字段 8（`crew_id`）与字段 9（`resp_base_id`），写入 `MPlayer+0xBD8`（带 `RespawnBases` 自动兜底），完成原生 `ChangeUnitAction` 建车。
  - 仅在 `ROLE_HOST && g_respawn_mode` 内存态打 1 字节补丁绕过客户端二进制编译裁剪掉的经济重生鉴权拒绝跳转（`RVA 0x1049A2C`：`72 35 -> EB 35`），并 Hook `isUnitHasTag`（`RVA 0x0FE1500`）补齐无头 Host 缺失的 `"tank"` 载具标签查询，使坦克精准重生于官方波兰蓝方陆战出生点 `c6` 而非机场。
- **验证证据**：
  - **单元测试（`14/14 OK`，`0.838s`）**：[tests/test_d3_respawn.py](tests/test_d3_respawn.py) + [tests/test_d2_lobby.py](tests/test_d2_lobby.py)。
  - **全流程实机验收（`5/5 PASS`，零 DLL 控制注入，100% 纯 Win32 `SendInput` 硬件扫描码与相对鼠标增量）**：[Invoke-D3Acceptance.py](tools/Invoke-D3Acceptance.py)，[d3-accept-20261225-193457/run_summary.json](runtime/d3-runs/d3-accept-20261225-193457/run_summary.json)
    - `respawn_screen`（`PASS`）：真实 `ROLE_LOBBY` 客户端登录进车库→自定义战斗加房→自动拉起无渲染 Host（`PID=35896`、`0` OS 窗口、`0` 受监测图形 DLL、`0` 异常），捕获官方波兰重生界面 [d3_respawn_screen.png](runtime/d3-runs/d3-accept-20261225-193457/d3_respawn_screen.png)（3 乘员槽位、103/103 炮弹、波兰 `c6`/`e7` 蓝方重生点、`加入战斗！`）。
    - `spawn_tank`（`PASS`）：点击 `c6` 重生点与 `加入战斗！`，Host `TANK_STATE` 核验 `tankModels/us_m2a4` 在波兰蓝方出生点 `(2704.504, 7.135, 2068.203)` 出车（`flags=0x440000`、`role=5`、`ctrlId=17`、`crew=4`、`f90=0`，零返回战场倒计时），捕获实机战斗 HUD [d3_inflight_hud.png](runtime/d3-runs/d3-accept-20261225-193457/d3_inflight_hud.png)。
    - `human_control`（`PASS`）：纯 Win32 `SendInput` 按住 `W+D` 行驶水平位移 **`9.585m`**（`rx_0xb08b=3`）、相对鼠标 `MOUSEEVENTF_MOVE` 炮塔转向 **`awish_delta=333.92`**、左键实弹开火 **`rx_fire_mpi=4`**、按住 `O` 键捕获原生 3D 内构 X-Ray 透视 [d3_xray_hud.png](runtime/d3-runs/d3-accept-20261225-193457/d3_xray_hud.png)。
    - `bailout_and_switch_tank`（`PASS`）：长按 `J` 跳车（`bailout_detected=true`，`flags & 0x8000000` / `f90=2`）退回重生界面，点击 2 号乘员槽切换 **`tankModels/us_lvt_a_1`** 二次出车（`(2706.850, 5.879, 2088.600)`、`ctrlId=34`、[d3_second_tank_hud.png](runtime/d3-runs/d3-accept-20261225-193457/d3_second_tank_hud.png)），按 `W` 再次行驶 **`15.226m`**。
    - `clean_teardown`（`PASS`）：`remaining_aces=0`、TCP `443/43173/7853` 与 UDP `20010` 全释放、`host_final_exceptions=0`、`E:\WTX\win64\aces.exe` 与 `hosts` SHA-256 零变动。
  - **后置 A5.1/A3 兼容性回归（`PASS`）**：[a51-20261225-193749-batch-summary.json](runtime/a51-runs/a51-20261225-193749-batch-summary.json)（[run_summary.json](runtime/a51-runs/a51-20261225-193749-r1/run_summary.json)，`phase1-main` 0 玩家推进 `+45.683s` / `w1=0.0146m` / `w2=0.0030m`、`phase2-rebuild` 同端口重建 `PASS`、`phase3-damage` 静态受击 `gm_on_hit=85` / 对齐 `dt=0.42s` 下 `Host↔Peer2` 196 部件 `[196,50,8]` 逐字节一致 / 三端击毁同步、`env_pass=true`、`aces.exe` SHA-256 未变）。
- **备注（保留现场）**：全部前序调试与迭代现场（`runtime/d3-runs/d3-cb-20261221-*`、`d3-cb-20261225-*`、`d3-accept-20261225-192810`、`d3-accept-20261225-193154`）均完整保留未删。

### D4 战后结算回写、平滑返回车库与多局连续闭环（已通过）
- **无渲染 Host 战绩追踪与权威结算指令**（[native/wt_aces_headless.cpp](native/wt_aces_headless.cpp)）：
  - 在 `ROLE_HOST` 侧新增每玩家战局计数（`spawns`、`deaths`、`shots_fired`、`units_used`）实时写入 `live_state.json` 与 `a1-probe-report.json`。
  - 在 `poll_host_control_cmd` 新增 `settle 1|2` 权威结算指令调用原生 `AcesMission::endFinally` 并广播 `0xF055`（同时在 `detour_mission_end_finally` 末尾立即刷盘 `live_state.json`，确保客户端退出战斗前即可完成账号库回写）。
- **SQLite 幂等回写与 FatBLK 即时刷新**（[lobby/account_store.py](lobby/account_store.py)）：
  - 新增 `match_results`（`session_id UNIQUE`）、`match_player_results` 表及 `accounts` 累计战绩列（`battles_played`/`battles_won`/`battles_lost`/`total_spawns`/`total_deaths`/`total_shots`/`research_points`，含旧库自动迁移）。
  - `record_match_result` 按 `session_id` 严格幂等落库，按胜负与活跃行为结算银狮与研发点，自增 `profile_revision` 并清除 FatBLK 缓存，使客户端返回车库请求 `cln_upd_entitlements_full` / `ano_get_public_userstat` 时立即看到更新后的余额与经验。
- **生命周期监管、房间重置与管理接口**（[control/manager.py](control/manager.py)、[lobby/gateway/rooms.py](lobby/gateway/rooms.py)、[lobby/battle_bridge.py](lobby/battle_bridge.py)、[lobby/lobby_server.py](lobby/lobby_server.py)）：
  - `MatchManager` 新增 `on_match_settled`（结算即回写）与 `on_match_finalized`（Host 退出即兜底回写并回收房间会话）回调以及 `settle_match`；`RoomRegistry.end_session` 清除 `hasSession=False` 并移除旧虚拟 `LocalBattleHost` 成员，向房间成员广播 `on_room_attributes_changed` 与 `on_room_member_leaved` 以支持直接开启下一局。
  - 元服务器（`:43173`）新增 `GET /api/matches`、`GET /api/accounts/<uid>/matches`、`POST /api/battle/settle`、`POST /api/internal/match-result`。
- **验证证据**：
  - **单元测试（`18/18 OK`，`1.795s`）**：[tests/test_d4_settlement.py](tests/test_d4_settlement.py) + `test_d3_respawn.py` + `test_d2_lobby.py`（覆盖幂等结算、奖励公式、FatBLK 刷新、旧库迁移、`end_session` 重开第 2 局与 `LobbyBattleBridge` 回调链路）。
  - **单客户端连续两局实机验收（`5/5 PASS`，零 DLL 控制注入）**：[Invoke-D4Acceptance.py](tools/Invoke-D4Acceptance.py)，[d4-accept-20261225-195458/run_summary.json](runtime/d4-runs/d4-accept-20261225-195458/run_summary.json)
    - **第 1 局（波兰胜利）**：无渲染 Host #1（`PID=35952`、`0` 窗/`0` GPU DLL/`0` 异常）→ `us_m2a4` 行驶 `9.326m`、开火 `rx_fire=4` → `settle 1` 触发原生 `0xF055`（[胜利横幅](runtime/d4-runs/d4-accept-20261225-195458/d4_match1_banner.png)、[官方结算页](runtime/d4-runs/d4-accept-20261225-195458/d4_match1_debrief.png)）→ 平滑退回 3D 车库大厅（[退回大厅](runtime/d4-runs/d4-accept-20261225-195458/d4_match1_hangar_return.png)）并自动刷新 `/char`（`char_hits: 94→107`、银狮 `99,999,999→100,005,699`、研发点 `+1,710`），Host #1 自动退出释放 UDP `20010`。
    - **第 2 局（同客户端无缝切东欧败北）**：不重启客户端直接切至 `eastern_europe_dom.blk` 拉起无渲染 Host #2（`PID=19676`、`0` 窗/`0` GPU DLL/`0` 异常）→ `0.5s` 自动接入（[东欧重生界面](runtime/d4-runs/d4-accept-20261225-195458/d4_match2_respawn.png)）→ 东欧出车行驶 `23.391m`、开火 `rx_fire=4`（[东欧实战](runtime/d4-runs/d4-accept-20261225-195458/d4_match2_inflight.png)）→ `settle 2` 败北结算平滑返回大厅（[二次返回](runtime/d4-runs/d4-accept-20261225-195458/d4_match2_hangar_return.png)）。
    - **重启持久化与洁净停服**：停服后重新打开 `wt_lobby.sqlite3` 核验 `2` 条战局记录（`poland` 胜 + `eastern_europe` 负）、`battles_played=2`（`1 胜 1 负`）、累计银狮 `100,008,399`、累计研发点 `2,520`、累计出车 `2` 次/开火 `4` 次；`remaining_aces=0`、全端口释放、`E:\WTX\win64\aces.exe` 与 `hosts` SHA-256 零变动。
  - **后置 A5.1/A3 兼容性回归（`PASS`）**：[a51-20261225-195837-batch-summary.json](runtime/a51-runs/a51-20261225-195837-batch-summary.json)（[run_summary.json](runtime/a51-runs/a51-20261225-195837-r1/run_summary.json)，`phase1-main` 0 玩家推进 `+50.95s` / `w1=0.0146m` / `w2=0.0041m`、`phase2-rebuild` 稳态误差 `0.0149m`、`phase3-damage` 静态受击 `gm_on_hit=88` / 对齐 `dt=0.314s` 下 `Host↔Peer2` 196 部件 `[196,50,10]` 逐字节一致 / 三端击毁同步、`env_pass=true`、`aces.exe` SHA-256 未变）。

### 2.63.0.47 同步升级与车库经济/成员组补强（2026-12-26，已通过）
- **原生 `2.63.0.47` 迁移（`U0–U4`）**：切换至官方未修改版 `D:\Program Files (x86)\WarThunder\win64\aces.exe`（`138,400,848` B，SHA-256 `DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8`），同步更新 `native/rva_263_0_47.h`、DX11 `Driver3dDesc*` ABI、`BaseTexture` vtable[8]、DaNet 包 ID `+3` 偏移（`0x5A/0x5B/0x63/0x66`）、`0x4657` 协议号、`OpenMutexA`/`CreateMutexA` 多开隔离、`RVA_WORLD_AIM_TARGET=0x8059780`、`dm_data->parts/pcount=+0x4A8/+0x4B0`、`MPlayer::respawnBaseId=0xC10`、`.clog` 密钥 `0x7244140` 与资产目录。
- **`2.63.0.47` 价格、改装件与弹药目录同步**：
  - 新增只读构建脚本 [tools/Build-PriceCatalog.py](tools/Build-PriceCatalog.py)（基于 `char.vromfs.bin` 的 `config/wpcost.blk`、`config/modifications.blk`、`config/warpoints.blk`、`config/crew_skills.blk`），重新生成：
    - [lobby/data/char-261/cln_get_price_ex.bin](lobby/data/char-261/cln_get_price_ex.bin)：`Common.aircrafts` 与 `Chinese.aircrafts` 均更新至 `3,529` 辆载具（覆盖 `f_35a_germany`、`cn_vn_20`、`it_c1_ariete_hitfact_mk2`、`fr_vbci_philoctetes` 等新增载具及 `ef_2000a_aesa`、`f_15ex` 等旧载具的 `2.63` 新改装件与新武器/挂载，打包后 `805,991` B）。
    - [lobby/data/mod_children.json](lobby/data/mod_children.json)：更新至 `819` 个父项，补齐 `2.63.0.47` 新增父→子消耗品/弹药映射。
    - [lobby/data/crew_skills.json](lobby/data/crew_skills.json)：导出 `4` 档技能点包、`17` 个分类与 `78` 项技能的 `min`/`max`/`level_exp`。
  - 修复 [lobby/account_store.py](lobby/account_store.py) 两处边界缺陷：`set_modifications_enabled()` 对免费默认改装件兜底初始 `count=1`（同时保留模板消耗品 `count=30`），防止重启清理误删卸载记录；`buy_weapon()` 重复购买同武器改为 `MIN(999, count + excluded.count)` 累加数量。
- **成员组升级全链路持久化**：
  - 在 [lobby/lobby_server.py](lobby/lobby_server.py) 路由 `cln_purchase_skill_points`、`cln_upgrade_crew`、`cln_specialize_crew`，直接落库并返回更新后的 `entitlements_blk`。
  - 在 [lobby/account_store.py](lobby/account_store.py) 为 `account_crews` 新增 `skill_points_raw`、`skills_json`、`unit_specs_json` 三列并支持旧库 `ALTER TABLE` 无损热迁移；严格对齐 `aces.exe` 协议：`skillPointsManualChanges`（`TYPE_INT64`，`1` 展示技能点 = `100` 内部值）、`crews.<cN>.<category>.crewMember_0.<skill>`（`TYPE_INT64`）与 `aircrafts.spec`（`0` 基础 / `1` 专家 / `2` 王牌，扣减 `cln_get_price_ex.bin` 对应 SL/GE）。
- **大厅 Web 管理台、鉴权与跨网发布包（2026-12-26）**：
  - 新增零依赖单页大厅 Web 管理台 [lobby/admin_ui.py](lobby/admin_ui.py)（`GET :43173/`、`/ui`、`/admin`），集成总览、房间快照（`GET /api/rooms`，已脱敏）、活跃战局与踢人（`POST /api/battle/kick`）/结算/强停、账号开号/改名及历史战绩。
  - [lobby/lobby_server.py](lobby/lobby_server.py) 支持可选 `--admin-token`（环境变量 `WT_LOBBY_ADMIN_TOKEN`）恒定时间鉴权（未开启时保持 100% 向后兼容；`/api/internal/*` 放行回环供无渲染 Host 调用；`/account/rename` 校验 `short_token` 或管理员令牌）。
  - [tools/Start-LobbyServer.ps1](tools/Start-LobbyServer.ps1) 补齐 `-BattleAdvertiseIp`/`-AdminToken`/`-AcesPath`；[tools/Start-LobbyClient.ps1](tools/Start-LobbyClient.ps1) 支持 `2.63.0.47` 路径自动探测与 SHA-256 校验；新增零 Python 双击入口 [tools/Launch-LobbyClient.bat](tools/Launch-LobbyClient.bat)。
  - [tools/Build-ReleaseBundle.py](tools/Build-ReleaseBundle.py) 新增 `lobby-full`（`1.47 MB` / `77` 文件）与无私钥 `lobby-client`（`384 KB` / `11` 文件）便携发布包，均通过 `manifest.json` SHA-256 解压校验；全量单元测试更新至 **`35/35 OK`**（[tests/test_lobby_admin.py](tests/test_lobby_admin.py)）。
- **验证结论**：
  - 单元测试：`python -m unittest discover -s "e:\GPT Work\wt-aces-server\tests" -v` → **`32/32 OK`**（[tests/test_hangar_economy.py](tests/test_hangar_economy.py) 新增 `2.63` 新旧载具改装件/弹药/武器与成员组升级/旧库热迁移全链路用例）。
  - 实机回归：A5.1/A3 2 轮回归 `overall_pass=True`（[批次汇总](runtime/a51-runs/a51-20261226-024326-batch-summary.json)）；`U3c` 自定义房重生与纯 `SendInput` 操控 `5/5 PASS`（[U3c 汇总](runtime/d3-runs/d3-accept-20261226-030844/run_summary.json)）；实机车库确认新旧载具改装件/弹药与成员组升级均无新问题后已优雅关闭服务与客户端并完整保留 [wt_lobby.sqlite3](runtime/lobby-manual/wt_lobby.sqlite3)。
  - 完整性：官方 `D:\Program Files (x86)\WarThunder\win64\aces.exe` SHA-256 保持 `DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8`，未改动官方目录、`E:\WTX` 或 `hosts`。

### 终验留待项
- **A5.2b（跨物理机局域网联机验证）**：保持暂缓，待具备第二台物理电脑后执行跨物理机防火墙、真实网卡、LAN RTT、时钟偏差与多局联机终验。

### 同步误差计算口径
- **坐标系与公式**：采用 Dagor 世界坐标 `(x, y, z)`（单位：米），计算三维欧氏距离 `sqrt((xA - xB)^2 + (yA - yB)^2 + (zA - zB)^2)`，同时附记水平距离差与航向角差。
- **对齐与统计口径**：
  - **主验收指标（稳态最大值）**：操控结束后静置 `2.0s` 稳态窗口，以服务端权威 `mission_time` 对齐，取三端两两误差（`Host↔P1`、`Host↔P2`、`P1↔P2`）的 **最大值（Max）** 对比红线（本机 `<= 0.05m`、跨机 `<= 0.20m`）。
  - **运动过程辅助指标（可选）**：按 `mission_time` 对齐分别记录 `P95` 与 `Max`，单独列明，不与稳态红线混算。

### 全局共同底线（A5.0–A5.3 通用）
- Host 不依赖本地玩家，`window_count = 0`、受监测图形 DLL 加载数 `= 0`、`exception_count = 0`。
- 基准文件 `E:\WTX\win64\aces.exe` 零修改（SHA-256 保持基准值）。
- 全程 `.clog` 不触顶 60 MiB 截断。
- 停服后残留测试 `aces.exe = 0` 且 UDP `20010` 端口完全释放。
- 每轮保留各端原始记录和 PASS / FAIL 结论；缺失关键证据的项目标记为**待复核**，不计为通过。
- 范围边界：暂不扩展 AI、版本适配或更大并发规模。

### 停止与失败处理规则
- **立即中止条件**：运行中一旦出现以下任一情况，立即中止当前轮次与后续阶段：
  1. 基准客户端 `aces.exe` 指纹变化或核心基线文件被实质改动；
  2. Host 加载任意受监测图形 DLL 或创建 OS 窗口；
  3. Host 或 Peer 发生未捕获异常、生成 `.dmp` 崩溃文件或非预期退出；
  4. 停服后仍有残留测试 `aces.exe` 或 UDP `20010` 端口未释放；
  5. 任意节点 `.clog` 触顶 60 MiB 截断。
- **保留现场原则**：将当前 `run_id` 标记为 `FAIL` 或 `ABORTED`，完整保留报告、周期采样、`.clog`、环境 diff 快照与进程/端口状态；**不自动静默重试覆盖现场，也不自动清理或修改用户目录及 `E:\WTX`**。

## 当前开发范围

- **仅部署无渲染专用服**。服务端应能在没有本地玩家、游戏窗口和图形渲染环境的条件下加载任务并持续推进世界。隐藏窗口或最小化运行不满足验收条件。
- **当前开发基准版本**。已于 2026-12-26 完成从历史 `2.61.0.64` 到官方未修改版 `2.63.0.47` 的同步升级与全链路验证；历史 `2.61.0.64` 验收记录保留供追溯。
- **仅保留基本受击测试**。使用静态测试目标，观察受击后的损伤状态并支持重置。暂不开发、修改或复用原生 AI 行为。
- **核心模拟保真度**。直接由 `aces.exe` 原生 Dagor 引擎承担 100% 原版弹道物理、3D 装甲网格求交、等效厚度/跳弹、穿后破片散射与内构 DamageModel，不外部重写或近似模拟。

## 已知情况

当前验证使用项目自己的启动流程，不依赖早期 WTX 诊断材料。下方 2026-12-13 的前置检查和暂停记录仅保留为历史。已验证的结果限于所测版本、任务及本机环境。

| 检查对象 | 当时的文件版本 |
| --- | --- |
| 官方客户端（当前） | `2.63.0.47` |
| WTX 客户端（历史） | `2.61.0.64` |
| 隔离客户端（历史） | `2.61.0.60` |

## 复核客户端版本

当前基准文件 `D:\Program Files (x86)\WarThunder\win64\aces.exe` 大小为 `138400848` 字节，SHA-256 为 `DC1E72E96CBDF2D9B47554268A2BCD9025AEB15EBE3E14B5A8CAC8A9C9C87AE8`。若指纹变化，单独记录差异，保留上述开发基准。

在本项目根目录运行 PowerShell 命令，读取文件版本、大小和 SHA-256。脚本只读取指定文件，不启动客户端。

```powershell
.\tools\Get-ClientInfo.ps1 -Path 'D:\Program Files (x86)\WarThunder\win64\aces.exe'
```

## 首轮验证目标

- [x] **A1 无渲染运行**。已实测通过：在不依赖图形渲染器、0 个 OS 窗口、0 个 GPU 图形 DLL、0 异常的前提下原生加载 `aaa_poland_dom.blk`（波兰地图），并在无外部联网/无真实玩家客户端接入时验证仿真时钟持续单调推进 35.91 秒（`act_scene_ticks = 339928`）。已记录原生任务控制接口与外部依赖。
- [x] **A2 双客户端验证**。已实测通过：完成无头三端同步（A2-3b）与可视化 DX11 双窗口客户端联调无渲染服务端（A2-4），两位玩家分别独立操控各自实体，三端位置同步误差收敛至厘米/毫米级（`0.000m–0.020m`）。
- [x] **基础受击测试**。已实测通过：零 AI、静态目标环境下由原生 Dagor 引擎运行实弹弹道、3D 装甲穿透、穿后破片散射与内构 DamageModel，`Host` 与受击端 `Peer2` 全部 196 部件数值 100% 一致，三端击毁标记与击杀播报同步，并完成独立重置复测。
- [x] **战局生命周期**。已实测通过：双客户端全部退出后无渲染服务端在 0 玩家状态下继续稳定推进仿真时钟 `+32.183` 秒（`0` 异常/`0` 窗口/`0` GPU DLL），且洁净停服后可在同端口 `20010` 完整重建新战局。

## A1 检查记录（2026-12-13）

**独立原生引导路径已通过 A1 运行验收（2026-12-13，Probe #19）。** 基准文件 `E:\WTX\win64\aces.exe`（`2.61.0.64`，SHA-256 `0453717B661B6FA112BF632983C3F2C94CFE4E74D7BDEEA003A7656BB946BF95`）未被修改且保持匹配。注意下表为早期使用只读检查脚本 `.\tools\Test-A1Prerequisites.ps1` 检查 `E:\WTX\.wtx\app` 旧诊断准备材料的记录；实际 A1 验收通过下面的独立原生 `drv3d_stub` 引导路径完成，不依赖 WTX 诊断准备材料。

在项目根目录运行下列只读检查。输出仅反映本机文件状态。

```powershell
.\tools\Test-A1Prerequisites.ps1
```

以下路径相对于 `E:\WTX\.wtx\app`。

| 检查项 | 本机结果 |
| --- | --- |
| 构建匹配 | `isolated/metadata/experiment-patches.json` 的产物指纹匹配当前 `aces.exe`，源文件指纹以 `f6252ec2` 开头。`patch_client.py` 第 14 行要求的源文件指纹以 `d0f0b19f` 开头。该清单无法通过 `prepare_battle_worker.py` 第 96 行的校验。 |
| 任务准备 | `prepare_battle_worker.py` 第 91 至 93 行读取并核验 `native-hall/backups/aces-pristine-analysis.bin`，该文件缺失。 |
| 启动入口 | `launch_battle_worker.py` 第 119 行读取 `worker-stage.json`。在 `qa/battle-worker` 下未找到已准备的任务记录。 |
| 渲染依赖 | `native_launch_args.py` 的诊断参数关闭声音。`native-hall/worker_bootstrap.nut` 第 403、482 行所在的单人任务路径仍调用 GUI。未确认独立无渲染入口。 |
| 模拟时钟 | `native-hall/worker_world.das` 第 173 至 210 行按指定实体筛选物理事件。缺少该实体的事件时，无法据此判断世界是否暂停。 |

上述缺项仅影响旧 WTX 诊断流程，不再是当前阶段的阻塞项。当前 `runtime/a1-probe` 报告的末次任务时间为 31.30 秒、`act_scene_ticks = 302944`，与早期 Probe #19 的记录不同，不应作为同一次采样引用。

### 静态分析结果（`aces.exe` `2.61.0.64`）

- 基准文件内 `drv3d_pc_multi`（`0x309B7A0`）仅编译了 `DX11`、`DX12`、`VULK` 三套驱动，未编译 `drv3d_stub` / `null` 驱动；`DagorWinMain`（`0xF01A30`）在启动阶段无条件调用 `dagor_init_video`（`0x44E3770`）；Vulkan `headless` 仍依赖 Vulkan 渲染环境。
- 基准文件静态导入包含 `USER32.dll`、`GDI32.dll`、`gdiplus.dll`，未静态导入 `d3d11.dll`、`d3d12.dll`、`dxgi.dll`、`vulkan-1.dll`。引擎通过 Dagor 的 `D3dInterfaceTable`（`d3di` 位于 RVA `0x8038E18`，共 250 个槽位 / 191 个存在 `.text` 直接引用）与 `Driver3dDesc`（`0x80395E8`，208 字节）调度渲染，并保留了 `AcesHost` / `Multiplayer::srv*` 等权威服务端代码。
- 当前 A1 验证路径：不修改 `E:\WTX\win64\aces.exe`，不依赖 `wt-server` 或 WTX 运行时，在挂起启动阶段注入独立的原生 `drv3d_stub` 与无窗口引导 DLL 进行实测。

### A1 原生无渲染引导实测记录（2026-12-13）

已在 `E:\GPT Work\wt-aces-server\native\` 与 `tools\Dump-A1Targets.ps1` 构建独立验证工具（`build\wt_aces_launcher.exe` + `build\wt_aces_headless.dll`，`docs\a1-binary-map-2.61.0.64.json`）。`E:\WTX\win64\aces.exe` 文件版本与 SHA-256 保持不变。

- **已验证通过项**：
  - 挂起启动并注入 `wt_aces_headless.dll`，接管 `select_driver`（`0x309B7A0`）、`d3d::init_driver`（`0x309DBE0`）、`d3d::init_video`（`0x309D8B0`）、`Win32Window::init`（`0x33A9180`）、`WinSplash`（`0x44E3890`）、WTX 用户目录（`0x50D7BD0` 重定向至本仓库 `runtime\a1-probe\user`）及 IAT `CreateWindowExA/W`、`MessageBoxA/W`。
  - Probe #2–#4 验证了 `d3di` 250 槽位与 0 GPU DLL / 0 OS 窗口引导；因 `shaderModel` 字节序与 `StubTex` 虚表差异阻塞于着色器检索（`[81110007]`，`exit_code = 1`）。
  - Probe #5–#6 修正 `shaderModel = 0x00000005`（`(minor<<16)|major`）与 `StubTex` 锁定虚表后，成功加载 `compiledShaders/game.ps50.shdump.bin` 与 `E:\WTX\compiledShaders\game.ps50-stcode-windows-x86_64.dll` 并通过 14 次 `update_screen`（`exception_count = 0`），阻塞于 `tracer.cpp` `"tracer_head2"` 材质通道检查（`exit_code = 1`）。
  - Probe #7 补齐 `Driver3dDesc` DX11.0 运行时能力位（`desc[0xA4]=0xA6`、`0xA5=0xB6`、`0xA6=0x05`、`0xAD=0x82`）、6 参数 `d3di[24]`（`stub_alloc_ddsx_tex`）及 `StubBuf`/`StubTex` 虚表（`buf_restype = 5`、`buf_lock` 在 `[8]`），越过 `tracer.cpp`，随后因 `BaseTex::makeTmpTexResCopy`（`vtable[23]`）返回 `1` 触发 `0xC0000005`（`RVA 0x31C0CD2`，`exit_code = 2`）。
  - **Probe #8**：补充 `tex_level_count`（`vtable[10]`）与 `tex_make_tmp_copy`（`vtable[23]`）后，进程 **零异常**（`exception_count = 0`、`msgbox_blocked = 0`）、**0 个 GPU 图形 DLL**（`d3d11.dll`、`d3d12.dll`、`dxgi.dll`、`vulkan-1.dll`、`opengl32.dll` 全部 `false`）、**0 个 OS 窗口**（`window_count_for_pid = 0`、`visible_window_count_for_pid = 0`），完成顶点/像素着色器（`slot 43`/`49`）、程序创建与销毁（`slot 39`/`45`/`51`）、2D/立方体/体积/数组纹理及结构化缓冲初始化与 57 次 `update_screen`（`slot 114`），以 **`exit_code = 0x00000000`** 自行正常退出。
  - **Probe #9**：新增 `tools\Read-Clog.ps1`（基于 `RVA 0x72B5700` 128 字节密钥只读解密 `.clog`）、`.game_logs` 与 `cache/das_ast` 写重定向（全部落盘至 `runtime\a1-probe\`，不污染 `E:\WTX`）、`GetClientRect` 拦截及 `quit_game`（`0xEF81A0`）跳板追踪。验证确认零异常、零 GPU DLL、零 OS 窗口、`exit_code = 0x00000000`，并捕获 `quit_game_calls = 1`、`last_quit_caller_rva = 0x2A9E3F`（Squirrel 原生函数绑定分发器），说明系 `gui_start_scene("startscreen", 0)` 中的 Squirrel 脚本主动调用了 `exit_game()`；同时 `.clog` 中出现 `StdGuiRender::init_render: phys res 0x0 == log res`（反汇编 `0x311F9C0` 确认系未实现 6 参数 `d3di[112]` `d3d::getview` 所致）。
  - **Probe #10**：补充 6 参数 `d3di[112]` 视口桩（`stub_getview` 返回 `1280x720`）并修正 `detour_quit_game` 栈扫描后，`StdGuiRender::init_render` 已正确打印 `phys res 1280x720 == log res`（所有图形 DLL 仍为 `false`、`window_count_for_pid = 0`）；但 `gui_start_scene("startscreen", 0)` 仍在 9.19 秒处经由 `0x2A9E3F` 触发 `quit_game`，且随后在退出后渲染重建阶段于 `RVA 0x33D9ACE` 发生 1 次 `0xC0000005` 异常（因 `StubTex::tid` 误用 `0xFFFFFFFF` 而非 Dagor `BAD_TEXTUREID = 0`，`exit_code = 0x00000002`）。
  - **Probe #11**：将 `BAD_TEXTUREID` 修正为 `0u`、驱动名改为 `"DirectX 11"` 并在 `detour_quit_game` 接入 `sqstd_formatcallstackstring`（`RVA 0x0F82CB0`）后，`RVA 0x33D9ACE` 异常完全消除（`exception_count = 0`、`exit_code = 0x00000000`、`window_count_for_pid = 0`、5 个 GPU DLL 全 `false`）；同时捕获到 `quit_game` 调用链为 `gui_start_scene("startscreen", 0)` -> `*FUNCTION [startLogout()] scripts/login/logout.nut:31`。
  - **Probe #12–#13**：新增 `--mission-file`、`--mission-type`、`--level`、`--game-mode` 与 `--mission-desc` 支持，在 `AcesApp::doEnterStartLogos`（`RVA 0x0C6F4F0`）后通过 `DataBlock::ctor_file`（`0x30A20E0`）+ `select_mission`（`0x1797710`）+ `do_start_flight`（`0x1797680`）触发任务加载，并在 `detour_quit_game` 中拦截来自 Squirrel 离线登出路径（`caller_rva = 0x2A9E3F`）的 `quit_game`。Probe #13 成功开始加载 `levels/avg_poland.bin`（`add_collision_landmesh: 256 cells`、`heightmap 2048x2048`、`LTS4` 地形追踪器），随后命中 `fftWater\waterRender.cpp:474` `FATAL ERROR: fft_water: no vfetch!`。
  - **Probe #14–#15**：将 `d3di[12]`（`d3d::get_texformat_usage`）修正为返回 `0xFFFFFFFF`（含 `USAGE_VERTEXTEXTURE = 0x40`）并让 `stub_alloc_ddsx_tex` 从 `ddsx::Header` 读取真实宽高；又将 `get_scratch_buf()` 从 4 MB 扩至 128 MB（按 mip 计算步长）解决地形形变纹理锁写越界（`RVA 0x3723688`）。引擎随后越过 `fft_water`、`load_binary_dump`（含 `RIGz` 可破坏建筑）、`terraformDesc` 与 `daskies` 天空加载，暴露新缺口 `d3di[33]`（`RVA 0x31C0C00` 异常）。
  - **Probe #16–#18**：补全 `d3di[32]` / `d3di[33]` 7 参数纹理拷贝桩与 `BaseTexture::getinfo`（`vtable[21]`），将 `tex_ressize` 改为返回 `1024`（消除 `1622M~2216M` 假显存统计导致的 `strmQuota=-513M+512M` 30 秒等待阻塞），按 `ddsx::Header + 0x08` 掩码推导 `type`（`0/1/2/3`），并在 `d3di[93]` / `[96]` / `[106]` 返回 16 字节对齐 4×4 单位矩阵（消除首帧 `RVA 0x5B72BED` 异常）。Probe #18 在 **40 秒超时运行下实现 0 窗口、0 GPU DLL、0 异常**，完成 `AcesApp::onFlightStart`、`[load] scene ready in 141.10 ms` 与 `TRIG DeclMission::onFlightStart`；同时发现后台线程停在 `virtual LoadingJob::doJob start waiting for button`（等待按键确认继续）。
  - **Probe #19（A1 验收通过）**：反汇编 `LoadingJob::doJob`（`0x141555180..0x1415552CD`）定位全局状态指针 `RVA 0x7BC9A50`（`+0x14=0, +0x15=1` 退出按键等待循环）。在 `d3di[114]`（`update_screen`）自动解除等待后，`build\wt_aces_launcher.exe --timeout-sec 40` 运行 `gamedata/missions/cta/tanks/poland/aaa_poland_dom.blk`（`gameMode = 12`）至 40 秒超时退出，**全部 A1 核心指标均已实测通过**：
    - **无窗口 / 无渲染**：`window_count_for_pid = 0`、`visible_window_count_for_pid = 0`、`cwnd_blocked = 0`、`win_init_blocked = 1`、`splash_blocked = 1`、`msgbox_blocked = 0`。
    - **零 GPU DLL 加载**：`d3d11.dll = false`、`d3d12.dll = false`、`dxgi.dll = false`、`vulkan-1.dll = false`、`opengl32.dll = false`。
    - **零异常稳态运行**：`exception_count = 0`，`loading_wait_dismissed = 1`，`quit_game_suppressed = 2`，`timed_out = true`，`exit_code = 0x00000000`。
    - **任务加载与 0 玩家（无真人客户端）仿真时钟推进**：`.clog` 验证 `11.56s` 切入 `AcesMission::setStatus MISSION_STATUS_UNDEF -> MISSION_STATUS_RUNNING`，`11.65s` 触发 `AcesApp::onFlightStart`（`MPlayer` 本地离线占位 `pid:0 uid:-1 eid:00000000` 无玩家载具实体生成），`11.66s` `[load] scene ready in 146.01 ms`，`11.67s` 触发 `TRIG DeclMission::onFlightStart`（含 7 个风车动态模型与 `acesdm` 实例）。随后主仿真循环持续执行至 40 秒结束：`act_scene_ticks = 339928`（`headless.log` 末行至 `#341695`），`get_mission_time()`（`0x0C65B80`）从 `0.081871` 连续单调推进至 `35.992344`（`headless.log` 末行至 `36.1751` 秒，`mission_time_delta = 35.910473` 秒，`mission_time_samples` 共 29 条逐秒单调递增记录：`0.054863 -> 1.529740 -> 2.773139 -> ... -> 34.860867`）。

- **已摸清的原生任务控制接口（`aces.exe` `2.61.0.64` RVAs）**：
  - 任务描述符构建与释放：`DataBlock::ctor_file`（`0x30A20E0`）、`DataBlock::~DataBlock`（`0x30A2A40`），支持文本 `.blk`（字段：`name`、`type`、`level`、`mis_file`、`_gameMode`、`environment`、`weather`、`difficulty`），由启动器 CLI（`--mission-file`、`--mission-type`、`--level`、`--game-mode`、`--mission-desc`）经 `WT_ACES_MISSION_DESC` 注入。
  - 任务选择与启动触发：`AcesApp::doEnterStartLogos`（`0x0C6F4F0`）、`select_mission(const DataBlock* misBlk, int copyFlag)`（`0x1797710` -> `MissionManager::selectMission` `0x1278700`）、`select_mission_full`（`0x1797750`）、`do_start_flight()`（`0x1797680`）；已验证游戏模式枚举（`GM_TEST_FLIGHT = 2`、`GM_SINGLE_MISSION = 3`、`GM_BENCHMARK = 7`、`GM_USER_MISSION = 9`、`GM_DOMINATION = 11`、`GM_SKIRMISH = 12`）。
  - 加载等待与退出控制：`LoadingJob` 全局指针（`0x7BC9A50`）、`gui_load_scene`（`0x1767FE0`）、`quit_game`（`0x0EF81A0`）。
  - 仿真循环与时钟观测：`acesApp_actScene`（`0x0C8A850`）、`get_mission_time()`（`0x0C65B80`）。
  - 下一阶段（A2）联机托管入口定位：`Multiplayer::constructAcesHost`（`0x05BDA8C`）。

- **外部依赖清单与隔离状态**：
  - **零运行时依赖**：不依赖 `E:\GPT Work\wt-server`、不依赖 WTX Python 启动器或调试准备包。
  - **只读客户端依赖（来自 `E:\WTX`）**：基准可执行文件 `E:\WTX\win64\aces.exe`（`2.61.0.64`，SHA-256 保持未变）、`.vromfs.bin`（`aces`、`char`、`mis`、`game`、`wwdata`、`gui` 等）、`content\` 地形与模型资源包（`avg_poland.bin`、`tanks.grp`、`fx.grp` 等）以及 `compiledShaders\game.ps50.shdump.bin` / `game.ps50-stcode-windows-x86_64.dll`。
  - **运行期写盘隔离**：`WTX` 用户目录（`0x50D7BD0`）、`.game_logs`（含 `.clog` 与 `.dmp`）、`cache/das_ast*` 已重定向到本仓库 `runtime\a1-probe\`（`user\`、`game_logs\`、`cache\`）。实测发现 `E:\WTX\config.blk`（1633 字节）与 `E:\WTX\cache\binary.2.61.0` / `vpacks` 空目录时间戳在启动时仍有触及；后续可在 A2 阶段进一步将 `config.blk` 读写重定向至运行期沙箱目录。

- **当时的后续任务（A2，已完成）**：
  - 调研并接入 `Multiplayer::constructAcesHost`（`0x05BDA8C`）与局域网监听端口配置，启动权威服务端会话并接入两个客户端实体进行双端状态同步验证。

## 历史暂停记录（2026-12-13，已恢复）

以下为 2026-12-13 暂停时的 A2-1 状态。2026-12-14 已完成双客户端验证，结果见下方首轮里程碑记录。

### A1（已通过，Probe #19）
- 无渲染、无 OS 窗口、5 个 GPU DLL 均未加载、`exception_count = 0`。
- 原生加载波兰任务后进入 `onFlightStart`，`act_scene_ticks = 339928`，`get_mission_time()` 从 `0.081871` 连续推进到 `35.992344`。

### A2-1（部分完成）
- 启动器新增 `--role offline|host|peer`、`--bind-ip`、`--connect-ip`、`--port`、`--session-id`、`--key`。无头 DLL 新增 `SessionParams` 补丁（`RVA 0x1337890`）、`select_training_mission`（`0x17977E0`）、`AcesApp::connectToHost`（`0x0C8F220`），并把 `config.blk` 的写入重定向到各自的 `runtime` 沙箱。
- **Host 单测（已验证）**：`runtime\a2-host` 单独运行 30 秒，`.clog` 记录 `onCreateSession : sessionId:1e240 numSlots = 16` 和 `Multiplayer::constructAcesHost socket`，报告 `mp_is_host = true`、`exception_count = 0`、`mission_time` 推进到 `7.10`。同一份日志里出现 16 个 `MULP [pid:0..15] new owned unit arrived`，说明原生已生成玩家席位和实体。
- **Host + Peer 联调（未得出结论）**：
  - 一次联调里 `Get-NetUDPEndpoint` 观察到 UDP 20010 已被 `aces` 进程绑定。
  - Peer 报告显示 `peer_connect_called = 1`、`peer_connect_result = 1`，但同时 `mp_ptr_nonnull = false`、`act_scene_ticks = 1`，也出现过 `exit_code = 0xC0000005`（未做 RVA 分析）。
  - 联调脚本把 Host 运行目录截断成了 `E:\GPT`（已清理），联调回执前后矛盾，没有可靠的双端日志。
  - **不能认定握手成功。**
- 未开始：双客户端分别控制不同实体、世界状态一致性、可视化窗口验证、基础受击测试、战局生命周期。

### 已知遗留
- `E:\WTX\config.blk` 与 `E:\WTX\cache\binary.2.61.0`、`vpacks` 目录的时间戳在 A1 阶段的运行里被触及。`config.blk` 的写重定向到 A2 才加入。恢复工作时应先确认 `E:\WTX` 是否仍无实质改动。
- 联调时必须给带空格路径的参数加引号，每个角色必须使用独立的 `--runtime` 目录。

### 当时的排查计划（历史记录）
1. 单独重跑 Host（`--timeout-sec 55`）再启动 Peer，路径全部加引号，分别读取两端 `.clog` 里的 `MULP`、连接、拒绝、断开记录。
2. 对 Peer 的 `0xC0000005` 做 RVA 反汇编。
3. 握手确认后，再做双实体控制与状态一致性验证，最后做可视化窗口验证。

## 首轮里程碑通过记录（2026-12-14）

所有首轮验证目标已在 **不修改 `E:\WTX\win64\aces.exe`** 的前提下全部实测通过（`native\wt_aces_headless.cpp` -> `build\wt_aces_headless.dll`、`native\wt_aces_launcher.cpp` -> `build\wt_aces_launcher.exe`）。

### 1. A2 双客户端验证（无头 A2-3b 与可视化 DX11 A2-4）

- **关键根因修复（`aces.exe` `2.61.0.64` RVAs）**：
  - 在服务端激活已进入战斗的远端玩家单位（`pid >= 1`）时调用 `Unit::initRole(u + 0x50)`（`RVA 0x0FFB1A0`）并清除 `MPlayer + 0x1D8` 的 `IS_BOT` 标记，使权威端 `unit[0x58]`（`NetRole`）由 `7`（本地权威）正确切换为 `5`（远端权威 `ROLE_REMOTELY_CONTROLLED_AUTHORITY`）。
  - 在推进服务端 `mp_state -> 7` 时清除 `Multiplayer::isolatedMode`（`mp[0x69]: 1 -> 0`），解锁 `Multiplayer::update` 内的阴影实体状态包（`sendGroundModelsData` `RVA 0x1368FE0` -> `deserializeGroundModelsData` `RVA 0x13748D0`）、投射物与可见性同步。
  - **仅客户端（`--windowed`，Host 严格禁止）**开放原生 DX11 窗口渲染时，通过 `WorldRenderer::render`（`RVA 0x1A61A70`）与 `LandMesh::setBiomeVars`（`RVA 0x4FCB2D0`）跳过异步关卡加载（`$0A`）完成前的半初始化 3D 帧，避免过早渲染异常。
- **A2-3b 无头三端分时操控实测（`runtime\a2-host`、`a2-peer1`、`a2-peer2`）**：
  - **无渲染服务端**：`window_count_for_pid = 0`，全部 5 个 GPU DLL 为 `false`，`exception_count = 0`，`mp_state = 7`，`role = 5`，接收控制包 `rx_b08b = 3101`、广播同步 `sync_tx = 733473`。
  - **错时独立控制（零串控）**：Window 1（`pid=2` 行驶 `22.419m` 时 `pid=1` 位移 `0.000m`）；Window 2（`pid=1` 行驶 `61.706m` 时 `pid=2` 位移 `0.000m`）。
  - **三端状态一致性**：`pid=1`（行驶 `61.76m`）终态位置误差 `Host↔P1 = 0.0163m`、`Host↔P2 = 0.0050m`、`P1↔P2 = 0.0203m`（航向误差 `<= 0.06°`）；`pid=2`（行驶 `22.52m`）终态误差 `0.0000m–0.0156m`（航向误差 `0.00°`）。
- **A2-4 可视化 DX11 双窗口客户端联调无渲染服务端（`runtime\a2-vis-host`、`a2-vis-peer1`、`a2-vis-peer2`）**：
  - 无渲染服务端（`PID 34104`）保持 `win = 0`、全 GPU DLL `false`、`exc = 0`、`mt: 0.083 -> 90.132s`；Peer1（黑豹 D）与 Peer2（四号 H）均为真实 DX11 可见窗口（`d3d11.dll/d3d12.dll/dxgi.dll = true`、`exc = 0`），两窗口同步误差 `0.0000m–0.0164m`（航向误差 `0.00°`）。
  - 已留存 3D 实时渲染截图：`runtime\a2-vis-host\dual_clients_desktop.png`、`runtime\a2-vis-peer1\window_capture.png`、`runtime\a2-vis-peer2\window_capture.png`。

### 2. 基础受击测试与重置复测（零 AI、静态目标、100% 原生 Dagor 物理与 DM）

- **测试任务与控制链**：新增零 AI 静态受击任务 `missions/a2_poland_damage.blk`（`isBotsAllowed:b=no`、`attack_type:t="dont_aim"`），黑豹 D（`pid=1`）位于 `(2008.0, 3.86, 2146.6)` 面向 `+X`，静止四号 H（`pid=2`）位于 25 米正前方 `(2033.0, 3.845, 2146.6)`。通过 `--aim-target 2033.0,5.35,2146.6` 写入世界瞄准全局坐标 `0x7BC1480..0x7BC1488`，通过 `unit + 0x29A8` 位 0 触发主炮（`0xF01B` `GmDoStartFire` 全网复制），并在服务端玩家单位激活后调用原生 `GroundModel::setDamageMode(u, 4, 1)`（`RVA 0x438E90`）解除出生免伤状态（`unit + 0x21BC: 0 -> 4`）。
- **首次测试（`runtime\dmg-run1-*`）**：
  - 开炮前目标四号 H（`pid=2`）为完好无伤状态（`0/196`，首次命中在 `mt = 30.076`）。黑豹 75mm KwK 42 主炮实弹命中后，服务端 `do_part_damage_offender_gm_onHit`（`RVA 0xC16460`）记录 `gm_on_hit = 80`，静态目标全程几乎未移动（`disp = 0.014m`）。
  - 四号 H 共计 **`49` / `196` 个部件受损、`8` 个完全损毁（`hpFixed = 0`）**：包含 **5 名乘员全灭**（`driver_dm`、`loader_dm`、`gunner_dm`、`commander_dm`、`machine_gunner_dm` 全部为 `0`）、炮塔水平驱动（`drive_turret_h_dm = 0`）、变速箱（`transmission_dm = 0`）、附加装甲（`ex_armor_04_dm = 0`），以及穿后破片击伤发动机（`engine_dm = 22880`）、炮闩（`cannon_breech_dm = 64856`）、散热器（`radiator_l_dm = 40194`）、15 处弹药架（`ammo_body_30..44_dm`）与 3 个油箱（`fuel_tank_01..03_dm`）。
  - **端到端一致性**：**服务端 `Host` 与受击所属端 `Peer2` 的全部 `196` 个部件 `hpFixed` 100% 逐字节完全一致**（受官方反作弊同阵营权限限制，敌对端 `Peer1` 不下发敌方内构明细 HP，符合原版行为）；同时三端 `Host ↔ Peer1 ↔ Peer2` 单位击毁标志位（`0x08000000` 置位、`0x400` 存活位清除）100% 一致，双方客户端 `.clog` 均记录 `hit_59_80mm_metal_ap` 命中特效、`fire_tank_napalm_small` 起火特效与 `Peer1 击毁了 Peer2 (四号坦克 H 型)` HUD 播报。
- **独立重置复测（`runtime\dmg-run2-*`）**：
  - 全量清空并重启新战局后重复同等流程：目标开炮前仍为无伤态（`0/196`，首次命中 `mt = 31.451`），命中后 `Host` 记录 `gm_on_hit = 82`、`50` / `196` 受损、`8` 损毁、`Host ↔ Peer2` 196 部件仍 100% 字节级一致、三端击毁标志位及命中/击杀特效完全可重现；无渲染服务端全程 `win = 0`、5 个 GPU DLL 全 `false`、`exc = 0`。

### 3. 战局生命周期验证（`runtime\lc-*` 与 `runtime\lc-rebuild-*`）

- **Phase A（双客户端接入 -> 全部退出 -> 0 玩家持续推进）**：无渲染服务端（`--timeout-sec 95`）携双客户端正常联机（`rx_b08b = 552`、`mp_state = 7`）后，双客户端先行退出（剩余 `aces.exe = 1`，进入 0 玩家时刻 `mt_at_zero = 39.746s`）。服务端在 0 玩家状态下继续稳态推进至 `mt_final = 71.929s`（**0 玩家净推进 `+32.183` 秒**，16 次采样 `40.323 -> 70.323` 严格单调递增，期间 `win = 0`、5 个 GPU DLL 全 `false`、`exc = 0`）。
- **Phase B（洁净停服与同端口重建）**：Phase A 全进程清零后（`Remaining aces.exe count = 0`），立即在同端口 `20010` 重建全新战局并接入 `Peer1B` / `Peer2B`（`session_id = 654321`），服务端重新绑定并晋升 `mp_state = 7`，`Peer1B` 驾驶 `32.190m` 三端终态误差 `0.0030m–0.0078m`（`exc = 0`、Host `win = 0`、全 GPU DLL `false`）。

### 4. 基准客户端完整性复核（2026-12-14）

- 复跑 `.\tools\Get-ClientInfo.ps1 -Path 'E:\WTX\win64\aces.exe'`：版本仍为 `2.61.0.64`、大小 `134901760` 字节、SHA-256 仍为 `0453717B661B6FA112BF632983C3F2C94CFE4E74D7BDEEA003A7656BB946BF95`（零修改）；全部实测结束后 `Remaining aces.exe count = 0` 且 `Test-Path 'E:\GPT' = False`。
