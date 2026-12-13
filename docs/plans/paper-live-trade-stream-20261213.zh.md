# Paper 与 Live 的成交流：与回放同源的推断报价和逐笔成交

2026-12-13。设计评审，未实现。本文不改产品代码；代码等所有者读完本文再做。

## 0. 起因与所有者的话

回放今天以 `--execution quotes --trade-ticks` 运行：报价由 `market.quotes.states`（规则
`binance-aggtrades-bbo-v2`）从市场目录里存的 aggTrades 推断，成交以
`CustomData(DataType("TradeTick", metadata={"instrument_id": …}), tick)` 交给源码，场所看不到它们
（`engine/README.md` “Trade ticks are signal input”）。Paper 和 Live 不送成交（订阅即 `TRADES_NOT_SERVED`，
`engine/strategy.py`、`engine/paper_source.py`），Paper 按 K 线撮合。所有者的规则：Live 跟随回放与 Paper，
差异就是缺陷（「Live follows replay/Paper」）。

所有者 2026-12-13：「分步计划也开子会话做吧」——本文是第 0 步（只读测量）和第 1 步（设计）。

协调会话给的核心提议：Paper 与 Live 按合约订阅 Binance USD-M `@aggTrade`，用与回放**同一份代码、同一规则**推断
报价（这样 Paper 与回放的对账 Gate B 能完全一致；改用真实 `bookTicker` 会让两边报价不同），推断报价送进 Paper 的
Sandbox 做报价撮合，成交以同一个 CustomData 包装交给源码，aggTrades 作为原始来源数据记进日志（像
`kline_events`），供 Gate B、恢复和 Live 每日对照从日志重放，缺口按 aggTrade id（连续）经 REST
`/fapi/v1/aggTrades` 补。

本文接受前四条，**对第五条（把 aggTrades 正文记进日志）提出异议**（第 3 节）：测量表明 WebSocket、REST 和
Binance 日归档逐 id 完全相同，正文记进每个运行的日志是同一事实的第二份，体量是今天日志的 4～170 倍；改为市场目录
导入归档（今天 `market import-trades` 已经这样存），日志只记“源在何时收到了哪些 id”。

## 1. 第 0 步：测量（2026-12-13，只读）

### 1.1 Nautilus 2.0.0rc7 能给什么

在 rc7 的 Rust 源码上核对（PyPI sdist，sha256 与 `uv.lock` 一致；安装的 wheel 只有编译后的 `.so`）。路径相对
`crates/adapters/binance/src/`。

| 问题 | 事实 | 出处 |
|---|---|---|
| 成交订阅用哪条流 | `subscribe_trades` 一律订阅 `<sym>@aggTrade`；没有选项，`BinanceDataClientConfig` 无成交相关配置；`@trade` 有解析器但没人订阅 | `futures/data.rs:1708-1724`、`binance/__init__.pyi:114-135` |
| TradeTick 填了哪些 | `trade_id` = 聚合 id `a`，`ts_event` = `T`，`ts_init` = 本地收到时刻，`m` 为真时主动方 SELL；`f`、`l`、`E` 解析后丢掉 | `futures/websocket/streams/parse_data.rs:62-94` |
| 与回放导出的 TradeTick 差别 | 只差 `ts_init`（回放里等于 `ts_event`，`market/export.py` `write_trades`） | |
| 连接 | 成交走 `/market` 连接，bookTicker 走 `/public`；连接池每连接 200 个流、最多 20 个连接 | `futures/data.rs:119-134`、`streams/client.rs:20-23,74-77` |
| 断线与缺口 | 退避 0.5～5 s 无限重连，重订全部主题；重连后只重建订单簿，**不补成交** | `client.rs:629-633,739-750`、`data.rs:928-938` |
| REST 成交 | `request_trades` 读 `/fapi/v1/aggTrades`，按时间窗（每次不足一小时），不按 id | `http/client.rs:3294` |
| 让成交不进 Sandbox 的簿 | 能，原生：`SandboxExecutionClientConfig.trade_execution=False` 时 `process_trade_tick` 直接返回，启动时回灌缓存成交同样受此控制 | `sandbox/__init__.pyi:15-28`、`sandbox/src/execution.rs:1039-1042,1540` |
| Sandbox 听哪些主题 | `data.quotes.BINANCE.*`、`data.trades.BINANCE.*`、`data.bars.*` | `sandbox/src/execution.rs:307-317` |

