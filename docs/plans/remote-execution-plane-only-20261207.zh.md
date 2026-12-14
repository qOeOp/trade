# 远程主机只留执行面（设计）

状态：已实施（S1 至 S3 已做，见第 8 节实施记录：`live/prices.py`，`deploy/release_host.py` 给远程 Web 加 `--execution-plane` 且不起 Agent，2026-12-14 核对）。

2026-12-07。用户原话：

> 我只买的8G服务器也没钱扩充 我们是不是该考虑换架构了 大量服务放在本地吃内存 这都是些中断也没关系的服务 和远程服务器通过API接通的只有不能中断 长时间运行的部分 比如跑的paper 跑的live之类的

随后：「派会话出设计」。本文只是设计，不改产品代码，不动发布主机。加内存不在考虑范围内（没有预算）。

本文取代 [`remote-paper-data-split.zh.md`](remote-paper-data-split.zh.md) 里“云端只读研究展示”的那一半（2026-11-06 授权）：研究镜像留在远程，但远程不再展示研究图。那份设计的另一半（研究镜像、独立 Paper 库、Paper 输入捕获）不变。

## 0. 结论

**不需要换架构，只需要给远程主机减重，而且减重要按实测一步步来。** 研究本来就在 Mac 上跑：写账本、回放、市场全量、Agent、doctor 都在工作站的 compose 里（`deploy/compose.yaml`）。远程主机上和研究有关的只有一份重复的只读展示：研究图、市场概览 Node 服务、Agent 聊天。所以“搬到本地”实际做的事是**删掉远程上重复的研究展示**，不需要新的远程 API、同步通道或打包格式。

v0.6.14 本身已经释放了不少（§1）：无 run 时的可用内存从 4692 MiB 升到约 5620 MiB，已经够“全币池 + 1 个单合约”。但这个数是容器刚重启时测的，稳定后会回落，要在运行 24 小时后复测。研究图在发布预热时还会把可用内存瞬时压到 3505 MiB，这一块 v0.6.14 没有动。Paper 一次能放行多少只由一个数决定：`min(3584, MemAvailable − 2048)`（`paper/runs.py` `memory_state`）。每多一个 run 要多出的可用内存如下：

| 想同时跑 | 需要的 MemAvailable（无 run 时） | 比 v0.6.13 实测（4692）多 | v0.6.14 刚重启时（约 5620） |
|---|---|---|---|
| 1 个全币池（209 合约，2304 MiB） | 4352 | 已满足 | 满足 |
| 1 个全币池 + 1 个单合约（640 MiB） | 4992 | +300 MiB | 满足 |
| 1 个全币池 + 2 个单合约 | 5632 | +940 MiB | 差 12 MiB；同时用满 3584 预算 |
| 2 个全币池 | 6656（另需把预算提到 4.5 GiB） | 8 GB 主机做不到 | 做不到 |

推荐方案 B（§8），按顺序做，每一步都先测、可回退：

- **S0**：v0.6.14 运行 24 小时后复测，用户据此说出想同时跑的组合（D4）。如果 v0.6.14 已经够用，就停在这里（选项 A）。另开 issue 查 Paper 控制器在没有 run 时常驻 350–490 MiB 的原因。它是执行面里最大的一块常驻，不该用架构调整去掩盖。
- **S1**：先给 Live 页面找一个不依赖市场概览的价格来源，再加一个开关关掉远程的市场概览 Node 服务（v0.6.14 实测约 145 MiB），做法和已有的 `TRADE_IDE_CHAT` 一样。
- **S2**：把远程 Web 改成只服务执行面。这一步要先补一个不依赖研究图的候选选择器，供桌面上启动 Live 和 Paper 用。改完后，远程不再起研究图的子进程读数（每次 450–768 MiB，Paper 准入看不见这种瞬时占用），发布时也不再预热研究图。
- **S3**：远程不再起 Agent（约 85 MiB）。同时改掉发布时的健康检查、认证探针和手动回退步骤。

按估计，S1 加 S2 之后（概览约 145 MiB 加上研究图的视图缓存），稳定后的可用内存能放下“全币池 + 2 个单合约”。到那时卡住的不再是主机内存，而是 3584 MiB 的 Paper 预算，那是用户的配置。“两个全币池”在这台主机上做不到，减重也改变不了这一点。Dolt 的内存不再调：它常驻的约 500 MiB 和上限无关（`deploy/remote/compose.yaml` 的注释），而且它被杀会连带 Paper 的写入。

