# Paper 与重放一致性的两道闸（2026-12-07）

状态：已实施（闸 B 在 `paper/parity.py`，闸 A 的 `LIVE_PAPER_UNRECONCILED` 在 `live/reconcile.py`；文末前向表现闸按所有者要求只出设计，未实现，2026-12-14 核对）。

所有者 2026-12-07 批准两项（「两项都做」）：A 在 Paper/Live 之前用实时路径预演候选；B 在 Paper 运行中按决策边界自动对账。
看了下文"事实约束"后，所有者为闸 A 选定方案 (1)（协调会话转达原话：「选 (1) Live 前把关」）：Paper 运行本身就是预演，
闸 B 在每个决策边界后对账；Live 已有的 `LIVE_PAPER_UNRECONCILED` 收紧为对上账的 Paper 运行必须跨过至少两个决策边界、
每个订单组都比过且没有无法解释的差异；闸 B 判为分歧的运行不能支撑 Live；Demo 的放宽保持原样。
所有者另要一份 Live 前前向表现闸的评估，只出设计（「交给他们评估，只出设计」），见文末"提案"一节。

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

## 闸 B：运行中的 Paper 在第 1、2、4、8、16……个运行日的日边界后自动对账

**触发**：`paper serve` 的封存循环（每 15 秒；只有被路由选中的控制器才跑）。对每个 `running` 的运行，取它输入开始之后、运行日是 2 的幂的最近 UTC 零点 D（运行日 1 是输入开始之后的第一个 UTC 零点）。
满足 `now ≥ D + 15 min`，且 D 还没有比过，就发起一次运行中对账，截止 `until = D + 10 min`。
截止留 10 分钟，是为了把 D 时刻的决策包含进来：日 bar 在 D+5 s 才交给源码，订单在那之后发出。
每个控制器同时只跑一个对账。控制器停机错过的边界不补跑，只比最新的比对边界，因为每次都从运行开始比到 `until`，已经覆盖之前的边界。
失败的对账每小时重试，直到下一个比对边界取代它。

还有三条规则：

- 一旦 `diverged`，这个运行不再对账。每次对账都从运行开始比起，结果只会一直是分歧；不再对账也省下成本。
- 一个边界还在 `waiting` 时，每过一个 UTC 日边界记一次失败（与逐日对账时一样，不等到下一个比对日）。
- 对账期间运行恢复过，结果照常采用。2026-12-23 前这样的结果作废、记为失败，理由是恢复会把日志截回 checkpoint，但实际不会：
  恢复只截断 `account.spool`（`engine/paper_redis.py`），对账不读它；`events.jsonl` 的大小与 checkpoint 不同就拒绝恢复
  （`engine/paper_checkpoint.py` 的 `read`），否则只往后追加。对账在 T 之后至少 5 分钟才开始，只读 T 之前写入的行，所以
  恢复追加的行读不到。对账期间运行被封存时，运行目录会删除，这次对账拒绝并记为失败（`paper.compare.Cut`）。用户 2026-12-23 批准删除这项检查：「按建议来」。

**命令**：`paper compare --paper-id N --preliminary --until T`，对未封存的运行生效。

- 日志从运行目录 `out/events.jsonl` 读，只保留 `wall_ns < T` 的行（每行都有写入者盖的 `wall_ns`）。
- 窗口是 `[输入开始, T − 1 min)`。在 T 收盘的那根 bar 要在 T 之后才到运行器；如果窗口截到 T，每次对账末尾都会多报一根缺失 bar。资金费结算按同一终点截止。
- 截断时仍在途的订单和成交没关系：对账不比较订单状态，只有一侧出现的末尾订单或成交归为 `window_end`（`attribute`）。
- 未封存的运行必须带 `--preliminary` 和 `--until`，否则拒绝 `PAPER_RUN_ACTIVE`（与今天相同）。`--until` 只能用于未封存的运行（`USAGE_ERROR`）。
- 已封存运行的行为不变。

**放在哪里**：结果是工作副本，放在控制器的临时对账目录 `trade-paper-compare-<key>/in-run/<id>-<D 的纳秒>/comparison.json`（`paper.parity.root`），与手动对账的输出分开，每个运行只留最新一个边界的结果。
一次对账成功写出结果后，才清掉这个运行更早的输出；命令失败的一次只清掉它自己写的，下一次总是写进新目录（`paper compare` 只接受不存在的输出路径）。
没有判定的边界（`failed`、`waiting`）另记在 `in-run/<id>-unjudged.json`，重启后先读它。手动对账和闸 B 的对账都由 `paper/comparisons.py` 的 `Keeper` 启动和清理。
控制器从这里派生 `paper list` 和 `/api/paper/runs` 里每个运行的 `parity`：`{state, boundary, until, reason, path, failures}`，
`state` 取 `none`、`agrees`、`diverged`、`failed`、`waiting`、`comparing` 之一。
不进 Paper 数据库，不进封存文件，所以不新增存储字段。控制器重启后从临时目录重新派生。

