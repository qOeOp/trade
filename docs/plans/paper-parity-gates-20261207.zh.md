# Paper 与重放一致性的两道闸（2026-12-07）

所有者 2026-12-07 批准两项（「两项都做」）：A 在 Paper/Live 之前用实时路径预演候选；B 在 Paper 运行中按决策边界自动对账。

## 起因

生产 Paper 第 3 号运行（`cs_funding_carry_pool@39`）12-06 16:24 UTC 开仓，12-07 00:01 UTC 第一次日度再平衡时全部平仓，
之后再没开过。原因（#4825）：重放把内部聚合的 bar 盖在桶末，Paper/Live 晚 5 秒（Nautilus `time_bars_build_delay`），
源码用 `(ts_event - 1) // DAY_NS` 分日，于是同一根日 bar 在两边落在不同的日子上。#4836 让重放用同样的延迟，只消除了这一处差异。

缺口有两个：

1. Paper 之前的每一道检查（`replay precheck`、源码审查、dev、holdout、历史检验）都走重放路径，没有任何一步把候选放进实时路径。
2. 正在运行的 Paper 没有和重放比过。`paper compare --preliminary` 已经存在，但没有任何地方自动调用它；只有 Live 有每日对账（`live/daily.py`）。

## 事实约束（已探测）

- 锁定的 Nautilus 2.0.0rc7 中，`LiveNode` 的 Python API 不能注入时钟。`LiveNodeBuilder` 没有时钟参数，`Clock` 只能用 `new_test()` 构造，而且无法交给 `LiveNode`。
  内部聚合的计时器跑在墙钟上。所以真实 Paper 路径上的任何一次运行，只要跨过两次 UTC 日边界，就至少要 24 小时墙钟。
- 加速的办法只有一个：在运行时镜像里装 libfaketime，再在产品代码里放一个假的 Binance 场所（今天只在 `tests/live_loopback/` 里有）。
  这相当于再造一个数据引擎，而且 tokio/asyncio 的定时器在加速时钟下是否可靠没有探测过。不采用。
- Live 首次启动已经要求一个对上账的 Paper 运行（`LIVE_PAPER_UNRECONCILED`，`live/reconcile.py`），但不要求时长。

## 闸 B：运行中的 Paper 在每个日边界后自动对账

**触发**：`paper serve` 的封存循环（每 15 秒；只有被路由选中的控制器才跑）。对每个 `running` 的运行，取它输入开始之后最近的 UTC 零点 D。
满足 `now ≥ D + 15 min`，且 D 还没有比过，就发起一次运行中对账，截止 `until = D + 10 min`。
截止留 10 分钟，是为了把 D 时刻的决策包含进来：日 bar 在 D+5 s 才交给源码，订单在那之后发出。
每个控制器同时只跑一个对账。控制器停机错过的边界不补跑，只比最新的边界，因为每次都从运行开始比到 `until`，已经覆盖之前的边界。
失败的对账每小时重试，直到下一个边界取代它。

还有三条规则：

- 一旦 `diverged`，这个运行不再对账。每次对账都从运行开始比起，结果只会一直是分歧；不再对账也省下成本。
- 下一个边界到来时上一个边界还在 `waiting`，记一次失败。
- 对账期间运行恢复过（`launches.jsonl` 多了一行），这次结果作废、记为失败，因为恢复会把日志截回 checkpoint（`engine/paper_checkpoint.py`）。

**命令**：`paper compare --paper-id N --preliminary --until T`，对未封存的运行生效。

- 日志从运行目录 `out/events.jsonl` 读，只保留 `wall_ns < T` 的行（每行都有写入者盖的 `wall_ns`）。
- 窗口是 `[输入开始, T − 1 min)`。在 T 收盘的那根 bar 要在 T 之后才到运行器；如果窗口截到 T，每次对账末尾都会多报一根缺失 bar。资金费结算按同一终点截止。
- 截断时仍在途的订单和成交没关系：对账不比较订单状态，只有一侧出现的末尾订单或成交归为 `window_end`（`attribute`）。
- 未封存的运行必须带 `--preliminary` 和 `--until`，否则拒绝 `PAPER_RUN_ACTIVE`（与今天相同）。`--until` 只能用于未封存的运行（`USAGE_ERROR`）。
- 已封存运行的行为不变。