## 1. 测量

只用了只读命令：`docker stats --no-stream`、`free -m`、`ps`。时间 2026-12-07，主机是发布主机 `trade-sgp-01`（4 vCPU，7418 MiB）。没有读 `/srv/trade-private`、`/etc/trade/remote.env`、`dolt/service.json` 或任何凭据，也没有重启任何东西。v0.6.13 测量时没有 Paper run 在跑，v0.6.14 测量时有一个（见下）；两次都没有 Live run。

| 容器 | 上限 | v0.6.13（10:55 UTC） | v0.6.14（11:46 UTC） | 进程（v0.6.13 RSS） |
|---|---|---|---|---|
| ledger（Dolt：研究镜像 + Paper 库） | 2 GiB | 537 MiB | 365 MiB | `dolt sql-server` 503 MiB，`ledger mirror` 32 MiB |
| market-import | 3 GiB | 529 MiB | 314 MiB | `market follow --bars-from 2021-11` 505 MiB |
| Paper 控制器 | 1 GiB | 589 MiB | 276 MiB | `paper serve` 481 MiB（没有 run 时） |
| Web | 1.5 GiB | 501 MiB | 245 MiB | `ide.py serve` 276 MiB，市场概览 Node 210 MiB |
| Agent | 1 GiB | 62 MiB | 51 MiB | Node 83 MiB |
| Live 控制 | 768 MiB | 66 MiB | 69 MiB | `live serve` 102 MiB |
| edge、oauth2、两个路由、docker-api | 各 128–256 MiB | 88 MiB | 81 MiB | |
| 宿主（journald 84、dockerd 67、containerd 42、fwupd、snapd…） | — | 约 260 MiB | | |
| `free -m` used / available | | 2725 / 4692 MiB | 2226 / 5191 MiB（含一个全币池 run，runner 411 + egress 20） | swap 用了 89 MiB |

`docker stats` 不计页缓存，`ps` 的 RSS 会把共享页重复计入，所以这两列不能严格相加。

v0.6.14 的两项改动是：`market follow` 每轮起一个进程，轮次结束就退出；远程账本的 Dolt 设了 `GOMEMLIMIT=768MiB`。时间线：

- 11:20 UTC，Web、Paper 控制器、Live 控制、Agent 切到 v0.6.14（`d91409a`）；
- 11:30 UTC，ledger 和 market-import 跟随新版本重建；
- 11:46 UTC 测量时，已经有一个 209 合约的 Paper run 在跑（`CsFundingCarryPool`，上限 2240 MiB）。

| 指标 | v0.6.13 | v0.6.14 | 变化 |
|---|---|---|---|
| ledger | 537 MiB | 365 MiB | −172 |
| market-import | 529 MiB | 314 MiB | −215；11:31 两轮之间只有 66 MiB，导入进程 RSS 120 MiB |
| 无 run 时的可用内存 | 4692 MiB | 约 5620 MiB | 约 +930（实测 5191，再加回 runner 和 egress 的 431） |

这个比较不完全公平。v0.6.13 的数字是容器运行了 27 小时之后测的；v0.6.14 的 Web 才运行了 26 分钟，ledger 才运行了 16 分钟。Web 里 `ide.py` 的视图缓存会随使用增长：v0.6.13 是 276 MiB，v0.6.14 刚启动时是 72 MiB，15 分钟后是 93 MiB。Dolt 的常驻会随读取增长到它的软上限附近。所以 v0.6.14 稳定后的可用内存应该低于 5620，**要在运行 24 小时后用同样的命令再测一次**（S0）。

Paper 控制器不是随运行时间长大的：切换后 4 分钟从 307 MiB 涨到 469 MiB，之后在 276–490 MiB 之间波动（`ps` RSS 约 350–490 MiB）。它在没有 run 时的常驻原因不明，交给 S0 的 issue 去查。

**切换过程中的一次快照（11:27 UTC）** 说明了研究图在远程的真实代价。当时候选 Web 正在预热研究图：

- 它的子进程 `research graph`（RSS 397 MiB）和 `research comparison`（245 MiB）在读账本；
- Dolt 被推到 1.52 GiB（RSS 1.6 GiB），Web 到 716 MiB；
- 主机可用内存跌到 3505 MiB。

这时候想启动一个全币池 Paper run，会被准入拒绝（3505 − 2048 = 1457 < 2304）。去掉的研究展示省的不只是常驻内存，还有这种瞬时占用；S2 去掉的正是这一块。