**预期差异与缺陷怎么区分**：沿用 `replay.comparison` 现有的归因，组的 `cause` 包括 `unbooked_funding`、成交、`consequence`、持有、中断、行情缺口等，
不另立规则。判定函数从 `live/reconcile.py` 的 `unreconciled` 提到 `replay.rerun.divergence(result)`，
Live 的对账和 Paper 的运行中对账共用这一个函数，这就是 Live 以后采用的共享机制。符合下列任一条件即为 `diverged`：

- 有 `cause == unexplained` 的订单组；
- 有前视嫌疑；
- 有无法解释的权益分钟。

`replay.status` 不是 `passed`，或比对异常退出，记为 `failed`，因为无法判断，不算分歧。

已知盲区：某个合约第一次出现差异之后，到下一个一致的组之前，后面的差异都记为 `consequence`。资金费套利的池子很少有一致的组，因为每次结算后的再平衡都会因 `unbooked_funding` 而不同。这样的运行第二天之后即使真有缺陷，也可能被判为 `agrees`。Gate B 能抓住的是第一个无法解释的差异；这个盲区作为后续 issue 记录。
"至少一组一致"和"必须读归档"仍只是 Live 准入的要求：运行中对账读的是 REST，一笔交易都还没有的运行也不算分歧。

**第一天就分歧时**：第一个边界后的对账判为 `diverged`，运行行和 `paper list` 当即标出，发布主机的下一轮发出 Telegram 通知；
运行不停（Paper 不冒风险，它的日志正是排查分歧的证据），之后不再对账。是否停止、修源码后另起运行，由人决定。
这个运行不能支撑 Live：Live 的对账在归档上重跑同一比较，用同一个 `divergence` 判定（见闸 A）。

**标记与通知**：

- `paper list` 和 IDE 的 Paper 运行行显示 `parity`，`diverged` 用警示色。
- `deploy/notices.py` 读 `/api/paper/runs`：
  - `diverged` 产生事实 `paper:<id>:diverged`，正文是"Paper run N decides unlike its replay up to D: <reason>"。分歧的运行不再对账，所以只发一次。
  - 连续两次尝试 `failed`（含每小时一次的重试），或一个边界过去时仍在 `waiting`（内存不够），产生 `paper:<id>:parity-failed`，因为闸已经瞎了，必须让人知道。

**成本**：发布主机 7.2 GiB，Paper 要保留 2 GiB（`RELEASE_MEMORY_MIB`）。

- 对账从运行开始重放到 `until`，用运行自己的镜像。重放阶段容器限 1 个 CPU，内存上限按运行的规模算：合约数、源码声明的 K 线周期数和到目前的成交数，和同样规模的研究回放一样（`crosscheck.rerun.stage_memory`，不再用默认的 `STAGE_MEMORY` 16g）。这是对账进程唯一的阶段上限，首次尝试和重试都不会超过它，重试也不会比首次更小；在这个上限被杀就记为 `STAGE_MEMORY_LIMIT`（#5236 实测：原来首次用研究预留、重试降到 1536 MiB，重试必然失败）。对账导出目录只用 1 个工作进程（`IN_RUN_WORKERS`；工作站实测 4 个时进程树峰值 4.7–5.3 GiB，1 个时 1.4–1.6 GiB）。
- 对账进程本身把自己的 CPU 优先级降 10（`os.nice`），排在运行器后面；Paper 运行器需要 2 个 CPU（#4143），被挤占会让别的运行出现 `late_aggregate`。
- 对账进程是 `paper serve` 的子进程，在控制器容器里跑。Linux 上按控制器的 0.75 CPU、1 个导出工作进程实测，它的进程树（含导出工作进程）匿名内存峰值：21 个合约 1 天 921 MiB、30 天 1234 MiB，209 个合约 1 天 1078 MiB、30 天 1372 MiB（#5241）。原来 1024 MiB 的控制器装不下。对账进程的内存沿用 Live 每日对账的模型 `runtime.container.compare_child_mib`（按重放天数增长，已含 1.5 倍富余；30 天时 1728 MiB，高于 Paper 实测的 1372）。控制器上限改为 3136 MiB：`paper serve` 交接实测峰值 354 × 1.5 取整到 576，加上该模型在预热后 90 天时的 2560。对账进程把 `oom_score_adj` 设为 1000，控制器内存不够时内核先杀对账，不杀 `paper serve`。
- 只有当 Paper 可用内存（`paper.runs.memory_state` 的 `free`，它同时受预算和主机余量约束）≥ 阶段上限加对账进程按运行时长算的内存（`compare_child_mib`）时才启动（对账进程受控制器上限约束，但跑的时候占用主机内存，Paper 的记账看不到这部分）；否则记为 `waiting`，下一轮再看。Gate B 用运行当前的成交数算阶段上限，不少于对账在切点前数到的，所以等的不会比用的少。即使停掉所有运行 Paper 也给不了这么多（`room`）时，不再等待，当即记为 `failed` 并写明需要多少，一小时后再试。
- 剩余风险：控制器上限在创建时定下，运行超过预热后约 90 天，209 个合约规模的对账可能在控制器里被杀，记为 `failed`，一小时后重试。发布主机上，账本 2 GiB、Paper 预算 3.5 GiB、余量 2 GiB 加起来已经超过 7.2 GiB；Paper 接近预算时对账会一直 `waiting`；过一个边界仍在等待，就按上面的规则发通知。
  对账进入运行之后，`paper start` 的准入不知道它占用的内存：阶段容器没有 Paper 标签，对账进程在控制器里。
  Live 每日对账用子容器（`live/daily.py` `launch_argv`，`--volumes-from`）。Paper 控制器的 Docker 代理拒绝 `VolumesFrom` 和 `Binds`（`deploy/docker-api/check.go`）；放开它是放宽安全检查，需要所有者授权，所以这次不做。