**放在哪里**：结果是工作副本，放在控制器的临时对账目录 `trade-paper-compare-<key>/in-run/<id>-<D 的纳秒>/comparison.json`（`paper.compare.parity_root`），与手动对账的输出分开，每个运行只留最新一个边界的结果。
控制器从这里派生 `paper list` 和 `/api/paper/runs` 里每个运行的 `parity`：`{state, boundary, until, reason, path, failures}`，
`state` 取 `none`、`agrees`、`diverged`、`failed`、`waiting`、`comparing` 之一。
不进 Paper 数据库，不进封存文件，所以不新增存储字段。控制器重启后从临时目录重新派生。

**预期差异与缺陷怎么区分**：沿用 `replay.comparison` 现有的归因，组的 `cause` 包括 `unbooked_funding`、成交、`consequence`、持有、中断、行情缺口等，
不另立规则。判定函数从 `live/reconcile.py` 的 `unreconciled` 提到 `replay.comparison.divergence(result)`，
Live 的对账和 Paper 的运行中对账共用这一个函数，这就是 Live 以后采用的共享机制。符合下列任一条件即为 `diverged`：

- 有 `cause == unexplained` 的订单组；
- 有前视嫌疑；
- 有无法解释的权益分钟。

`replay.status` 不是 `passed`，或比对异常退出，记为 `failed`，因为无法判断，不算分歧。

已知盲区：某个合约第一次出现差异之后，到下一个一致的组之前，后面的差异都记为 `consequence`。资金费套利的池子很少有一致的组，因为每次结算后的再平衡都会因 `unbooked_funding` 而不同。这样的运行第二天之后即使真有缺陷，也可能被判为 `agrees`。Gate B 能抓住的是第一个无法解释的差异；这个盲区作为后续 issue 记录。
"至少一组一致"和"必须读归档"仍只是 Live 准入的要求：运行中对账读的是 REST，一笔交易都还没有的运行也不算分歧。

**标记与通知**：

- `paper list` 和 IDE 的 Paper 运行行显示 `parity`，`diverged` 用警示色。
- `deploy/notices.py` 读 `/api/paper/runs`：
  - `diverged` 产生事实 `paper:<id>:diverged`，正文是"Paper run N decides unlike its replay up to D: <reason>"。分歧的运行不再对账，所以只发一次。
  - 连续两个边界 `failed` 产生 `paper:<id>:parity-failed`，因为闸已经瞎了，必须让人知道。

**成本**：发布主机 7.2 GiB，Paper 要保留 2 GiB（`RELEASE_MEMORY_MIB`）。

- 对账从运行开始重放到 `until`，用运行自己的镜像。重放阶段容器限 `IN_RUN_STAGE_MIB`（1536 MiB）、1 个 CPU，不再用默认的 `STAGE_MEMORY` 16g。
- 对账进程本身用 `nice -n 10` 跑，排在运行器后面；Paper 运行器需要 2 个 CPU（#4143），被挤占会让别的运行出现 `late_aggregate`。
- 只有当 Paper 可用内存（`paper.runs.memory_state` 的 `free`，它同时受预算和主机余量约束）≥ `PARITY_MIB`（阶段上限 + 512 MiB 进程）时才启动；否则记为 `waiting`，下一轮再看。
- 剩余风险：发布主机上，账本 2 GiB、Paper 预算 3.5 GiB、余量 2 GiB 加起来已经超过 7.2 GiB；Paper 接近预算时对账会一直 `waiting`，按上面的规则过一个边界后发通知。
  对账进入运行之后，`paper start` 的准入不知道它占用的内存：阶段容器没有 Paper 标签，对账进程在控制器里。
  Live 每日对账用子容器（`live/daily.py` `launch_argv`，`--volumes-from`）。Paper 控制器的 Docker 代理拒绝 `VolumesFrom` 和 `Binds`（`deploy/docker-api/check.go`）；放开它是放宽安全检查，需要所有者授权，所以这次不做。