## 2. 逐服务去留（问题 1）

### 2.1 判据

一个服务留在远程，要满足下面两条之一：

- 它一中断，就会伤到正在跑的 Paper 或 Live（漏单、漏通知、停不下来）；
- 它是 Paper 或 Live 的信任边界，也就是结果必须由主机自己算，不能由写研究的那台机器提供。

两条都不满足的，就不放在远程。

### 2.2 清单

| 服务 | 去留 | 理由 | 常驻（v0.6.14） |
|---|---|---|---|
| Paper 控制器、runner、egress | 留 | 24/7 执行本体 | 276 MiB + 每个 run 的预留 |
| Live 控制、runner、egress、每日对比、按钱包重放 | 留 | 执行本体，以及主机自己做的独立核对 | 69 MiB；对比和重放按需起，有各自的上限 |
| docker-api | 留 | Paper 控制器通往 Docker 的唯一通路 | 7 MiB |
| ledger（Dolt） | 留 | 里面有 Paper 库（执行记录）；研究镜像是 Paper 捕获源码、Live 准备读门槛的来源（§3） | 365 MiB |
| market-import + 市场目录 | 留 | `paper compare`、Live 的 Paper 对账、每日对比、Live 合约条款和成员，都读主机自己从 Binance 导入的归档（§4） | 314 MiB（空闲时） |
| edge、oauth2、ide-router、paper-router | 留 | 手机和浏览器的唯一入口，OAuth 不变（§5） | 约 80 MiB |
| 发布 tick、Telegram 通知 | 留 | 宿主 systemd 定时器 + Live 控制，不另占常驻容器 | — |
| 市场概览 Node | 关（S1） | 今天是 Live 持仓和止损页的价格来源，要先换掉（§5） | 约 145–210 MiB |
| Web（`ide.py`） | 留，只服务执行面（S2） | 去掉研究图、血缘、历史和发布预热 | `ide.py` 276 MiB 里研究图占多少未知（视图缓存最多 8 个，外加 64 MiB 缓存）；主要收益是不再有研究图子进程的瞬时读数 |
| Agent | 删（S3） | `ide/agent` 不调 Paper/Live；研究用的 Agent 在 Mac 上 | 51 MiB → 0 |
| 研究图、Agent、回放、doctor、市场全量、账本写入 | 在 Mac | 本来就在工作站的 compose 里跑 | — |

### 2.3 Paper/Live 的余量

Paper 放行一个 run，要同时满足两条（`paper/runs.py` `memory_state`）：

- 所有 run 的预留之和不超过预算 `TRADE_PAPER_MEMORY`（默认 3584 MiB）；
- 主机 MemAvailable 扣掉新 run 后，仍不少于 2048 MiB（`RELEASE_MEMORY_MIB`，和发布启动候选时要求的是同一个数）。

单合约 run 预留 640 MiB（runner 576 + egress 64），209 个合约的全币池预留 2304 MiB。所以没有 run 时，可预留量 = min(3584, MemAvailable − 2048)。

| 状态 | MemAvailable（无 run） | 可预留 | 能跑的组合 |
|---|---|---|---|
| v0.6.13 实测 | 4692 | 2644 | 1 个全币池；或 4 个单合约 |
| v0.6.14 实测（无 run 时约为 5191 + 431） | 约 5620 | 约 3572 | 1 个全币池 + 1 个单合约；或 5 个单合约。全币池 + 2 个单合约差 12 MiB |
| S1 + S2 之后（估计：概览约 145，`ide.py` 视图缓存约 50–180） | 约 5800–5950 | 3584（预算封顶） | 1 个全币池 + 2 个单合约，正好用满预算；再多就要用户调高 `TRADE_PAPER_MEMORY` |

Live 不走这套预算。Live 控制的上限是 768 MiB，runner、每日对比（2 GiB）和按钱包重放都有各自的上限，起停由用户在 Live 页面操作。不过 Live run 占用的内存会体现在 MemAvailable 里，从而压低 Paper 的余量。所以减重给 Paper 腾出的余量，Live 同样能用上。

准入只在 run 启动那一刻读一次 MemAvailable。之后出现的瞬时占用，准入都看不见：一轮导入（上限 3 GiB）、一次每日对比（2 GiB）、按钱包重放、研究图的子进程读数（450–768 MiB）。这些占用会把已经在跑的 runner 推进交换区，runner 会变慢，但不会被杀，因为它们有自己的硬上限。S2 去掉的就是其中一种。