- 每个运行在第 1、2、4、8、16……个运行日各比一次（运行日 1 是输入开始之后的第一个 UTC 零点；`paper.parity.due`）。每次都从运行开始重放，逐日对账的累计重放天数随运行时长平方增长，按指数间隔只随时长线性增长。所有者 2026-12-13 选定「按天数指数间隔比对」（#5367），接受分歧最晚要到下一个比对日才发现。池规模的运行随窗口线性增长，不限总时长：对账连续一小时在 stderr 上没有新进展才停掉它（`paper.comparisons.SILENT_SECONDS`，#6416）。
  实测数据写在 PR 里：沙箱反例运行的 `docker stats` 峰值。
- REST：对账、导入和封存（`published_settlements`）共用 `market.sources` 的配速，每项限额按 IP 合计，不分路径，K 线最多用权重限额的四分之一，同一 IP 上留出余量给运行器（#6408）。遇到第一次限流就停，记为 `failed`。

## 闸 A：实时路径预演

按上面的事实约束，"在 Paper 之前跑两个日边界的实时预演"等于先跑一个至少 24 小时的影子 Paper。Paper 本身不用凭证、不冒风险，
所以预演就是 Paper 运行本身：闸 B 让它在每个边界后都和重放对账。闸 A 放在真正花钱的地方，也就是 Live 首次启动的 Paper 对账（`LIVE_PAPER_UNRECONCILED`，只加严，不放宽）：

- 对上账的 Paper 运行，比对窗口必须跨过至少两次 UTC 日边界，每次边界之后还要留 10 分钟（`live.reconcile.boundaries`），新增原因"crosses N UTC day boundaries; Live needs a Paper run over 2"。这条放在原有各条之后检查，原有原因的顺序不变。
- 其余条件（归档数据、至少一组一致、无未解释组、无前视嫌疑、无未解释权益分钟）不变。闸 B 的 PR 把其中三条移入共享的 `replay.rerun.divergence`，结果不变。

"每个订单组都比过"：重放未通过、或没写出订单事件（`groups` 为空值），已经拒绝（"the replay did not pass or wrote no order events"）。
"闸 B 判为分歧的不能支撑 Live"：闸 B 的判定是 Paper 控制器临时目录里的工作副本，Live 控制读不到，也不该依赖它。
Live 在归档上重跑同一个封存运行的比较，用同一个判定函数；闸 B 在 REST 数据上看到的无法解释的差异，在归档上同样是无法解释的差异，于是拒绝。
两者只有一种情况会不一致：REST 分钟和归档分钟本身不同。那时归档上的比较才是算数的那一个（`paper compare` 一直如此）。

Demo：所有者已决定 Demo 准入跳过 Paper 对账类拒绝（2026-11-30，「只对 demo 放宽」）。这条不扩展也不移除；新的"两个边界"原因属于同一个对账检查，Demo 同样跳过。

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

## 提案（只出设计，未实现）：Live 前的前向表现闸

