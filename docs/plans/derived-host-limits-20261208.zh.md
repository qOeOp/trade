# Paper 准入与发布余量按主机推导（2026-12-08）

状态：已实施（PR #5023、#5086；`paper/memory.py`、`paper/runs.py`、`deploy/release_host.py`、`runtime/container.py`）。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/derived-host-limits-20261208.zh.md)。

用户 2026-12-07：「我意思是产品能自己获取主机这些数据算这些常量嘛 而不是这些配置都写死」→「授权」，包括推导出的发布余量可以低于 2048 MiB。

## 为什么不按上限相加

发布主机（4 核，MemTotal 7418 MiB）上，常驻服务的上限合计 9216 MiB，已超过 MemTotal，而实际各占 11–434 MiB；对账的回放阶段上限 16 GiB。按上限相加，8 GB 和 16 GB 主机都会拒绝所有 Paper 启动。

## 准入：free = MemAvailable − H − L − G

- **H，发布交接余量**（`RELEASE_MEMORY_MIB`）：并排候选的实测峰值（cgroup `memory.peak`，含页缓存，偏保守）：Web 110、Paper 控制 354、Live 控制 587 MiB，乘 1.5，加 Live 空闲检查的 256 MiB。Web 改为就地替换后不再计它（仪式审查 D1）。
- **L，Live 每日对账**（`live_reserve`）：只要有 Live runner 在跑就预留，等于对账子容器的上限加 1.5 × 阶段峰值；合约数按 Live runner 上限反推。它不算 metrics，因为 runner 的标签看不出源码是否订阅。
- **G**：在跑的 Paper 和 Live 容器各自的上限减去现用。
- `TRADE_PAPER_MEMORY` 只是可选的手动上限；读不到主机时（macOS shell）只按它判断，默认 3584m。
- 页面每 2 秒列一次而 `docker stats` 要 2.1 秒，所以列表复用 30 秒内的值；启动和恢复总是重读。

**CPU**：`--cpus` = max(2, (核数 − 1) / (在跑的 runner 数 + 1))。留 1 核给常驻服务；2 是预热的下限（#4143）。

**后果**：8 GB 主机上有 Live 运行时不能再启动新的 Paper 运行，已在跑的不受影响。钱包回放不预留；Live runner 不经过 Paper 的准入。

## 对账子容器的上限（#5028）

发布镜像、`--cpus 1`、209 个合约实测：回放 8 天峰值 951 MiB、400 秒；30 天 1149 MiB、565 秒，每天约多 9 MiB。上限 `compare_child_mib(天数)` = ⌈1.5 × (880 + 9 × 天数) / 64⌉ × 64 MiB（8 天 1472，30 天 1728，一年 6272）。只在 209 个合约上测过，合约数没有进公式。

- 主机给不了这么多时不启动子容器，当天记录 `failed`，代码 `LIVE_COMPARE_MEMORY`。
- runner 的标签 `trade.live.since`（之后还可能回放的最早预热）和 `trade.live.created`：创建后 8 天内按前者算天数，之后按后者；标签读不了按 365 天算，准入说明里写明。