## 3. Live 准备如何读研究账本（问题 2）

Live 准备时，在 `research_at`（研究账本头）读三样东西：候选源码、收盘历史检验的结论、回放证据。Paper 启动时，把候选源码和必要的父行捕获进 Paper 库。这两步都读主机上的研究镜像。

| 方案 | 做法 | 信任 | 内存 | 结论 |
|---|---|---|---|---|
| A 保留只读镜像（现状） | 主机自己从 DoltHub 公开仓库的 `main` 快进拉取，每 60 秒一次，读的时候固定 commit | 与今天相同（下面说明） | Dolt 进程本来就要为 Paper 库存在 | **采用** |
| B Mac 推候选包 | Mac 把源码、结论、证据打包推给主机 | 包是由写研究、跑 Agent 的同一台机器组装的。主机要么无条件信它，等于 Agent 能给自己的作品打分送进 Live；要么回 DoltHub 去核对，那就是 A 再多一条通道 | 省掉研究库的磁盘，内存几乎不变 | 否决 |
| C 主机按需查 DoltHub SQL API | 主机不留研究库，用的时候按 commit 去查 | 与 A 相同 | 只省研究库的磁盘，Dolt 进程仍要为 Paper 库存在 | 不值得：Paper 启动和 Live 准备多了一个外部依赖 |

**A 不是新的保护，它只是不放松现有的保护。** 镜像会快进到工作站发布出去的任何东西。这些记录虽然要经过 CLI 的检查才能写进账本，但检查也是在那台 Mac 上跑的。另外，新一代账本会改写 DoltHub 的 `main`（AGENTS.md），所以账本历史也不是绝对只追加的。真正独立于 Mac 的核对，是主机自己算的那几项：

- 按钱包重放（`live wallet-replay`）；
- Paper 对账（`LIVE_PAPER_UNRECONCILED`，`live paper-compare`）；
- Live 每日对比。

本设计把这三项和它们读的市场导入都留在主机上，减重不碰它们。所以问题 2 的答案是保持 A 不变。研究镜像本身每 60 秒会自己同步一次，远程 Web 去掉研究图之后，工具栏上的 **Sync DoltHub** 按钮也可以一起去掉。

## 4. `paper compare` 与 Live 的 Paper 对账在哪跑（问题 3）

两者都要用到 run 窗口内的市场归档：分钟数据、MARK、资金费率。

- **留在远程，按需运行，读主机自己导入的市场目录。** 这是信任边界。如果改到 Mac 上跑，或者改用 Mac 推过来的市场文件，那么写研究的机器就能自己评判 Paper 与回放是否一致，Live 启动的 `LIVE_PAPER_UNRECONCILED` 门槛就失去了作用。
- **内存**：从 v0.6.14 起，比较按合约逐个读取。209 个合约、三天的比较，峰值从 1083 MiB 降到 33 MiB（#4783）；比较里的回放阶段仍按研究回放的上限。Live 每日对比的容器上限 2 GiB、一个 CPU，每小时跑一次，跑完即删。这些都是瞬时占用，不是常驻。
- **修剪市场**：主机的市场目录（`--bars-from 2021-11`）只服务四件事：Paper 的成员与覆盖检查、比较、Live 条款、每日对比。缩小范围省的是磁盘和每轮导入时间。v0.6.14 之后，空闲的导入进程已经退出，所以缩小范围不省常驻内存，不作为减重手段。
- **建议**：主机的 `TRADE_MARKET_IMPORT_MEMORY` 按实测的一轮峰值来定。这是收紧上限，属于运维配置，由用户决定（§9 D2）。

## 5. 手机入口（问题 4）

**入口不变。** 链路是 Caddy HTTPS → OAuth2 Proxy（GitHub 团队白名单，`cookie_expire` 8 小时）→ ide-router → Web。未登录访问 `/api/…` 返回 401，同源和 CSRF 检查不变。不新增端口和登录方式，也不开 skip-auth 路由。

**远程 Web 只服务执行面：**

- Paper 页：列表、启动、停止、恢复、比较；
- Live 页：准备、检查账户、按钱包重放、启动、请求停止；
- Runs；
- 单个 run 页，也就是 Telegram 链接 `/?live=<run_id>` 打开的那一页；
- 手机外壳。

**S2 之前必须补上的东西。** 去掉研究图不是“少服务几样东西”那么简单，今天有三条路径依赖它：

