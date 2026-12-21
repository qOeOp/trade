# Paper 准入与发布余量按主机推导

状态：已实施（PR #5023 `paper/runs.py` `memory_state`、第 6 节 PR #5086 `runtime.container.compare_child_mib` 与 `LIVE_COMPARE_MEMORY`，2026-12-14 核对）。

2026-12-08。用户 2026-12-07：「我意思是产品能自己获取主机这些数据算这些常量嘛 而不是这些配置都写死」→「授权」，
包括推导出的发布余量可以低于 2048 MiB。换到 6 核 16 GB 的主机时，不改代码，也不改配置。

## 1. 为什么不按上限相加

先试的公式是：预算 = MemTotal − 常驻服务的上限 − 发布余量 − Live 运行的预留。在发布主机上实测（只读：`free -m`、
`docker inspect`、`docker stats --no-stream`、cgroup `memory.peak` 和 `memory.stat`；Paper 运行 4 在跑），
这个公式不成立：

| 容器 | 上限 MiB | 现用 MiB（stats） | 峰值 MiB（memory.peak，含页缓存） | anon MiB |
|---|---|---|---|---|
| ledger | 2048 | 416 | 905 | 434 |
| market-import | 3072 | 300 | 660 | 69 |
| Web | 1536 | 54 | 110 | 27 |
| Paper 控制 | 1024 | 113 | 354 | 109 |
| Live 控制 | 768 | 67 | 587 | 54 |
| oauth2、edge、两个 router、docker-api | 256 + 4 × 128 | 11–48 | 14–59 | — |
| Paper 运行 4：runner / egress | 2304 / 64 | 852 / 22 | 1210 / 26 | — |

主机 4 核，MemTotal 7418 MiB，MemAvailable 5118 MiB，交换区 8 GiB（用了 76 MiB）。

常驻服务的上限合计 9216 MiB，已经超过 MemTotal。上限是天花板，不是实际占用。Live 每日对账的子容器上限 2 GiB，
它启动的回放阶段容器上限 16 GiB（`STAGE_MEMORY_BYTES`）。按上限相加，8 GB 和 16 GB 主机都会拒绝所有 Paper 启动。

## 2. 准入（`paper/runs.py` `memory_state`）

新运行的上限（runner + egress）要放得进：

    free = MemAvailable − H − L − G

- **MemAvailable**：控制器容器里读 `/proc/meminfo`（容器看到的是宿主机的）。常驻服务和所有运行此刻的实际占用都已经算在里面。
- **H，发布交接余量**（`deploy/release_host.py` `RELEASE_MEMORY_MIB`）：交接时并排跑的候选 Web、Paper 控制、Live 控制
  按实测峰值相加，再乘 1.5，加上 Live 空闲检查辅助容器的 256 MiB 上限：⌈1.5 × (110 + 354 + 587) / 64⌉ × 64 + 256 = **1856 MiB**
  （原来是 2048）。峰值取 v0.6.15 交接以后 cgroup 的 `memory.peak`，包含页缓存，所以偏保守：Live 控制 587 的峰值里 anon 只有 54。
  发布在启动候选之前，也要求 MemAvailable ≥ H。
- **L，Live 每日对账**（`paper/memory.py` `live_reserve`）：只要有 Live runner 在跑就预留。组成是对账子容器加回放阶段。
  子容器还没有实测（§5），先按它的硬上限算：`LIVE_CHILD_MIB` = 2048（`live/daily.py` `MEMORY`）。硬上限不会被超过，所以不乘系数。
  阶段峰值用 `runtime.container.stage_peak` 的实测拟合（history-width），乘 1.5。合约数取 Live runner 上限按
  `runner_memory` 模型能容纳的最多合约数，2 GiB 对应 192 个；窗口取 3 个月，阶段峰值为 1491 MiB（2026-12-22 的拟合，不含 metrics：runner 的标签看不出源码是否订阅 metrics）。
  2 GiB runner 时 L = 2048 + 1.5 × 1491，向上取整到 64 = **4288 MiB**。
- **G，已运行容器还能涨多少**：所有在跑的 Paper 和 Live 容器（按 `trade.paper.role`、`trade.live.role` 标签，不分账本），
  每个都是上限减去现用（`docker stats`，不含非活动页缓存）。本账本暂停的运行此刻不占内存，按整个上限算。
  现用要经 `docker-api` 新放行的只读 stats 调用来读（#4928）。

`TRADE_PAPER_MEMORY` 只作为可选的手动上限：设了就再加一条，本账本的预留 ≤ 它。读不到主机时（macOS shell），
只按它判断，不设就用 3584m。`PAPER_MEMORY_FULL` 写出这些数，例如"the host has 4000 of 7418 MiB available; a release
handoff keeps 1856 MiB and running Paper and Live containers may still grow 1296 MiB, which leaves 848 MiB"。

页面每 2 秒列一次，`docker stats` 在发布主机上要 2.1 秒，所以列表复用 30 秒内读到的值；启动和恢复时总是重新读。

## 3. CPU（`runner_cpus`）

新 runner 的 `--cpus` = max(2, (核数 − 1) / (在跑的 Paper 和 Live runner 数 + 1))，最多等于核数。留 1 核给常驻服务；
2 是预热的下限（#4143）。上限只是封顶，CFS 按权重平分，00:01 UTC 几个运行同时再平衡时，谁也不会被饿死。
例子：4 核单独跑时 3，有 1 个在跑时 2；6 核单独跑时 5，有 1 个在跑时 2.5。读不到主机时仍是 2。

## 4. 验收