注意：`engine/README.md` 说原生 TradeTick “不管 `trade_execution` 怎样都会覆盖场所 L1”，那是在回测场所上探的；
Sandbox 是另一份 Rust 实现，上表的读码结论要在第 7 节 P0 原生探测后才能依赖。

今天 Paper 的 Sandbox（`engine/paper.py` `build_node`）用 `ACCOUNT_CONTRACT`：L1_MBP、`bar_execution=True`、
默认成交模型、开流动性消耗；报价撮合那套（`bar_execution=False`、开强平、`StandardMarginModel`、关消耗，
`engine/config.py` `execution_account`）只给回放用。`trade_execution` 没传，默认 True。

仓库自己的实时数据：行情都来自 Nautilus 的 `BinanceDataClientFactory`（`engine/realtime.py`）；`kline_events`
是仓库自己的 WebSocket 线程（`engine/kline_events.py`，因为 rc7 丢 `E`）；metrics 是 1 秒定时器上的 REST
（`engine/metrics.py`）。没有任何东西补逐笔数据。

### 1.2 推断代码能否实时跑

`market/quotes.py`：

- `derive` 是逐笔确定性的状态机：状态是 `(bid, ask)` 加 `aggtrades.State`（上一个 id、时间、成交）。买方挂单
  （`m` 真）的成交设 bid，否则设 ask；出现 `bid >= ask` 时把过时的一侧推开一个价位 `step`。只用 `m` 和价格。
- 批处理形状：`states()` 整天读文件，从当月第一天推起；拒绝（序列缺口、时间倒退、价格、精度）锁存到日末才抛。
  要实时跑，必须把内层逐笔循环（`quotes.py` 约 126-155 行）抽成一个函数，批处理和实时共用。
- **前视**：每天的价位 `increment(day, newest)` 先扫一遍全天价格。读码：网格从合约条款的 `tick` 开始，只有当天超过
  10%（`STRAY`）的成交不在 `tick` 网格上时才变细，所以一般等于 `tick`，只在改过最小价位的日子不同。它只在推开过时
  一侧时用到。实时进程不知道全天价格，只能用运行条款的 `tick`；这一点在第 4.2 节处理。
- 导出的报价 `ts_event = ts_init = T`，两侧数量都等于 `max_quantity`（`export.py` 约 323-340 行）。

### 1.3 体量

市场目录今天只存 BTCUSDT、ETHUSDT、SOLUSDT（2026-02..11，57 GB；Parquet ZSTD，8 列，价量 ×1e8）。
代码里没有“209 合约池”的定义；209 是一次 Paper 运行的池大小。2026-12 名单 518 个成员，Binance 有 522 个在交易的
USDT 永续。

| 量 | 值 | 来源 |
|---|---|---|
| 每日 aggTrades：BTC / ETH / SOL | 1.05～1.87M / 1.00～1.52M / 0.25～0.30M（9-11 月月均）；BTC 最高一天 2.79M | 已存文件行数 / 天 |
| 已存字节/天（11 月）：BTC / ETH / SOL | 14.3 / 12.3 / 2.4 MB（每行 7.6～8.9 B） | 文件大小 / 天 |
| aggTrade 与逐笔成交之比 | 0.21～0.68，合计 0.33 | REST：16 个合约 24 小时内 `a` 与 `f` 的差 |
| 成交额前 209 个合约，aggTrades/天 | 约 38M（平均约 440 条/秒）；按 11 月的活跃度约 70M | 24hr ticker `count` × 按名次插值的比例；BTC/ETH/SOL 测量日只有 11 月均值的 0.55 |
| 全部 522 个合约 | 约 43M/天 | 同上 |
| 一条 WS 消息 | 204 B（组合流包装内），167 B（不含包装）；比文档多 `nq`、`st` 两个键 | 抓取 287 条 |
| 一天 BTC（2.2M 条）若记成 JSONL | 454 MB；gzip 41 MB；Parquet ZSTD 21 MB | 把已存的一天按 WS 形状重写 |
| 209 个合约一天若记正文 | JSONL 约 7.8～14 GB；gzip 0.75～1.4 GB；列式 0.3～0.6 GB | 由上两行推 |
| 对照：209 合约 Paper 日志今天 | 约 83 MB/天（#5172 测 97，#5332 降到 83） | #5172 |
| 入站带宽增量 | 209 合约约 +7.8 GB/天（今天每运行约 8.7 GB/天，其中 `markPrice@1s` 约 3.8）；3 个合约约 +0.75 GB/天 | 消息数 × 204 B |