| 路径 | 今天依赖 | 远程执行面需要的替代 |
|---|---|---|
| 桌面 Live 启动 | `LiveLaunch.tsx`：候选是“研究图里选中的版本”；读数行来自研究图的血缘组件（`state/liveRun.ts`），选择用 `candidate-detail`（`state/shown.ts`） | 一个候选选择器（研究线 → 版本，推荐版本排在前面），以及一个不经研究图的读数来源 |
| 桌面 Paper 启动 | 启动对话框也用研究图里选中的版本 | 同一个选择器 |
| 手机 Run paper | 只用 `/api/lines` 和 `/api/readings`（`RunPaperSheet.tsx`、`researchReadings.ts`），**不依赖研究图** | 不变，桌面选择器可以复用它 |
| Live 持仓和止损的价格（桌面 `LiveHoldings`、`LiveStop`，手机 `LivePage`、`RunCards`、`StopSheet`） | `/api/overview/snapshot`，即市场概览 Node 服务 | S1 的前提：由 Live 控制提供它在跑的合约的标记价，或者保留概览服务。Paper 控制器目前没有全市场价格接口 |

**去掉的：** 研究图（`/api/view` 和 `/api/events` 中图的部分）、血缘、历史、Agent 面板、发布候选的研究图预热；S1 之后还有市场概览。手机的 Market 页签和 Research 页签依赖概览和研究图。按用户“手机只做紧急用途，关键数字加单一动作”的决定，建议在远程去掉这两个页签（§9 D1）。

## 6. Mac 离线或休眠（问题 5）

远程主机现在就不依赖 Mac 运行，减重之后也一样。

| 部分 | Mac 离线时 |
|---|---|
| Paper/Live 的运行、停止、恢复、封存 | 照常，全在主机上 |
| Telegram 通知 | 照常。Live 控制发 run 的开始、结束、成交、需要关注的情况和每日摘要；发布 tick 发 Paper run 无法恢复、服务不健康、发布失败 |
| 手机入口 | 照常 |
| 研究镜像 | 停在最后一次发布的 `main`。Paper 启动和 Live 准备照样能用这个头，只是看不到新候选 |
| 发布 | 主机自己读 GitHub 的 `deploy-ready`，与 Mac 无关。只有新一代账本切换要等工作站把新一代推到 DoltHub `main`，这和今天一样 |
| 市场 | 主机自己导入，与 Mac 无关 |

减重没有带来新依赖，所以不需要新的离线处理。DoltHub 本身不可用时，镜像停在旧的头，效果和 Mac 离线相同。

## 7. 发布流程（问题 6）

发布平面的结构不变，只是少管几样东西。发布时的探针都是审计检查，每去掉一个都要有替代，不能直接删：

| 现在的探针（`release_host.py`） | 去掉的阶段 | 替代 |
|---|---|---|
| `/api/overview/health` | S1 | Live 页面价格来源的健康检查（如果价格由 Live 控制提供，那么现有的 `/api/live` 已经覆盖） |
| `/api/view?line=…` 预热到 `ready`（最长 30 分钟） | S2 | `/api/lines`：证明候选 Web 能读研究镜像，候选选择器读的就是它 |
| `/api/agent/health`、`/api/agent/agents` | S3 | 不需要替代：远程不再有 Agent |
| 认证探针 `auth_denied` 用的 `/api/agent/health` | S3 | 换成执行面的路径，并且至少探两条路径（例如 `/api/paper/health` 和 `/api/lines`） |

其他变化：

- S3 之后，远程不再创建、切换和保留 Agent 容器，版本交接时少一个上限 1 GiB 的候选。`deploy/remote/README.md` 里的准入比较、手动回退（"Returning to the previous version by hand" 第 3、4 步写的是 `AGENT`）要一起改。
- 不变的部分：tick、`deploy-ready`、按 digest 拉镜像、Web / Paper 控制器 / Live 控制成对切换、compose 服务跟随版本、通知、`failed/` 标记。
- 新一代账本切换不变。主机照旧归档旧一代，从 DoltHub `main` 拉新一代的镜像；推送 DoltHub（旧一代先推到线分支，核对后再改写 `main`）仍由工作站做。
- 工作站不变。Mac 的 compose 照旧跟 `main-ready`；研究 IDE、Agent、市场全量和本地 Paper 都在本地。

## 8. 分阶段迁移（问题 7）

每一步是一个版本（产品代码 + changelog），由发布平面在 Paper 没有操作进行、Live 空闲时切换，不重建正在跑的 run。回退分两种：

