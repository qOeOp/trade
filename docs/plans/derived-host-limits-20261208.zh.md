# Paper 准入与发布余量按主机推导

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
- **L，Live 每日对账**（`paper/memory.py` `live_reserve`）：只要有 Live runner 在跑就预留。组成是子进程峰值 `LIVE_CHILD_PEAK_MIB`，加上回放阶段峰值。
  阶段峰值用 `runtime.container.stage_peak` 的实测拟合（2026-12-05，history-width），合约数取 Live runner 上限按
  `runner_memory` 模型能容纳的最多合约数，2 GiB 对应 192 个，窗口取 3 个月；两项之和乘 1.5。2 GiB runner 时 L = **3776 MiB**。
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
free = T − B − Σ上限 − H − L = T − 1426 − 7040 − 1856 − 3776 = T − 14098，所以 MemTotal T ≥ 14738 MiB 时放得进。
16 GB 套餐的 MemTotal 按今天 8 GB 套餐的比例（7418 / 8192）估计约 14830 MiB，扣掉固定开销后约 15400。
放得进，但余量不大；对账子进程的实测峰值每多 100 MiB，余量就少 150 MiB。

**最坏情况下 MemAvailable 不会到 0**：准入时刚好用满 free，之后所有 Paper/Live 容器都涨到上限（用掉 G 和新运行的上限），
剩下的还有 H + L。

- 交接实际最多用 1051（峰值，含缓存）+ 256 = 1307 MiB，H 多出 549 MiB。
- 对账最多用 L / 1.5 = 2517 MiB，L 多出 1259 MiB。
- 未计入的只有常驻服务继续上涨：ledger 的 anon 434 MiB，在 GOMEMLIMIT 768 MiB 下最多再涨约 334 MiB；
  market-import 涨的主要是可回收的页缓存。
- 所以交接和对账同时发生时，MemAvailable 仍剩约 549 − 334 + 1259 ≈ 1474 MiB；没有 Live 时剩 549 − 334 = 215 MiB。
  再往下还有 8 GiB 交换区。

## 5. 局限和后续

- `LIVE_CHILD_PEAK_MIB` 不是在真实的 `live compare-daily` 子容器上测的：发布主机上还没有跑过 Live。
  这里取的是同一条回放编排路径（`replay.entry`：导出输入、阶段、审计、读报告）上池回放编排进程的峰值，见 PR 正文。
  第一次 Live 每日对账之后，应该在发布主机上重新测（`memory.peak`）。
- Live 每日对账和钱包回放的阶段容器仍然用 16 GiB 上限，而且对账窗口从运行开始一直增长到今天。L 只按 3 个月的窗口预留；
  运行更久时，实际可能超过 L。这一点单独开了 issue #4929（阶段上限没有按 `replay.history.reservation` 收紧）。
- 钱包回放（Live 页面上手动触发）不预留；它运行时，它的实际占用会体现在 MemAvailable 里。
- Live runner 本身不经过 Paper 的准入。Live 启动后 Paper 的 free 会变小，但已经在跑的 Paper 运行不受影响。