内存（macOS `/usr/bin/time -l` 峰值 RSS）：

| 情形 | 峰值 |
|---|---|
| 解释器加导入 | 105～110 MiB |
| `derive` 一天：BTC 11-30（2.2M）/ BTC 11-15（2.8M）/ ETH / SOL | 410 / 458 / 323 / 189 MiB，0.4～0.5 s |
| `states()` BTC 到 11-01 / 11-15 / 11-30 | 320 / 621 / 740 MiB（从月初推起） |
| Paper 运行器上限 `paper/memory.py` `runner_memory` | 512 + 8 MiB × 合约数，按 64 取整：3 个合约 576，209 个 2240 MiB |

批处理的每天约 300 MiB 来自 100 万行的行组，不来自规则本身。实时逐笔推断每个合约只要四个整数（bid、ask、上一个 id、
时间），可以忽略。结论：**实时进程里不能调用批处理 `states()`**（209 个合约并发估计 10～15 GiB），只能用抽出来的
逐笔函数。

### 1.4 来源是否一致、归档何时到

| 探测 | 结果 |
|---|---|
| WS `@aggTrade` 287 条 vs REST `fromId` 同 id | `p q f l T m` 0 处不同；WS 内 0 个 id 缺口 |
| REST vs Binance 日归档（data.binance.vision，SOLUSDT 2026-12-12，247 680 行）随机 5 段共 5 000 行 | 0 处不同；归档 id 全天连续 |
| 日归档发布时刻 | 2026-12-11 的文件 12-12 08:52 UTC，12-12 的文件 12-13 06:58 UTC：日末之后 7～9 小时 |
| REST `fromId` 能回溯多远 | 约 1.5 天前的 id 能取；更早拒绝 `-4166 "Search window is restricted to recent 2 days only."` |
| REST `aggTrades` 权重 | Binance 公布 20；`engine/rest_pace.py` 的 `WEIGHTS` 还没有它（按 1 计），实现时要加 |

样本小（3 个合约 20 秒的 WS、一个合约一天的归档），第 7 节 P0 在 Demo 上做一天全量的对照。

### 1.5 WebSocket 上限

#4922（已关）：Binance 文档写每连接 1024 个流；“每连接 200 个”是 Nautilus 客户端的分批。2026-12-08 的探测发现
真正的上限是约 16 KiB 的请求行（567 个 `@kline_1m` 加 321 个 `@markPrice` 共 888 个流能升级，再多一个得
`414 Request-URI Too Large`）。Nautilus 用 SUBSCRIBE 消息订阅、每连接 200 个，不受请求行限制；仓库自己的
`kline_events` 把流写在 URL 里，`@aggTrade` 名字多一个字节，推断一条连接约能放 840 个，覆盖 522 个合约（推断，
未探测）。本设计用 Nautilus 的订阅，不另开 URL 连接（第 3 节）。

## 2. 范围

1. **执行方式跟随候选的研究回放**。候选最后一次研究回放是 `--execution quotes` 的，Paper 就用报价撮合；带
   `--trade-ticks` 的，Paper 和 Live 就给源码送成交。`bars` 回放的候选 Paper 不变（不订 `@aggTrade`）。今天
   `paper/runs.py` 的恢复检查写死 `--execution bars`、`config.execution` 写死 `paper-bars`，是同一缺口的一部分。
2. **订阅哪些合约**：报价撮合的运行订阅**运行的全部合约**（与回放一致：回放的报价撮合要求每个合约都有 aggTrades，
   `TRADES_MISSING`），不是只订源码订阅了成交的那几个。源码订阅了成交的合约才把成交交给源码（`SERVED["TradeTick"]`，
   与回放相同）。不订运行之外的合约。
3. **不用 `bookTicker`**：它让 Paper 的报价与 Gate B 重放里推断的报价不同，任何对账都会把差异记成成交差异。
   Live 的成交本来就来自真实场所，也不需要它。

## 3. 数据路径

```
Binance /market @aggTrade ──Nautilus BinanceDataClient──► TradeTick (data.trades.BINANCE.<sym>)
                                                             │  Sandbox: trade_execution=False，忽略
                                                             ▼
                                        Recorder（已有的 Paper/Live 行情演员）
                          ├─ 按 a 检查连续：跳号 → 暂存该合约，REST fromId 补齐（第 5 节）
                          ├─ 逐笔推断（与 market.quotes 同一个函数）→ 报价变了：原生 QuoteTick，
                          │     ts_event = ts_init = T，两侧数量 max_quantity → data.quotes.BINANCE.<sym>
                          │     → Paper：Sandbox 报价撮合；Live：只给订阅了报价的源码
                          ├─ 源码订阅了成交：CustomData(trade_data_type(iid), tick) → 源码
                          └─ 每分钟一行 trade_ids（第 4 节）
```