- 下一个版本恢复原样；
- 或者在 0.x 里手动回到上一个版本的容器（`deploy/remote/README.md` Rolling back）。

| 阶段 | 改什么 | 释放 | 进入下一步的条件 | 回退 |
|---|---|---|---|---|
| S0 | v0.6.14 已发布（每轮一个导入进程、Dolt 软上限）；实测；开 issue 查 Paper 控制器空闲时 350–490 MiB | 无 run 时可用内存从 4692 MiB 升到约 5620 MiB（有一部分是容器刚重启的效果，见 §1） | 24 小时后复测的可用内存仍不够用户想跑的组合（§0 表） | — |
| S1 | 先给 Live 价格一个不依赖概览的来源；再加一个开关，在远程关掉概览 Node；Market 页签按 D1 处理；改探针 | 约 145–210 MiB 常驻 | 实测；Live 持仓和止损页在 Demo 上显示正常 | 下个版本打开开关；回到 S0 的版本时概览随之回来 |
| S2 | 远程 Web 只服务执行面：桌面 Live 和 Paper 启动用新的候选选择器和读数来源；研究图接口返回明确的拒绝（不是空数据）；发布探针改用 `/api/lines` | `ide.py` 的视图缓存（估计 50–150 MiB）；研究图子进程的瞬时读数（450–768 MiB）；发布预热期间的 Dolt 峰值 | 实测；在 Demo 上从桌面和手机各启动一次 Paper 和 Live | 下个版本恢复完整 Web |
| S3 | 远程不起 Agent；改认证探针、准入比较和手动回退文档 | 约 85 MiB 常驻；交接时少一个候选 | — | 下个版本恢复。注意：手动回到 S3 之前的版本时，要按那个版本的文档带上 Agent 容器 |

**顺序为什么这样排：** S1 用一个开关就能拿到最大的一块常驻内存；S2 是新的界面工作，收益大头在瞬时占用；S3 只省 85 MiB，但要动发布的探针和回退步骤，所以放在最后。

**不做的：**

- 不调 Dolt 的上限：约 500 MiB 的常驻和上限无关，被杀还会连带 Paper 的写入；
- 不把 Paper 库拆成第二个数据库进程：多一个进程反而更费内存；
- 不建从 Mac 到主机的推送通道；
- 不改 Paper/Live 的任何门槛；
- 不改市场目录的唯一写者。

### 实施记录

- **S1**（2026-12-07）：Live 控制读 Binance 公开的 `premiumIndex`，在 `/api/live` 列表里带上未结束的 run 的合约的标记价（`live/prices.py`；中断或未决的 run 也可能持仓），每个 run 按它自己的环境读，Demo run 用 Demo 的价格；只在有人读列表时（页面或发布 tick 的健康探针）每 10 秒读一次，60 秒没人看就停，超过 60 秒的价格不显示。桌面 `LiveHoldings`、`LiveStop` 和手机 `LivePage`、`RunCards`、`StopSheet` 改用它，不再读 `/api/overview/snapshot`。Live 图表的一分钟 K 线原来也来自概览（`/api/overview/minutes`，设计时漏列），改为由 Live 控制按 run 的环境读 Binance 公开 `klines`（`/api/live/minutes/…`）。`deploy/entrypoint.sh` 加了 `TRADE_IDE_OVERVIEW` 开关，发布主机的 Web 设为 0：没有概览时 `/api/overview/` 返回 404，页面的 Market 按钮和手机 Market 页签随之不出现。发布探针去掉 `/api/overview/health`（路由后的 `/api/live` 探针已经覆盖价格来源），发布 tick 的 Web 健康通知改探 `/api/live`。预计释放概览 Node 的约 145–210 MiB 常驻，发布后实测。
- **S2**（2026-12-07）：`ide.py serve` 加 `--execution-plane`，发布主机的 Web 带上它：研究图和它背后的读取（`/api/view`、`/api/events`、`/api/history`、`/api/trial`、`/api/comparison`、`/api/state`、`/api/testing`、`/api/bars`）以及镜像同步 `/api/research/sync` 一律回 409 `RESEARCH_ON_WORKSTATION`，不画图、不起研究图子进程；`/api/lines`、`/api/readings`、`/api/about` 照旧。页面靠 `trade-plane` 标记知道自己在执行面：不跟图，打开在 Runs 页，状态栏说明研究在工作站看；桌面工具栏的线和账本两个控件换成 Version 选择器（`shell/toolbar/VersionWidget.tsx`），按手机 Run paper 的顺序列出各条开放线的版本（推荐的在前，未封存的 run 或正在启动的标出来），选中后 Paper 的 Run paper 和 Live 启动页都用它；Live 启动页的研究读数在没有图时取自 `/api/readings`，所以只有推荐版本有读数，其他版本显示没有读数（只显示，不挡启动）。手机去掉 Research 页签（之前记住的会回到 Runs），桌面去掉 Line-close history 页和 Sync DoltHub。发布探针去掉 `/api/view?line=…` 的预热，`health()` 改探 `/api/lines`（必须 200 且带列表），候选和切换后的路由探针都走它；`lines()` 随之删除。预计释放 `ide.py` 的视图缓存（估计 50–150 MiB）和研究图、历史子进程的瞬时读数（450–768 MiB），以及发布预热时的 Dolt 峰值，发布后实测。
- **S3**（2026-12-08）：发布不再创建 Agent 容器，Web 不再带 `--agent`（页面没有 Agent 窗口）。从还跑着 Agent 的版本发布过来时，这次发布在切换前停掉旧 Agent，日志里记下它（`agent_before` 变成可选），回滚时再启动它；提交后旧 Agent 停着，等它那个版本的 Web 被清理时一起删掉（`Release.prune`），供手动回到旧版本时用。发布探针去掉 `/api/agent/health`、`/api/agent/agents`（远程没有 Agent，不需要替代）；认证探针 `auth_denied` 改探 `/api/paper/health`、`/api/lines`、`/api/live` 三条执行面路径；发布 tick 的 Web 健康通知去掉 Agent 一项；准入比较（`services.settled`）不再要求 Agent 在跑，只在有 Agent 在跑时把它列为不一致。`deploy/remote/README.md` 的手动回退第 3、4 步改成：只有 `OLD` 是 S3 之前的版本时才带上 `AGENT`。`trade-ide-agent` 卷原样保留，不读也不删。预计释放约 85 MiB 常驻，交接时少一个上限 1 GiB 的候选，发布后实测。

