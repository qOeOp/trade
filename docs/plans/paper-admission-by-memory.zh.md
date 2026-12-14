# Paper 运行按内存准入（设计）

状态：已实施（固定的 `MAX_RUNNING` 已不在，准入按预留内存，见 `paper/memory.py` 与 `paper/runs.py` 的 `TRADE_PAPER_MEMORY` 预算，2026-12-14 核对）。

2026-11-08。起因：生产上两次 Paper run 撞上固定的 `MAX_RUNNING = 4` 被拒（#2463 已让拒绝看得见）。用户指出，固定个数一方面在资源闲着的时候也拒绝启动，另一方面在资源不够时又挡不住：4 个都是全币池的 run 也能放进来。

## 1. 现状（只读核对，2026-11-08 02:10 UTC）

| 项 | 值 | 出处 |
|---|---|---|
| 主机内存 | 7.24 GiB（MemTotal），可用 4.0 GiB，另有 8 GiB 交换区 | `/proc/meminfo` |
| 并发上限 | 4 个，第一版定的数，从没测过 | `paper/runs.py:35`，[paper-trading-design §资源](paper-trading-design.zh.md) |
| 每个 runner 的内存上限 | 4 GiB，注释写着 "an uncalibrated example value"；egress 256 MiB；runner 没有 CPU 上限 | `paper/runs.py:36-37`，`runtime/container.py:118` |
| 4 个 run 的上限合计 | 4 ×（4 + 0.25）= 17 GiB，是主机内存的 2.3 倍 | 同上 |
| 常驻服务的上限合计 | 约 6.9 GiB：ledger 2、web 1.5（发布交接时有两个）、paper 守护进程 1、agent 1、live 0.75，其余约 0.6 | `docker inspect` |
| 实际用量 | 4 个单合约 runner 各 165–190 MiB、CPU 约 3%，已运行 15–36 小时，未见增长；egress 各约 20 MiB | `docker stats` |
| 全币池 | 不是全市场，是部署配置手选的名单（11-05 时 22 个）。回放峰值 0.415 GiB，单合约 0.207 GiB | [btc-only 验证](https://github.com/qOeOp/trade/blob/d6f7c26a2211cdb21e6ac079984f2dd792af828d/docs/plans/doctor/2026-11-05-btc-only-validation.zh.md) |
| 实时全币池 run 的内存 | **没测过** | — |
| 超过上限时 | Docker 杀掉容器，`OOMKilled` 写进封存记录 | `paper/runs.py:252` |

结论：现在的个数上限和每个 run 的内存上限都和主机对不上。常驻服务的上限已经接近主机内存，所以按这些上限去算，留给 paper 的余量几乎为零。真正保护着主机的只是实际用量碰巧很低。如果 4 个 run 同时涨到各自的上限，主机会进入交换区抖动，ledger 和 web 会跟着变慢。10-19 那次全池回放涨到 48 GB、耗尽交换区，就是这种情况。

## 2. 设计：按预留内存准入，不按个数

每个 run 启动时预留一块内存，这块预留同时就是它在 Docker 里的硬上限（`--memory`）。是否放行，看的是预留量，不是个数：

1. **每个 run 的预留量 = 基数 + 每个合约的增量 × 合约数**。由测量确定（§4），不靠猜。现有的 `config.memory` 字段已经记录了每个 run 的上限，直接沿用，不新增存储字段。run 一旦超过预留就被 Docker 杀掉，并封存为 Complete，原因 `OUT_OF_MEMORY`（2026-11-15 更正：原写 invalid（`oom_killed`），现行规则只有证据不可信才封 invalid，见 `ledger.paper.verdict` 与 `paper-trading-design.zh.md`“Invalid 只留给证据不可信”），页面把这个 run 的结束显示为 "Out of memory"（`ide/web/src/model/ending.ts`）。坏的只是这一个 run，主机不受影响。
2. **paper 总预算**：部署配置 `TRADE_PAPER_MEMORY`（例如 3 GiB），在 compose 环境里设，随主机大小调整。放行条件：已在运行的 run 的预留之和 + 新 run 的预留 ≤ 预算。这条保证的是最坏情况：所有 run 都涨满，总量也不超过预算。
3. **启动瞬间的主机余量**：再读一次主机的 MemAvailable，要求扣掉新 run 的预留后仍至少剩 1 GiB 余量（2026-11-16 起为 2 GiB，与发布启动候选前要求的可用内存是同一个常量，启动一个 run 不会把主机压到发布的要求以下；用户授权，doctor 20261116-05）。这条随主机当下的状况变化：发布交接时两个 web 并存、Live 在跑、研究回放在跑，都会在这里体现。它只决定新 run 能不能启动，不会停掉已经在跑的 run。
4. **CPU**：每个 runner 加 `--cpus` 上限，CPU 不纳入准入。CPU 争用只会让东西变慢，不会把主机搞崩。（2026-12-03 更正：上限由 0.5 改为 2。慢不是无害的：预热要在 T 之后 45 秒内完成，发布主机的单线程 Python 约比 Mac 慢 7 倍，0.5 CPU 下 209 个合约的池子没有一个按时完成，被拒 `WARMUP_TIMEOUT`（#4143）。上限只是封顶，不是预留，预热结束后 runner 的 CPU 用量很小。）
5. **拒绝和展示**：`PAPER_CONCURRENCY_LIMIT` 换成 `PAPER_MEMORY_FULL`，消息写明数字，例如"需要 1.2 GiB，预算 3 GiB 里已预留 2.4 GiB"或"主机只剩 0.8 GiB"。列表接口里的 `limit` 换成 `memory: {budget, reserved, host_available, free, smallest}`（2026-11-16 加 `headroom`，主机要留的可用内存）。连最小的 run 都放不下时，页面把启动按钮变灰，菜单写 `memory full`，点击后说明是预算满了还是主机余量不够；其余情况仍以服务器的判断为准。#2463 加的拒绝提示框保持不变。

按 §4 测出的公式，每个 run 的预留是单合约 320 + 64 = 384 MiB，21 个合约 640 + 64 = 704 MiB。3.5 GiB 预算可以同时跑 9 个单合约 run，或 5 个全币池 run，或 3 个全币池 run 加 3 个单合约 run。比起固定 4 个，单合约 run 能多跑一倍多；几个全币池 run 也不会再超出预算。

不做的：按实际用量动态放行（run 会随时间增长，按当下用量放行会超卖）；排队或调度（AGENTS.md 不建调度器）；运行中自动迁移或停掉 run。

## 3. 需要用户定的

| # | 决定 | 建议 |
|---|---|---|
| D1 | 用按内存准入替换个数上限。这是改拒绝检查，需要授权 | 替换 |
| D2 | 预算从哪来：部署配置的固定预算 + 启动瞬间的主机余量（§2.2–2.3）；或者只看主机余量 | 两条都要：只看余量会超卖 |
| D3 | 预算的初值：3 GiB 是按"主机 7.24 GiB − 常驻服务与系统实测约 2.1 GiB − 1 GiB 余量 − 发布交接时多一个 web"留出的 | 先 3 GiB，测量后再定 |

**用户决定（2026-11-08，「按建议来」）**：D1 替换个数上限（授权改这条拒绝检查）、D2 两条准入条件都要、D3 预算初值 3 GiB；先测量，后实现。

**用户决定（2026-11-08，「改到约 9 个」）**：测量后用户问 8 GB 主机为什么只能跑 5 个。按 §4 的 22–43 小时实测，预留从峰值的 2.5 倍收到约 1.6 倍，预算从 3 GiB 提到 3.5 GiB（主机此时可用 4.9 GiB，扣 1 GiB 余量和发布交接时多出的 web 仍够），单合约 run 约 9 个。

## 4. 先测量，后实现

2026-11-08 02:40–08:41 UTC 在本机做了一次隔离测量：`ledger init --kind isolated` 建了一个隔离 paper 库，加上 `paper start --duration-seconds 21600`，使用 Binance 公开数据和 Nautilus Sandbox，镜像 `trade-runtime@sha256:755701cb…`，市场提交 20261106。两个 run 同时跑：`dow-structure-fastpivot-freshlow-4h@1` 只跑 BTCUSDT；同一条线上的兄弟版本 `dow-structure-fastpivot-4h@1`（同为 `DowStructure` 类）跑 `--universe pool`，当月是 21 个合约。每分钟用 `docker stats` 采样一次，共 350 次，中间没有断档（主机没有休眠）。两个 run 都按时跑满 6 小时：BTCUSDT 收到 360 根 bar，全币池收到 7560 根（21 × 360）。

| run | 合约 | 起始 | 1 h | 3 h | 5 h | 峰值 | CPU 均值 / 最大 |
|---|---|---|---|---|---|---|---|
| 单合约 | 1 | 142 MiB | 173 | 186 | 194 | **199 MiB** | 1.6% / 3.4% |
| 全币池 | 21 | 147 MiB | 265 | 276 | 279 | **324 MiB** | 2.0% / 7.4% |

egress 无论单合约还是全币池都约 20 MiB。生产上 4 个单合约 run 在 11-08 09:00 UTC 停止前跑了 22–43 小时，runner 各 116–188 MiB，跑得最久的（43 小时）最低，看不出随时间增长；egress 各约 20 MiB。

由此定的公式（`paper/runs.py`）：runner 预留 = 256 MiB + 16 MiB × 合约数，向上取整到 64 MiB，即 1 个合约 320 MiB、21 个合约 640 MiB，约为测得峰值的 1.6 倍（单合约 199 MiB，全币池 324 MiB）；egress 从 256m 降到 64m。如果某个 run 超出预留，它会被 Docker 杀掉并封存为 Complete，原因 `OUT_OF_MEMORY`（2026-11-15 更正，原写 invalid（`oom_killed`）），这时再按实际情况调公式。

局限：测量在 macOS 的 Docker VM（arm64）上做，服务器是 amd64；只测了 6 小时；两个 run 的交易都很少，大量下单时 Nautilus 缓存的增长没有测到。

## 5. 改动范围

`paper/runs.py`：准入和预留公式；`paper/recovery.py`：恢复运行时同样检查内存；`paper/serve.py`：列表接口返回 `memory`，health 返回 `memory_budget`，子进程继承 `TRADE_PAPER_MEMORY`；`runtime/container.py`：runner 加 `--cpus 0.5`；`ledger/refusals.py`、`cli/main.py`：用 `PAPER_MEMORY_FULL` 替换旧的拒绝码；`ide/web`：按内存提前判断能否启动，About 页显示预算。部署不改：`TRADE_PAPER_MEMORY` 不设时默认 3584m（3.5 GiB）。不新增存储字段，预留量记在现有的 `config.memory` 里。macOS 上的 shell 没有 `/proc/meminfo`，这时只按预算判断。

## 6. 全币池重测（2026-12-03，#4143）

用户的全币池 Paper 被 `PAPER_MEMORY_FULL` 拒绝：旧公式（256 MiB + 每合约 16 MiB）来自 1 个和 21 个合约的测量，按合约数线性外推到几百个合约时偏大很多。

测量：隔离 Paper 库，`cs_funding_carry_pool@20`，Binance 公开数据，#4148 的分批预热，macOS Docker（arm64）；两个 run 同时跑，`docker stats` 每分钟采样一次。

| 合约 | 约 12 分钟 | 1 h | 2 h | 2.8 h 起（走平） |
|---|---|---|---|---|
| 209 | 431 MiB | 560 | 686 | **814 MiB** |
| 518 | 735 MiB | 1 014 | 1 300 | **1 645 MiB** |

- 前 2.8 小时两个 run 都按每合约每分钟约 11.5 KB 增长，之后走平。原因是 Nautilus 缓存为每个合约保存最近 10 000 条标记价格和资金费率更新（`tick_capacity` 默认 10 000，`@markPrice@1s` 每秒一条），存满约需 2.8 小时；每条约 96 B。
- 走平后：约 252 MiB + 每合约 2.7 MiB。
- 尚未存满的：分钟线缓存每个 bar 类型最多 10 000 根（`history.bar_capacity`），约 7 天存满，按同样的单条大小估计每合约再加约 1 MiB。预计峰值约 252 MiB + 每合约 3.6 MiB。

新公式：runner 预留 = 512 MiB + 每合约 8 MiB，向上取整到 64 MiB：

| 合约 | 旧预留 | 新预留 | 实测或预计峰值 |
|---|---|---|---|
| 1 | 320 | 576 | 199（§4） |
| 21 | 640 | 704 | 324（§4，macOS）；发布主机 2026-11-16 峰值 596（THP 开，含可回收页缓存） |
| 209 | 3 648 | 2 240 | 814 已测，约 1 010 预计 |
| 518 | 8 576 | 4 672 | 1 645 已测，约 2 140 预计 |

- 变更检查指出两点：发布主机上的用量高于 macOS；订阅多种周期、预热很长或下单频繁的策略，每合约的占用超过这里测的池子策略，这些都没测。因此没有用贴着预计峰值 1.55 倍的 384 + 6，而用了更宽的 512 + 8。
- 与旧公式比：28 个合约以下预留更多，29 到 36 个相同，37 个起更少。
- 518 个合约的全币池需 4 672 + 64 MiB，超过默认预算 3.5 GiB，要在部署上调大 `TRADE_PAPER_MEMORY`。

**用户决定（2026-12-03，「512 + 8 per contract」）**：在 384 + 6 与 512 + 8 之间选了后者。这是改 `PAPER_MEMORY_FULL` 的输入（大池子放宽、小 run 收紧），按 20261116-08 的先例需要用户授权，此即授权。

局限：仍是 macOS 上测的；分钟线缓存那部分是推算，没有跑满 7 天；交易很少，大量下单时缓存的增长没有测到。某个 run 超出预留时，Docker 会杀掉它并封存为 `OUT_OF_MEMORY`，届时再按实际调整。