- **用 Nautilus 的数据客户端，不自写 WebSocket**：Nautilus 已经订阅 `@aggTrade`、重连、重订；它丢的 `f`、`l`、`E`
  实时用不到——推断只用 `m` 和价格，连续性只看 `a`；`f`、`l` 的检查在导入归档时做（`market import-trades`）。
  `kline_events` 自写 socket 是因为它要的 `E` 被丢了，这里没有这种需要。
- **次序**：同一毫秒内回放先送报价还是先送成交、跨合约怎样排，Paper 必须照回放的合并次序（`engine/run.py`
  约 554 行和导出）来；P1 把它写成实时与回放共用的一处。
- **包装**：复用 `engine/run.py` 的 `trade_data_type(iid)` 和按合约缓存的 DataType；`ts_init` 用收到时刻（这是
  Nautilus 给的；源码按 `ts_event` 读）。
- **Paper 的 Sandbox**：报价撮合的运行用回放的 `execution_account` 那套参数，再加 `trade_execution=False`；
  K 线照旧送给源码，`bar_execution=False` 后不再撮合。
- **Live**：成交只作信号，订单在真实场所成交；推断报价只交给订阅了报价的源码（回放给源码的也是推断报价），
  不进任何撮合。Live 的数据节点本来就有 Nautilus Binance 数据客户端（`engine/live_node.py`），只多订阅成交。

## 4. 日志格式与需要所有者批准的字段

### 4.1 为什么不记成交正文

- 同一事实只存一次：第 1.4 节表明 WS、REST、日归档逐 id 相同，市场目录已有 `agg_trade` 表（8 列源事实，
  `docs/plans/aggtrades-source-import.zh.md`），与“存外部来源给出的原始数据，形态与 Paper、Live 收到的一致”
  （`venue-klines-20261208.zh.md` 第 0 节第 2 条）相合。
- 体量：209 合约列式 0.3～0.6 GB/天/运行，三个并发运行三份；市场目录是一份，Paper 与 Live 共用。
- 代价：Gate B 和 Live 每日对照要等日归档（日末后 7～9 小时，第 6 节）。归档迟迟不到、或与日志记的 id 对不上时，
  对账记 `failed` 并写明原因，不判分歧。

被否的备选：(a) 正文以列式按 UTC 日写进运行目录，对账从日志读——不等归档，但每运行多一份 0.3～0.6 GB/天，且仍需要
下面的 id 行来说明“何时收到”；(b) JSONL 正文——7.8～14 GB/天，否。若所有者更看重不等归档，(a) 是退路，字段另审。

### 4.2 新字段

每一项都是 Paper 日志 `events.jsonl` 与 Live 证据包 `evidence/market.jsonl` 里的行（同一函数写出，
`engine.realtime.MarketRows`），不进研究账本、DoltHub 或 Git。每一项都要所有者单独批准（AGENTS.md）。

| # | 字段 | 消费者 | 独立事实 | 为何不能从已存数据推出 |
|---|---|---|---|---|
| F1 | `trade_ids` 行，每个 UTC 分钟末一行：`{wall_ns, last_ids: [[symbol, a], …]}`，只列这一分钟收到过成交的合约，`a` 是这一分钟交给推断的最后一个聚合 id | 对账：哪些成交在哪一分钟到了源（迟到的成交 → 原因 `late_trade`）；恢复：从每个合约最后一个 id 续接（第 5 节）；对账检查日志 id 与归档是否衔接 | 实时进程何时收到了哪些成交 | 归档只有成交时刻 `T`，没有收到时刻；只记摘要或计数定位不到 id。体量：209 个合约每分钟约 4 KB，约 6 MB/天，与 #5332 后的 `kline_events` 同量级 |
| F2 | `trade_gap` 行：`{wall_ns, instrument_id, from_id, to_id, filled_ns}`，WS 跳号时写；`filled_ns` 为 REST 补齐时刻，补不到（超过 2 天）为 null | 对账：缺口窗口内的差异归为 `trade_gap`；补不到的缺口让当天对账记 `failed` | 实时流在哪一段漏了、何时补上 | F1 只能看出跳号，看不出补齐发生在何时、是否补到；Nautilus `socket` 行只记连接起落，不记 id |
| F3 | `paper_run.config.execution` 新增取值 `paper-quotes`（已有键，今天只有 `paper-bars`） | `paper start`、恢复检查（今天写死 `--execution bars`）、`paper compare` 选执行方式、IDE | 这次 Paper 用哪种撮合 | 能从候选的研究回放推出启动时的选择，但恢复和对账必须用启动时的那个，候选以后再回放会变；与 `trial.purpose` 加取值同类：不加列，给已有键加一个值 |
| F4 | `paper_run.config.trade_ticks`（布尔）与 Live 清单 `config.trade_ticks` | 运行器决定 `SERVED["TradeTick"]`；对账的重放是否加 `--trade-ticks` | 这次运行是否给源码送成交 | 同 F3：启动时的选择；回放回执 `counts.trade` 说的是候选那次回放，不是这次运行。可能可以并进 F3 的取值（`paper-quotes-trades`），请审阅者判断 |