## 9. 代价、风险与选项（问题 8）

### 9.1 选项

| 选项 | 内容 | 得到 | 代价 |
|---|---|---|---|
| A 0.6.14 之后什么都不做 | 维持现状 | 不写代码；Paper 可预留 约 3572 MiB（以 24 小时后复测为准） | 远程的概览、研究图、Agent 仍常驻约 200–400 MiB（概览约 145、Agent 约 51，再加上 `ide.py` 运行一天后长出的视图缓存）；研究图子进程、发布预热、多出的候选 Agent 带来瞬时占用；全币池 run 之后基本没有余量 |
| **B 执行面减重（推荐，按实测逐步做）** | S0–S3 | 常驻省约 350–450 MiB，瞬时占用省得更多 | 三个版本；S2 要新做候选选择器；远程不能再看研究图（改在 Mac 上看） |
| C 拆得更彻底 | Paper 库独立、去掉研究镜像、候选由 Mac 推送 | 额外省研究库的磁盘 | 违反 §3 的信任边界；要新的同步机制；多一个数据库进程，内存反而不省 |
| D 换更大的主机 | — | — | 没有预算，不考虑 |

**A 的限度。** v0.6.14 之后，远程上空闲占着的内存已经回收了（导入进程退出、Dolt 有了软上限）。剩下的大头是重复的研究展示，A 不动它们。在 A 下，全币池 run 能起来，但起来之后，发布、每日对比、一轮导入、研究图读数会同时争抢剩下的余量。如果用户只想同时跑一个全币池，A 已经够了。

### 9.2 B 的风险

- **远程不再有研究图。** 用户离开 Mac 时，只能在手机或浏览器上看 Paper 和 Live，不能看研究。这正是用户要的分工，但要写进 `deploy/remote/README.md`。
- **S2 是新的界面工作。** 候选选择器和读数来源会成为 Live 启动路径的一部分，必须在 Demo 上把启动全程走一遍才能发布。
- **估计值没测过。** `ide.py` 常驻里研究图占多少不知道，S1 和 S2 实际能省多少要每步实测，结果记回本文。
- **Paper 控制器空闲时 350–490 MiB 不在本设计的范围内。** 它是执行面自己的常驻，应该单独查（S0 的 issue）。如果查出来能降几百 MiB，可能比 S2 更划算。
- **余量的天花板仍然是 8 GB 和 2048 MiB 的发布余量。** B 改变不了“两个全币池放不下”。