所有者 2026-12-07：「交给他们评估，只出设计」。本节是提案，所有者决定之后才会动手。product-doctor 已审过一轮（2026-12-07），下面已按它的意见改写。

**缺口**：前向测试检查两件事。一是实现一致，闸 A/B 已经覆盖；二是选中之后、在新数据上的表现，今天 Live 之前只由研究线的收尾历史检验（`live/admission.py` `unfalsified`）对目标把关，Paper 运行本身没有表现条件。

**事实更正**：

- #4287（Sandbox 乐观成交）不是"推迟"，是在所有者委托决定后以 `NOT_PLANNED` 关闭；关闭说明写明了它自己的补救：候选通过 holdout 时，用压力重放做验证步骤再重开。
- #4857 同样以 `NOT_PLANNED` 关闭。它的 97 个"胜者"是 2026-12-01 方法改变之前的单点 dev 胜者，现行方法本来就不认它们达标；0/97 说明 holdout 在起拒绝作用，不是前向闸要补的缺口。

**对所有者五个问题的回答**：

1. **"显著更差"怎么定义而不降低两个目标**：不定义统计意义上的"显著"。只把所有者的最大回撤目标原样用在选中之后的数据上：那段数据上回撤已经超过目标，就是候选不满足目标的直接证据。不新增阈值，也不放松目标。
   - 度量必须和目标是同一个：线目标 `line_targets.max_drawdown` 比的是 `mark_max_drawdown`（bar 收盘标记价，`ledger.metrics`），不是比对结果里按 Paper 分钟采样的权益路径。
   - 杠杆必须是 Live 的杠杆：Live 不要求 Paper 运行的杠杆一致，回撤随杠杆放大，所以按 Live 将用的杠杆重放。
   - 收益不设硬线：短窗口的年化收益没有意义。
2. **Sandbox 乐观成交的偏差**：Paper 和它的重放用同一个成交模型，偏差只朝一个方向（低估回撤）。所以回撤拒绝在一个方向上可靠：乐观成交下都超过目标，真实只会更差；通过则什么也不证明。对通过一侧的偏差，用 #4287 已约定的补救：候选通过 holdout 时做压力重放。
3. **对上 Live 时间的代价**：统计检验不现实。年化 Sharpe 1 的策略要以 95% 单侧水平区分于 0，期望 t 值刚到临界值（50% 功效）需要 (1.645/1)² ≈ 2.7 年，80% 功效需要 (1.645+0.84)² ≈ 6.2 年（假设日收益独立）；检验"比 dev 差"而不是"比 0 差"需要更久。所以不设最短时长或成交数，前向闸不推迟 Live。
4. **和 holdout 的重叠**：选中之后的历史数据（holdout 结束到市场数据头）也是选中之后的证据，而且有几个月、无需等待；Paper 窗口只多出最近几天。前向闸不替代 holdout，只把同一条目标检查延伸到更新的数据上。前提要核实：研究过程中这段数据没有被读过。
5. **太短的运行说明什么**：两个边界的运行只说明实现一致（闸 A/B），对表现几乎什么都说明不了；零成交连实现一致也没检验（Live 已要求至少一个一致的订单组）。

**建议：做一个变体。**

- **硬拒绝**（Live 首次启动时，新增拒绝原因，只收紧）：按 Live 的杠杆，在两类窗口上计算 `mark_max_drawdown`，任何一个超过该线在研究时点生效的最大回撤目标就拒绝。
  - 窗口一：从 holdout 结束到市场数据头的归档重放。
  - 窗口二：同源码、同合约的每一个已封存 Paper 窗口，取最差的一个，而不是"支撑它的那个"；否则开一个更短的新运行就能绕开一个超标的长运行（`Reconciliation.answer` 按最新优先取第一个对上账的）。
  - 回撤在子容器里用 `ledger.metrics` 对重放报表计算，通过子容器 stdout 返回（今天 `compare_one` 只回传 `{paper_id, market_day, retry, reason}`，比对目录由 `daily.working` 删掉），不新增存储字段。
- **只展示，不拒绝**：选中之后窗口的收益，显示在 Live 启动页上，由所有者判断。不显示百分位，也不给通过/不通过的含义：dev 分布来自被选中的赢家（赢家诅咒），逐日滚动窗口高度重叠，每个边界都再看一次会抬高误报率，资金费类策略的短窗口收益又依赖当时的市况。
- **不做**：统计显著性闸、最短时长或成交数。
- **成本**：不推迟 Live，不新增存储字段；Live 首次启动多一次归档重放。实现前需要 product-doctor 再审，并核实 holdout 结束之后的数据在研究中未被读过。