- 每个运行每天一次。日度源一个月的窗口重放只需几分钟；池规模的运行随窗口线性增长，`COMPARE_SECONDS` 照旧限时。
  实测数据写在 PR 里：沙箱反例运行的 `docker stats` 峰值。
- REST：对账进程里 `market.sources.REST_INTERVAL` 翻倍，只用导入一半的 klines 配额，同一 IP 上留出余量给运行器和封存（`published_settlements`）。遇到第一次限流就停，记为 `failed`。

## 闸 A：实时路径预演

按上面的事实约束，"在 Paper 之前跑两个日边界的实时预演"等于先跑一个至少 24 小时的影子 Paper。Paper 本身不用凭证、不冒风险，
所以预演就是 Paper 运行本身：闸 B 让它在每个边界后都和重放对账。闸 A 放在真正花钱的地方，也就是 Live 首次启动的 Paper 对账（`LIVE_PAPER_UNRECONCILED`，只加严，不放宽）：

- 对上账的 Paper 运行，比对窗口必须跨过至少两次 UTC 日边界，每次边界之后还要留 10 分钟（`live.reconcile.boundaries`），新增原因"crosses N UTC day boundaries; Live needs a Paper run over 2"。这条放在原有各条之后检查，原有原因的顺序不变。
- 其余条件（归档数据、至少一组一致、无未解释组、无前视嫌疑、无未解释权益分钟）不变。闸 B 的 PR 把其中三条移入共享的 `replay.comparison.divergence`，结果不变。

决策周期长于一天的源（例如周度再平衡），两个日边界不等于两个决策边界。这个限制写进拒绝信息和本说明；产品目前没有办法读出源码的决策周期。

为什么要两次：第一个边界之后，源的状态还部分来自预热时用请求路径构建的历史；第二个边界时，状态完全来自实时聚合。

product-doctor 的评审提出了一个更便宜的 Paper 前检查：让 T 落在 23:40 UTC 前后，跑一个只跨一个边界的短运行，00:15 停止、封存，再做 `paper compare`，大约 35 分钟。
它和闸 B 在任何 Paper 运行第一个边界后 15 分钟给出的信息相同，区别只在于会挡住尚未预演的长运行。Paper 不冒风险，所以没有做成准入。
这个范围已经报给协调会话；如果所有者要求在 `paper start` 之前强制预演，作为单独的后续工作。

## 拒绝码

| 码 | 在哪里 | 何时 | next_actions |
|---|---|---|---|
| `PAPER_RUN_ACTIVE` | `paper compare` | 未封存的运行没带 `--preliminary --until` | 加上这两个参数，或先封存 |
| `USAGE_ERROR` | `paper compare` | `--until` 用在已封存运行上，或晚于现在 | 去掉 `--until`，或换时刻 |
| `WINDOW_INVALID` | `paper compare` | `--until` 不是 UTC 时刻 | 写成 `YYYY-MM-DDTHH:MM:SSZ` |
| `PAPER_COMPARE_EMPTY` | `paper compare` | `until` 之前一分钟还没有完整的 bar | 等下一个边界 |
| `LIVE_PAPER_UNRECONCILED` | Live 首次启动 | 新原因：Paper 窗口跨过的 UTC 日边界不足两次；以及共享 `divergence` 的各条原因 | 让 Paper 跑过两个日边界并对上账 |

## 交付

两个 PR，都基于 `main`，互不叠加：闸 A 只改 `live/reconcile.py`；闸 B 包含其余所有改动。本说明两边都带。

## 反例验证

- 闸 B：在审计沙箱（`doctor.py sandbox-up`）里跑同一个测试源，它用 `(ts_event - 1) // DAY_NS` 给日 bar 分日，跨日即平仓。
  - 一个运行用 #4836 之前的执行镜像，跨过 UTC 零点后，运行中对账必须是 `diverged`，并产生 `paper:<id>:diverged` 通知（Telegram 打桩）；
  - 另一个运行用 #4836 之后的镜像，必须是 `agrees`。
- 闸 A：用上面两次对账的结果。分歧的结果被 `divergence` 拒绝；一致但只跨一个边界的结果被"不足两次"拒绝。
  跨两个边界的正例用单元测试的结果夹具覆盖，因为真跑需要超过 24 小时。