### 9.3 需要用户定的

| # | 决定 | 建议 |
|---|---|---|
| D1 | 远程手机上的 Market、Research 页签是否去掉 | 去掉 |
| D2 | 主机的 `TRADE_MARKET_IMPORT_MEMORY` 是否按一轮实测峰值下调（运维配置，属于收紧上限） | 实测后下调 |
| D3 | S2、S3 之后发布候选变小了，是否把 `RELEASE_MEMORY_MIB`（发布余量，同时也是 Paper 的主机余量）按实测从 2048 MiB 下调 | 先不动，S3 实测后再提。这是放宽检查，需要授权 |
| D4 | 是否在 S0 实测之后按 B 实施；目标是同时跑哪种组合（§0 表） | 用户先说想同时跑的组合，再决定做到哪一步 |
| D5 | S2 之后卡住的是 Paper 预算 `TRADE_PAPER_MEMORY`（3584 MiB，主机配置），是否按实测调高 | S2 实测后再定。它只放宽预算本身，主机仍保留 2048 MiB 的余量检查 |

## 10. 与 Paper/Live 一致性门槛（paper-parity-gates）的关系

另一个会话正在设计 Paper/Live 一致性门槛。本设计不改那些门槛，只约束它们在哪里运行：

- 凡是要用到市场归档、Paper 库或 Live 私有根的比较（Paper 对回放、Live 对回放、Live 对 Paper），都在远程主机上由控制自己的子容器计算，读主机自己导入的市场目录。这与 §4 一致，也是这些门槛有意义的前提。
- 门槛如果要读研究账本，就经主机的研究镜像、在固定 commit 读，不要设计成由 Mac 推送结果。
- 新门槛的比较容器是瞬时内存占用，应该和每日对比一样有自己的上限，并在设计里写明峰值，这样 §2.3 的余量计算才站得住。
- Paper 库和 Live 私有根仍然不进账本、DoltHub 和 Git（AGENTS.md）。

## 11. 设计评审

在一个新的子会话里，按 product-doctor 的方法评审了初稿：先从需求出发自己设计一遍，再读初稿去挑战。评审的结论和本文据此做的修改：

| 评审意见 | 核对 | 修改 |
|---|---|---|
| 初稿 §0 说 S1–S3 后余量约 3.4 GiB、能多跑“一两个单合约”，与初稿自己的数字不符：全币池加 1 个单合约要 +300 MiB，加 2 个要 +940 MiB | 算术成立 | §0 改成按整 run 给出所需内存，并让整个计划以 v0.6.14 的实测为前提 |
| 概览 Node 是 `deploy/entrypoint.sh` 无条件启动的，加一个类似 `TRADE_IDE_CHAT` 的开关，就能拿到 S2 承诺的大部分收益 | 已核对 `entrypoint.sh` | 关概览提前为 S1 |
| S2 会弄坏桌面 Live 启动（候选来自研究图，读数来自血缘组件）；Live 持仓和止损的价格来自 `/api/overview/snapshot`；“Paper 控制器已经有价格”没有依据 | 已核对 `LiveLaunch.tsx`、`useSnapshot` 的调用处 | §5 列出依赖和替代；S1、S2 都加了前提条件；删掉了没有依据的说法 |
| `ide.py` 的研究图在子进程里画；常驻里研究图占多少未知；真正的收益是 450–768 MiB 的瞬时子进程读数 | 采纳 | §2.2、§2.3、§8 改写 |
| S1（删 Agent）为 85 MiB 要动发布探针、认证探针和手动回退 | 已核对 `release_host.py` 的探针列表 | 删 Agent 后移到 S3，并写明要改的探针和文档 |
| Dolt 约 500 MiB 的常驻和上限无关，降上限还有连带 Paper 写入的风险 | 已核对 compose 注释 | 去掉了调 Dolt 那一步 |
| “只追加”的说法过头；方案 A 不提供新的保护，独立的核对是主机自己算的那几项 | 采纳 | §3 改写 |
| 本文推翻了 11-06 授权的“云端只读研究展示” | 采纳 | 开头写明取代关系 |
| 去掉的发布探针是审计检查，必须有替代，不能直接删 | 采纳 | §7 加了探针替代表 |
| 是否需要做：在 v0.6.14 实测之前无法判断 | 采纳，并实测了 | v0.6.14 刚重启时已经够“全币池 + 1 个单合约”；S0 改为 24 小时后复测，够用就停在 A |