**今天的 8 GB 主机，运行 4 在跑，没有 Live**：G = (2304 − 852) + (64 − 22) = 1494，
free = 5118 − 1856 − 1494 = **1768 MiB**。一个单合约运行（640 MiB）放得进，两个也放得进。原规则下同一时刻是
min(3584 − 2368, 5118 − 2048) = 1216。

**16 GB 主机，2 个池（每个 224 合约，2368 MiB）+ 1 个 Live 池（runner 2048 + egress 256）在跑，再启动 1 个单合约**：
非运行的基线占用按今天实测，B = MemTotal − MemAvailable − 运行现用 = 7418 − 5118 − 874 = 1426。
free = T − B − Σ上限 − H − L = T − 1426 − 7040 − 1856 − 4288 = T − 14610，所以 MemTotal T ≥ 15250 MiB 时才放得进。
16 GB 套餐的 MemTotal 按今天 8 GB 套餐的比例（7418 / 8192）估计约 14830 MiB，扣掉固定开销后约 15400。
**这一条现在不满足**，原因是对账子容器只能按硬上限 2048 MiB 算。等子容器实测之后，按测得的峰值乘 1.5 替换这个硬上限：
T = 14830 时，峰值要 ≤ 约 440 MiB；T = 15400 时，要 ≤ 约 830 MiB。16 GB 主机还没买，不影响今天。

**8 GB 主机上有 Live 运行时**：L = 4288，再加上 Live 容器还能涨的部分，free 降到 0。Live 运行期间不能启动新的 Paper 运行，
已经在跑的 Paper 运行不受影响。

**最坏情况下 MemAvailable 不会到 0**：准入时刚好用满 free，之后所有 Paper/Live 容器都涨到上限（用掉 G 和新运行的上限），
剩下的还有 H + L。

- 交接实际最多用 1051（峰值，含缓存）+ 256 = 1307 MiB，H 多出 549 MiB。
- 对账最多用子容器上限 2048 加阶段实测拟合 1491，L 多出 749 MiB（阶段超过拟合值的情况见 #4929）。
  这只对不订阅 metrics 的 Live 源码成立：订阅了 metrics 的，对账阶段的上限会加上 metrics 项（#5912），可 L 不算它，
  因为 runner 的标签看不出源码是否订阅（#5912 之前的拟合根本没有 metrics 项，这个缺口早就有）。
- 未计入的只有常驻服务继续上涨：ledger 的 anon 434 MiB，在 GOMEMLIMIT 768 MiB 下最多再涨约 334 MiB；
  market-import 涨的主要是可回收的页缓存。
- 所以交接和对账同时发生时，MemAvailable 仍剩约 549 − 334 + 1091 ≈ 1306 MiB；没有 Live 时剩 549 − 334 = 215 MiB。
  再往下还有 8 GiB 交换区。

## 5. 局限和后续

- 对账子容器没有实测：发布主机上还没有跑过 Live。能找到的替代是同一条回放编排路径（`replay.entry`：导出输入、阶段、
  审计、读报告）：工作站上一次 3 年池回放的编排进程，每 0.5 秒采样一次 RSS，结束前的峰值是 2237104 KiB（2.13 GiB），
  已经超过子容器自己的 2 GiB 上限。每日对账的窗口短得多，但没有实测就不能往下估，所以先按硬上限算。
  下一步在 Binance Demo 上跑一个 Live 池，跨过 00:01 UTC，读对账子容器的峰值；结果支持的话，在后续 PR 里把常量换成实测值乘 1.5。
- Live 每日对账和钱包回放的阶段容器仍然用 16 GiB 上限，而且对账窗口从运行开始一直增长到今天。L 只按 3 个月的窗口预留；
  运行更久时，实际可能超过 L。这一点单独开了 issue #4929（阶段上限没有按 `replay.history.reservation` 收紧）。
- 钱包回放（Live 页面上手动触发）不预留；它运行时，它的实际占用会体现在 MemAvailable 里。
- Live runner 本身不经过 Paper 的准入。Live 启动后 Paper 的 free 会变小，但已经在跑的 Paper 运行不受影响。

## 6. 2026-12-08 更新：对账子容器按回放跨度实测并定上限（#5028）

- 实测（发布镜像，`--cpus 1`，209 个合约的合成运行，导出 1 个进程，含 #5054）：回放 8 天时子容器峰值 951 MiB、
  耗时 400 s；回放 30 天时 1149 MiB、565 s。每天约多 9 MiB：每日对账把伸进本周的每次交易开始从它的预热回放到截止，
  一直不重启的运行，回放跨度就是运行的时长（#5082 记录这个无界增长，改成从检查点回放需要另做设计）。
- 子容器上限 = `runtime.container.compare_child_mib(天数)` = ⌈1.5 × (880 + 9 × 天数) / 64⌉ × 64 MiB；8 天 1472，
  30 天 1728，120 天 2944，一年 6272。只在 209 个合约上测过，合约数没有进公式。
- Live 控制按待对账运行里最早要回放的预热（`live.compare.replayed_from`）算天数；主机的 MemAvailable 减去发布余量
  给不了这么多时，不启动子容器，这些运行当天的记录是 `failed`，代码 `LIVE_COMPARE_MEMORY`，Live 页面显示这个代码。
- L 用同一个函数。Live runner 容器带两个标签，每次创建 runner 时从运行日志算：`trade.live.since` 是之后的对账还可能
  回放的最早预热（进程结束不到 `COMPARE_CARRY_DAYS` = 8 天的交易开始，没有就是创建时间），`trade.live.created` 是创建时间。
  Paper 准入在 runner 创建后 8 天内按 since 算天数，之后按 created 算；阶段按同样的天数折成月数（至少 3 个月）。
  标签缺失或读不了时按 365 天算，准入的说明里写明这一点。