第 1.2 节的价位前视不加字段：实时用运行条款的 `tick`（运行条款快照已存）；对账重放按归档算当天的 `increment`。两者
只在当天超过 10% 成交不在 `tick` 网格上时不同，而且只影响被推开的那一侧。P1 统计已存 BTC/ETH/SOL 有多少天如此；
若不是零，该天的差异由对账按 `increment != tick` 读时归为 `increment`，不存。

## 5. 恢复与补缺

- **跳号**：`a` 大于上一个 id 加一。该合约后续成交暂存，后台按 `fromId = 上一个 id + 1`、`limit=1000` 循环读 REST
  直到接上，按 id 依次送入推断、再送给源码（源码晚收到，但收到的序列与回放相同），写 F2。REST 权重 20，经
  `engine/rest_pace.py` 与 K 线、资金费、账户读共享每分钟 2 400 的预算。估计：209 个合约断线 10 秒约 8 000 条、每个
  合约至少一次请求，约 4 200 权重，约两分钟补完；期间其他合约照常。
- **超过 2 天**（REST `-4166`）：补不到，写 `filled_ns = null`；推断状态从下一条成交重新开始（与回放跨缺口一样是
  拒绝点，Paper 不停），当天对账记 `failed`。
- **重启恢复**：Paper 恢复把日志截回 checkpoint（`engine/paper_checkpoint.py`），从最后一行 F1 取每个合约的 id，
  REST 续接；推断状态（bid、ask）不在 checkpoint 里，从最后一个 id 往前再读一段，直到两侧各有一笔成交，从那里
  重推。读码判断：bbo-v2 的状态只由每侧最近一笔成交及其后的推开决定，往前读到两侧都成交过之后的状态与从月初推起的
  相同；P1 在已存的 BTC/ETH/SOL 上逐日证明（任取起点重推，与批处理的状态逐笔相同）。证明不成立，就要把状态写进
  checkpoint，那是一个新字段，另审。
- **安静的合约**：长时间没成交不是缺口；跳号只在下一笔到达时发现，那时先补齐再处理这一笔。

## 6. Gate B、`paper compare` 与 Live 每日对照

- 重放侧照研究回放：`--execution quotes`（F4 为真再加 `--trade-ticks`），数据来自市场目录。Paper 的合约要先导入
  aggTrades：`market follow` 跟随正在运行的报价撮合 Paper 和 Live 的合约，导入每天的归档（今天市场目录只有
  BTC/ETH/SOL）。
- 触发：Gate B 今天在 `D + 15 min` 比（`paper-parity-gates-20261207.zh.md`）。报价撮合的运行改为“D 之前最后一天的
  归档已导入”之后再比（约 `D + 9 h`）；指数节奏（第 1、2、4、8……日）下只是同一天晚几个小时。等待超过 24 小时记
  `failed`。
- 对账先核对：归档在 `[运行开始, until)` 的 id 与日志 F1 的范围衔接，F2 的缺口都在里面；对不上记 `failed`
  （不是分歧：说明来源不一致，不能判断）。
- 新的差异原因 `late_trade`（F1：成交到达分钟晚于 `T` 所在分钟一分钟以上）、`trade_gap`（F2）、`increment`
  （第 4.2 节）进入 `replay.comparison.attribute`，其余判定（`replay.rerun.divergence`）不变。
- 成本：重放要逐笔回放。#5082 的 Live 每日对照已经随运行天数线性增长（209 合约 30 天 1149 MiB）；加上每天
  38～70M 条成交，时长和内存都会大幅增加，未测。所以分阶段（第 7 节）先只开 BTC/ETH/SOL，P3 测 3 合约一天、30 天
  的对账时长与峰值，再决定能开多大的池。
- Live 每日对照（`live/daily.py`，#5082）走同一个比较；Live 的成交是真实场所的，成交差异照旧由已有原因解释。

## 7. 分阶段与验收

| 阶段 | 做什么 | 验收 |
|---|---|---|
| P0 原生探测（rc7，不改产品） | ① Sandbox `trade_execution=False` 时 TradeTick 不动簿；② 演员发布的原生 QuoteTick 进 Sandbox，市价单按推断的 ask 成交；③ `subscribe_trades` 3 个合约跑通；④ 1 000 条/秒时演员的 CPU；⑤ Demo 上一天全量 WS vs 归档逐 id 对照 | 每项有可重跑的探测脚本和结果，记在本文；①②任一不成立就回到设计 |
| P1 抽出逐笔推断 | 把 `market.quotes` 的内层循环抽成实时与批处理共用的函数；把报价与成交的合并次序写成一处；统计 `increment != tick` 的天数 | 行为不变：`engine/README.md` 的配对原生回放，报价撮合加成交的研究回放前后逐字节相同 |
| P2 Paper | 执行方式跟随候选（F3、F4）；订阅与推断；F1、F2；REST 补缺；回环场所加 `@aggTrade` 推送与 `/fapi/v1/aggTrades`（`tests/live_loopback/venue.py` 已有 `@kline_1m` 推送的同样形状） | 回环故障测试：断线、跳号补齐、超过 2 天补不到、重复 id、重启续接、慢合约；全量测试通过 |
| P3 对账 | `market follow` 跟随 Paper 合约；Gate B 与 `paper compare` 走报价撮合重放；三个新原因 | **配对原生回放**：一个跨至少两个 UTC 日边界的 3 合约 Paper 运行，用归档重放必须复现 Paper 的决策与成交（Gate B `agrees`，无 `unexplained` 组），差异只来自已登记的原因；测对账时长与峰值内存 |
| P4 Live 与 Demo | Live 订阅与送成交；Live 每日对照 | Demo 试跑至少两个日边界（Demo 不是 Live 与回放一致的证据，AGENTS.md）；回环场所跑 Live 的断线与补缺；真实账户运行由所有者本人启动 |
| P5 放大 | 按 P3 测得的对账成本定池的上限，再开大池 | 一次 209 合约（或测得的上限）Paper 运行的对账在控制器内存内完成 |

每个阶段一个 PR，基于 `main`。日志多了新行是破坏性的 Paper 日志变更，按 #5334 不进同一版本线的小版本。

## 8. 规模与风险

- 带宽：3 合约约 +0.75 GB/天，209 合约约 +7.8 GB/天，接近今天每运行的总量翻倍；VPS 流量配额要算进去。
- 运行器内存：实时推断可以忽略，但 Nautilus 把每条成交过一次消息总线、Python 演员每秒处理约 440～800 条（209
  合约），CPU 未测（P0 ④）。`runner_memory` 的每合约 8 MiB 不一定够，P2 测。
- 对账成本是最大的未知数（第 6 节），可能把大池的 Gate B 推出控制器上限；那时大池先只做 K 线撮合，不是本设计能
  解决的。
- 来源一致性的样本小（第 1.4 节）；不一致时对账 `failed`，不会误判为一致。
- 价位前视（第 4.2 节）：极少数日子推开的一侧差一个价位以内。
- 次序：Paper 按到达处理，回放按 `T`；跨合约到达次序与 `T` 次序不同时，源码看到的交错不同。与今天 K 线迟到的处理
  一样靠归因（`late_trade`），不做回放里的延迟模拟。

## 9. 不做什么

- 不用 `bookTicker`、不用 Binance 深度做撮合（L1 推断与回放一致是本设计的目的）。
- 不自写成交 WebSocket，不另建撮合、账本或数据引擎；不用 Nautilus `StreamingConfig`（rc7 的自定义类型无法写入，
  `paper-trading-design.zh.md` 第 6.3 节）。
- 不把成交正文记进日志（第 4.1 节；备选 (a) 留给所有者）。
- 不改研究侧的回放、规则 bbo-v2 或任何门槛；不改 `kline_events`。
- 不让 K 线撮合的 Paper 订阅成交。

## 10. 独立审阅

（待填：审阅者只拿到本文和仓库。）
