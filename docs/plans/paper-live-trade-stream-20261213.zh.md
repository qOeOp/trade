# Paper 与 Live 的成交流：与回放同源的推断报价和逐笔成交

状态：实施中（所有者 2026-12-13 批了设计与字段）。P0 原生探测 2026-12-22 做了 ①②③⑤，⑥ 只做了一小时（第 7.1 节），改了第 3 节的注入方式；P0b（Sandbox 强平）等上游；其余未实现，Paper 订阅成交仍以 `TRADES_NOT_SERVED` 停止。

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

本文接受前四条，**对第五条（把 aggTrades 正文记进日志）提出异议**（第 4.1 节）：测量表明 WebSocket、REST 和
Binance 日归档逐 id 完全相同，正文记进每个运行的日志是同一事实的第二份，体量是今天日志的 4～170 倍；改为对账从
Binance 日归档取（`/tmp` 工作副本，月份结束后由市场目录导入），日志只记例外（迟到的成交）。独立审阅（第 10 节）
另找出两处挡路的事实：rc7 的 Sandbox 没有强平和保证金模型的配置（第 3.1 节：保证金随 rc10 解决，强平没有原生办法），市场目录只导入已结束的
月份（第 6 节）。

### 0.1 所有者对本文的决定（2026-12-13，经协调会话转达）

1. 对账时机：「等日归档再对账」——维持本文：日志不记成交正文，日归档到了（约 D+9 h）再对账（第 4.1、6 节）。
2. 字段：「这个你自己讨论并判断吧 必要的字段可以加的」——委托协调会话。协调会话判断：F1 `late_trade` 行、F2 记录器
   状态 `trade_ids`（`[a, T]`）、F3 `config.execution` 取值 `paper-quotes` 按第 4.2 节的缩小形状**批准**；每一项都有
   具名的消费者和第 10 节的独立审阅。已登记进 `stored-fields.zh.md`（设计已批，未实现）。
3. 强平与保证金：所有者不在初稿的 (A) 归因、(B) 挡住之间选：「这个是另外需要设计 在这个任务前做的事嘛 正常来说这些
   模型都该有 且回放和paper是保持一致的吧」。所以一致是目标，作为本计划里 P2 之前的前置步骤（P0b），不作归因；
   第 3.1 节按原生探测的结果重写。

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
rc7 的 `SandboxExecutionClientConfig`（安装包 `adapters/sandbox/__init__.pyi`）有 `trade_execution`、`bar_execution`、
`book_type`、`fill_model`、`liquidity_consumption`，**没有** `liquidation_enabled` 和 `margin_model`：回放报价环境的
原生强平和 `StandardMarginModel`（`engine/config.py` 约 184-190 行，`engine/run.py` 约 704-710 行）在 Sandbox 里
配不出来（第 3.1 节）。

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
| REST `fromId` 能回溯多远 | 约 1.5 天前的 id 能取；更早拒绝（Binance 说 2 天，下文按实测的 1.5 天算） `-4166 "Search window is restricted to recent 2 days only."` |
| REST `aggTrades` 权重 | Binance 公布 20；`engine/rest_pace.py` 的 `WEIGHTS` 还没有它（按 1 计），实现时要加 |

样本小（3 个合约 20 秒的 WS、一个合约一天的归档），第 7 节 P0 在 Demo 上做一天全量的对照。

### 1.5 WebSocket 上限

#4922（已关）：Binance 文档写每连接 1024 个流；“每连接 200 个”是 Nautilus 客户端的分批。2026-12-08 的探测发现
真正的上限是约 16 KiB 的请求行（567 个 `@kline_1m` 加 321 个 `@markPrice` 共 888 个流能升级，再多一个得
`414 Request-URI Too Large`）。Nautilus 用 SUBSCRIBE 消息订阅、每连接 200 个，不受请求行限制；仓库自己的
`kline_events` 把流写在 URL 里，`@aggTrade` 名字多一个字节，推断一条连接约能放 840 个，覆盖 522 个合约（推断，
未探测）。本设计用 Nautilus 的订阅，不另开 URL 连接（第 3 节）。

## 2. 范围

1. **执行方式跟随候选的研究回放**。候选最后一次研究回放是 `--execution quotes` 的，Paper 就用报价撮合，并且给源码
   送成交（回放的 `--trade-ticks` 只在报价环境里成立，`engine/run.py` 约 802 行；没订阅成交的源码收不到任何东西，
   所以报价撮合的 Paper 一律供应成交，对账的重放一律加 `--trade-ticks`）。`bars` 回放的候选 Paper 不变（不订
   `@aggTrade`）。今天 `paper/runs.py` 的恢复检查与 `replay/rerun.py` 写死 `--execution bars`、`config.execution`
   写死 `paper-bars`，是同一缺口的一部分。
2. **订阅哪些合约**：报价撮合的运行订阅**运行的全部合约**（与回放一致：回放的报价撮合要求每个合约都有 aggTrades，
   `TRADES_MISSING`），不是只订源码订阅了成交的那几个。不订运行之外的合约。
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
                          │     ts_event = ts_init = T，两侧数量 max_quantity，经仓库的 Python 数据客户端
                          │     （第 7.1 节）进 DataEngine：缓存与 data.quotes.BINANCE.<sym> → Paper：Sandbox 报价撮合；
                          │     Live：只进缓存
                          ├─ CustomData(trade_data_type(iid), tick)，同一个客户端、排在报价之后 → 订阅了成交的源码
                          └─ 迟到的成交：late_trade 行（第 4 节）
```

- **用 Nautilus 的数据客户端，不自写 WebSocket**：Nautilus 已经订阅 `@aggTrade`、重连、重订。它丢的 `E` 不需要
  （迟到按收到时刻减 `T` 算）。它丢的 `f`、`l` 有一处要用：`aggtrades.follows` 只在 id 重复且 `T` 更晚、`f` 大于上一笔
  的 `l` 时接受重复 id（`market/aggtrades.py` 约 72-80 行；归档里真有这种重复，SOLUSDT 2025-07-16）。实时只能看 `a`
  和 `T`：同 id、`T` 更晚的当作新成交送入推断（与归档的合法重复一致），同 id 同 `T` 的当作 WS 重发丢掉；`f`、`l` 的
  检查留给对账时导入归档。两者分歧时对账记 `failed`。推断只用 `m` 和价格，其余都不用。
- **报价与成交经一个 Python 数据客户端进 DataEngine**（P0 探测后改，第 7.1 节）：回放里源码能读缓存里的报价，实时也要
  让缓存里有同样的报价。rc7 的 Python 演员够不到 `DataEngine.process`（`Cache` 没有 `add_quote`；`publish_message` 走
  无类型的 `publish_any`，Sandbox 按类型订阅 `subscribe_quotes`，收不到）。原生办法是 rc7 的 Python 适配器基类
  `nautilus_trader.live.clients.MarketDataClient`：`add_data_client` 注册，`_handle_data` 把报价和 CustomData 送进同一条
  数据通道，DataEngine 更新缓存并按类型发布。这个客户端不开网络、不建撮合，只是推断结果的入口；`venue` 必须为空（不用 `add_data_client` 的 `RoutingConfig`；设成
  `BINANCE` 时 DataEngine 把源码的 `subscribe_trades` 有时路由给它，4 次里 1 次）。源码不能订阅报价（三条路径都拒绝，
  `engine/strategy.py` 约 57-63 行），所以 Live 不向源码“送”报价，只让缓存一致。
- **包装**：复用 `engine/run.py` 的 `trade_data_type(iid)` 和按合约缓存的 DataType；`ts_init` 是收到时刻（Nautilus
  给的；源码按 `ts_event` 读）。
- **Live**：成交只作信号，订单在真实场所成交；推断报价只进缓存，不进任何撮合。Live 的数据节点本来就有 Nautilus
  Binance 数据客户端（`engine/live_node.py`），只多订阅成交。

### 3.1 强平与保证金：回放与 Paper 必须一致（前置步骤 P0b）

**要求**：今天 K 线撮合的回放与 Paper 都不开强平、都按杠杆算保证金，两边一致。报价撮合的回放开原生强平和
`StandardMarginModel`（`engine/config.py` 约 184-190 行），报价撮合的 Paper 也必须一样。不自写强平或保证金引擎
（AGENTS.md），差异不作归因。

**原生探测**（2026-12-13，只读：rc7 sdist 源码，sha256 与 `uv.lock` 一致；上游 `v2.0.0rc10` 与 `develop` 的源码）：

| 问题 | rc7（现在） | rc10（#4512 要升到的版本） | develop |
|---|---|---|---|
| Sandbox 用什么撮合 | 每个合约直接建 `OrderMatchingEngine`（`crates/adapters/sandbox/src/execution.rs` 约 990-1020 行），**没有** `SimulatedExchange` | 同 | 同 |
| 强平在哪 | 只在回测的 `SimulatedExchange::process_liquidations`（`crates/backtest/src/exchange.rs` 约 1774 行，受 `liquidation_enabled` 控制） | Sandbox 源码里没有任何 liquidation | 同 rc10 |
| 保证金模型 | Sandbox 配置没有；账户默认 `LeveragedMarginModel`（`crates/model/src/accounts/margin_model.rs` 约 199-203 行）；`MarginAccount::set_margin_model` 没有 Python 绑定，`cache.account()` 返回副本（`crates/common/src/python/cache.rs` 约 2994 行），建好后改不了 | `SandboxExecutionClientConfig(margin_model=…)`，Python 可传（上游提交 `de0bc362e`，2026-10-25 “Add Python margin models to simulation configuration”；`execution.rs` 约 489 行对 Sandbox 的保证金账户 `set_margin_model`） | 同 rc10 |
| 上游有没有相关 issue 或 PR | 搜 “sandbox liquidation”：issue 与 PR 都没有 | | |

**结论与路线**：

- **保证金模型**：rc7 没有原生办法；rc10 原生有。路线：随 rc10 升级（#4512）在 Sandbox 配置里传 `StandardMarginModel`，
  不另做。升级前报价撮合的 Paper 拒绝启动（新拒绝码，例如 `PAPER_QUOTES_NEEDS_UPGRADE`；拒绝不是存储字段）。
- **强平：rc7、rc10、develop 都没有原生办法**。Sandbox 不走 `SimulatedExchange`，强平只在回测场所里。所以这一项
  按要求给所有者明说：在 Nautilus 补上之前，报价撮合的 Paper 做不到与回放一致的强平。可走的路：
  1. 向 Nautilus 提 issue，请 Sandbox 支持 `liquidation_enabled`（草稿在附录 A；Nautilus 同时只许一个未关的 issue，
     每次发帖要所有者批准；**未发**）。等上游实现并升级后再开报价撮合的 Paper。
  2. 在那之前，报价撮合的 Paper 一律拒绝启动（与保证金同一个拒绝码），本计划的 P2 及以后都等着；P0、P1（抽出推断）
     不受影响，可以先做。
  3. 不选：自写强平（违反 AGENTS.md）；把强平差异归因放过（所有者已否）。若所有者想在上游之前先跑，只能另作决定。
- 先做 P0 探测：rc10 的 Sandbox 传 `StandardMarginModel` 后，同一组订单的保证金与拒单与回放逐笔相同。

### 3.2 次序

回放在同一 `ts_init` 上逐合约排：MARK、该合约这一毫秒的全部报价、全部成交，再到下一个合约；“成交触发的市价单按这一
毫秒最后的报价成交”（`engine/run.py` 约 376-381、494-566 行）。分钟 K 线（`ts_init` = 分钟末）排在这一毫秒的成交
之后。实时要做到同样的次序：

1. **同一毫秒**：演员收到某合约 `T` 的成交时，先推断并注入报价，成交暂存；等该合约来了 `T' > T` 的成交，或墙钟过了
   `T` 之后的一个小等待（暂定 50 ms，Demo 上按到达间隔定），才把 `T` 的成交按 id 依次交给源码。这样源码看到成交时，
   簿上已是这一毫秒最后的报价。代价是成交信号晚最多一个等待。
2. **分钟边界**：沿用已定的规则（`venue-klines-20261208.zh.md` 第 0 节：「桶边界上的次序以回放为准：Paper 和 Live
   扣下其他事件，等 bar 到了再放」）：`T` 落在新分钟的成交与报价扣到上一分钟的 K 线交给源码之后再放。报价被扣，
   Sandbox 撮合也跟着晚，次序与回放相同。
3. **持有回调**：Paper 今天把源码的数据回调扣到下一次数据派发（`engine/paper.py` 约 27-34 行，`release_before`），
   使 Sandbox 在 K 线上的成交先进缓存。报价撮合下，成交 k 的回调要在报价 k+1 进 Sandbox **之前**放出，否则回调里
   下的单按报价 k+1 成交，回放按报价 k。P0 ③（第 7.1 节）：报价与成交经同一条数据通道依次注入时，成交 k 的
   回调在报价 k+1 之前运行、它下的单按报价 k 成交，看来成交回调不必持有；是否持有由 P2 的回环测试定。
4. **跨合约**：同一毫秒两个合约的到达次序不一定是回放的合约次序。不做排序缓冲，差异归 `late_trade` 或现有的
   `consequence`。

所以“完全一致”只对单个合约、按上面三条做到；对多合约在同一毫秒互相触发的源码，对账靠归因，不承诺逐字节一致。

## 4. 日志格式与需要所有者批准的字段

### 4.1 为什么不记成交正文

- 同一事实只存一次：第 1.4 节表明 WS、REST、日归档逐 id 相同；市场目录已有 `agg_trade` 表（8 列源事实，
  `aggtrades-source-import.zh.md`），与“存外部来源给出的原始数据，形态与 Paper、Live 收到的一致”
  （`venue-klines-20261208.zh.md` 第 0 节第 2 条）相合。
- 体量：209 合约列式 0.3～0.6 GB/天/运行，三个并发运行三份；归档只取一份，Paper 与 Live 共用。
- 代价：Gate B 和 Live 每日对照要等日归档（日末后 7～9 小时，第 6 节）。归档迟迟不到、或与日志对不上时，对账记
  `failed` 并写明原因，不判分歧。

被否的备选：(a) 正文以列式按 UTC 日写进运行目录，对账从日志读——不等归档，但每运行多一份 0.3～0.6 GB/天；
(b) JSONL 正文——7.8～14 GB/天，否。若所有者更看重不等归档，(a) 是退路，字段另审。

### 4.2 新字段

Paper 日志 `events.jsonl` 与 Live 证据包 `evidence/market.jsonl` 的行由同一函数写出（`engine.realtime.MarketRows`），
不进研究账本、DoltHub 或 Git。每一项都要所有者单独批准（AGENTS.md）。下表是按独立审阅（第 10 节）改过的版本。

| # | 字段 | 消费者 | 独立事实 | 为何不能从已存数据推出 |
|---|---|---|---|---|
| F1 | `late_trade` 行：`{wall_ns, instrument_id, first_id, last_id}`，只在一批成交交给源码时比它的 `T` 晚过阈值才写（照 `late_aggregate` 的先例；阈值暂定 1 s，Demo 上按到达延迟的分布定）；REST 补齐的成交必然迟到，也由这一行记下 | `paper compare`、Gate B、`live compare` → `replay.comparison.attribute` 的新原因 `late_trade`：这些成交之后该合约的差异归它 | 实时进程交给源码的时刻晚于成交时刻 | 归档只有 `T`，没有收到时刻；Nautilus `socket` 行只记连接起落，不记 id；只记计数定位不到哪几笔 |
| F2 | checkpoint 的记录器状态（`engine/paper_session.py` 约 700-707 行 `value["recorder"]`，与 `marks` 并列）加 `trade_ids`：每个合约在 cut 时最后**交给推断和源码**（不是最后收到）的一笔 `[a, T]`；还没成交过的合约没有条目，走冷启动 | Paper 恢复：从这里 REST 续接，不重送、不漏送；报价预热从这个 id 往前读 | 进程在 cut 时处理到哪一笔（取决于到达与处理，补缺时较新的成交被暂存） | 原生缓存不存行情（`save_market_data=False`），内存里的最后一笔是“收到”的不是“交出”的；记录器状态只有 `cut_ns`、`minute`、`marks`、`funding`、`protection`；`current.json` 只有哈希；日志没有逐笔行；按 `cut_ns` 从 REST 按时间取，同一毫秒多笔、未到的成交都会造成重送或漏送。存 `T` 是为重复 id（同 id 更晚的 `T`）分得清哪一次已交出 |
| F3 | `paper_run.config.execution` 新增取值 `paper-quotes`（已有键，今天只有 `paper-bars`） | `paper start`、恢复检查、`paper compare`、Gate B 选执行方式；IDE | 这次 Paper 用哪种撮合 | 启动时的选择：`config` 存了 `candidate`，没存它跟随的那次回放（`paper/runs.py` 约 484、528 行），候选以后再回放会变；与 `trial.purpose` 加取值同类：不加列，给已有键加一个值 |

初稿的 `trade_ids` 每分钟行（每分钟所有合约的最后 id）与 `trade_gap` 行，以及单独的 `trade_ticks` 布尔，按审阅
去掉，理由见第 10 节第 F1、F2、F4 条。Live 清单不加字段：Live 的执行在真实场所，送不送成交跟随候选的执行方式，
清单已存候选。

第 1.2 节的价位前视不加字段：实时用运行条款的 `tick`（运行条款快照已存），对账重放按归档算当天的 `increment`。
两者只在当天超过 10% 成交不在 `tick` 网格上时不同，而且只影响被推开的一侧。P1 统计已存 BTC/ETH/SOL 有多少天
如此；该天的差异对账读时按 `increment != tick` 归为 `increment`，不存。上限：一个运行里这样的天多于运行天数的 1%，
或者某一天被推开的报价超过 100 笔，就回到设计（考虑 bbo-v3 以条款 `tick` 为准，那是研究规则的改动，要单独评审）。

## 5. 恢复与补缺

- **冷启动**：运行开始时每个合约还没有报价。回放从月初或前一天推起，开始时已经是热的。所以 Paper 启动也要预热：
  从当前往前读 REST，直到两侧各有一笔成交，从那里推出状态。独立审阅核实了收敛：每侧各成交一次之后，`derive` 的
  状态与起点无关（`market/quotes.py` 约 130-152 行）。P1 在已存的 BTC/ETH/SOL 上逐日证明（任取起点重推，与批处理
  的状态逐笔相同）。
- **跳号**：`a` 大于上一个 id 加一。该合约后续成交暂存，后台按 `fromId = 上一个 id + 1`、`limit=1000` 循环读 REST
  直到接上，按 id 依次送入推断、再交给源码（源码收到的序列与回放相同，只是晚），写 F1。REST 权重 20，经
  `engine/rest_pace.py` 与 K 线、资金费、账户读共享每分钟 2 400 的预算（要把 `/fapi/v1/aggTrades` 加进 `WEIGHTS`）。
  估计：209 个合约断线 10 秒约 8 000 条、每个合约至少一次请求，约 4 200 权重，约两分钟补完；期间其他合约照常。
- **补不到**（超过约 1.5 天，REST `-4166`）：重放跨不过这样的缺口，Paper 停止并拒绝 `TRADES_UNRECOVERABLE`（新拒绝码，
  不是存储字段）。运行中的进程只会在连续断线 1.5 天以上时遇到。
- **重启恢复**：Paper 恢复只接受与 checkpoint 一致的日志并往后追加（`engine/paper_checkpoint.py`），从 F2 的 `[a, T]` 用 REST 续接，推断状态
  按冷启动的办法重建，但从 F2 的 id 往前读（不是从当前往前），这样续接点的报价与回放相同。停机期间的成交怎样进 Sandbox（里面有恢复出来的挂单），照今天恢复对补回 K 线的处理（
  `engine/paper_session.py` 约 391-430 行）做，对账按已有的 `segment` 切分；P2 写清并用回环测试锁住。
- **安静的合约**：长时间没成交不是缺口；跳号只在下一笔到达时发现，那时先补齐再处理这一笔。

## 6. Gate B、`paper compare` 与 Live 每日对照

- **数据从哪来**：市场目录只导入已结束的月份（`market/store.py` `closed_month`，开放月份拒绝 `MONTH_INVALID`；
  `market/aggtrades.py` 每个合约月一个文件，写后不改；`market follow` 也按整月）。所以月内的对账不能读市场目录。
  办法：对账自己下载 Binance 日归档（data.binance.vision 的 `aggTrades` 日 zip 及其 `.CHECKSUM`），经同一套解码与
  检查（`market/aggtrades.py`）放进控制器的临时目录，作为工作副本给导出读；各运行共用，月份结束、市场目录导入了
  那个月之后删掉。不改市场目录的存储规则（那是另一份评审）。Paper 启动时的恢复检查（`paper/runs.py` 约 400-405 行，
  重放市场的最后两天）同样读这个缓存。
- **导出**：今天 `market.export` 只读市场目录的文件；P3 让它也能读这个缓存里的日文件（同一列、同一编码）。
- 重放侧照研究回放：`--execution quotes --trade-ticks`。
- **触发**：Gate B 今天在 `D + 15 min` 比（`paper-parity-gates-20261207.zh.md`）。报价撮合的运行改为“D 之前最后一天
  的归档已取到”之后再比（约 `D + 9 h`）；指数节奏下只是同一天晚几个小时。等待超过 24 小时记 `failed`。
- 对账先核对：归档 id 连续（导入检查已做）；实时按 `a` 与 `T` 接受的重复与归档按 `f`、`l` 接受的一致，否则 `failed`。
- 新原因 `late_trade`（F1）、`increment`（第 4.2 节） 进入
  `replay.comparison.attribute`；判定（`replay.rerun.divergence`）不变。
- **成本**：每次 Gate B 从运行开始重放（`paper-parity-gates` 第 88 行附近），并从月初推断报价，每个合约最高约
  740 MiB（第 1.3 节）。#5082 的 Live 每日对照已经随运行天数线性增长（209 合约 30 天 1149 MiB）；再加每天
  38～70M 条成交，时长和内存都会大幅增加，未测。所以分阶段（第 7 节）先只开 BTC/ETH/SOL，P3 测 3 合约一天、
  30 天的对账时长与峰值，再决定能开多大的池。
- Live 每日对照（`live/daily.py`，#5082）走同一个比较；Live 的成交是真实场所的，成交差异照旧由已有原因解释。

## 7. 分阶段与验收

| 阶段 | 做什么 | 验收 |
|---|---|---|
| P0 原生探测（rc7，不改产品；2026-12-22 做了 ①②③⑤，⑥ 一小时，第 7.1 节） | ① Sandbox `trade_execution=False` 时 TradeTick 不动簿；② 注入的 QuoteTick 进 Sandbox 和缓存，市价单按推断的 ask 成交；③ 注入的报价与 `release_before` 的先后（第 3.2 节第 3 条）；④（移到 P0b）；⑤ `subscribe_trades` 3 个合约跑通，1 000 条/秒时演员的 CPU；⑥ Demo 上一天全量 WS vs 归档逐 id 对照，含重复 id | 每项有可重跑的探测脚本和结果，记在本文；①②③任一不成立就回到设计 |
| P0b 前置：账户一致 | 随 rc10 升级（#4512）给 Sandbox 传 `StandardMarginModel`；强平等 Nautilus 支持（附录 A 的 issue，所有者批准后发）；在此之前报价撮合的 Paper 拒绝启动 | 原生探测：同一组订单在 Sandbox 与回放的保证金、拒单相同；强平：上游实现后同一场景两边都强平。不满足就不进 P2 |
| P1 抽出逐笔推断（2026-12-22 做完，第 7.2 节） | 把 `market.quotes` 的内层循环抽成实时与批处理共用的函数；统计 `increment != tick` 的天数；证明任意起点的收敛 | 行为不变：`engine/README.md` 的配对原生回放，报价撮合加成交的研究回放前后逐字节相同 |
| P2 Paper | 执行方式跟随候选（F3）；订阅、推断、次序（第 3.2 节）；F1、F2；REST 补缺；回环场所加 `@aggTrade` 推送与 `/fapi/v1/aggTrades`（`tests/live_loopback/venue.py` 已有 `@kline_1m` 推送的同样形状） | 回环故障测试：断线、跳号补齐、补不到、重复 id、重启续接、冷启动、安静合约。**回环精确一致测试**：回环场所按实时速度推送一天的归档，确定性的单合约源码，Paper 的决策与成交必须与同一归档的回放逐字节相同——把设计缺口和网络噪声分开 |
| P3 对账 | 归档缓存与导出读缓存；Gate B、恢复检查与 `paper compare` 走报价撮合重放；新原因 | **配对原生回放**：一个跨至少两个 UTC 日边界的 3 合约 Paper 运行（真实 Binance），用归档重放复现 Paper 的决策与成交（Gate B `agrees`，无 `unexplained` 组），差异只来自已登记的原因；测对账时长与峰值内存 |
| P4 Live 与 Demo | Live 订阅与送成交；Live 每日对照 | Demo 试跑至少两个日边界（Demo 不是 Live 与回放一致的证据，AGENTS.md）；回环场所跑 Live 的断线与补缺；真实账户运行由所有者本人启动 |
| P5 放大 | 按 P3 测得的对账成本定池的上限，再开大池 | 一次 209 合约（或测得的上限）Paper 运行的对账在控制器内存内完成 |

每个阶段一个 PR，基于 `main`。日志多了新行、checkpoint 多了键是破坏性的 Paper 变更，按 #5334 不进同一版本线的小版本。

### 7.1 P0 结果（2026-12-22，rc7，Binance 公共行情，无密钥）

探测脚本和原始输出附在 #5955 的说明里。节点照 `engine.realtime.node_base`，Sandbox 关 K 线撮合与成交撮合
（`bar_execution=False`、`trade_execution=False`、L1_MBP），推断报价经第 3 节的 Python 数据客户端注入；每项跑过两到四次，
结果相同。

| 项 | 结果 | 结论 |
|---|---|---|
| ① 成交不动簿 | 收到 50 笔以上 BTC 成交、没注入报价时，市价单被拒 `No market for BTCUSDT-PERP.BINANCE`；缓存报价为空 | 成立：`trade_execution=False` 的 Sandbox 不拿 TradeTick 建簿（第 1.1 节提醒的回测场所行为在 Sandbox 上不出现） |
| ② 注入报价进缓存与 Sandbox | 注入远离市价的 1000/1001 后，缓存报价就是它，市价买单按 1001.00 成交；挂在 1250 的限价买单在注入 1240/1245 时按 1250 成交 | 成立，但不经 `DataEngine.process`（演员够不到），经数据客户端 |
| ③ 次序 | 注入是排队的：同一回调里先注入再下单，单按**旧**报价成交，缓存也还是旧的。按“报价 k、CustomData(成交 k)、报价 k+1”连续注入时，成交 k 的回调里缓存是报价 k，报价 k 撮合的挂单成交已进缓存，回调里下的市价单按报价 k 成交（报价 k+1 已在它后面排队） | 成立：同一条数据通道先报价后成交，rc7 的实时运行器在下一条数据之前先处理执行事件与命令，所以“成交触发的单按这一毫秒最后的报价成交”可以原生做到，第 3.2 节第 1 条的同毫秒缓冲照旧，第 3 条不必由演员提前放出回调。Paper 今天对数据回调的持有（`release_before`）是 K 线撮合的需要；报价撮合下成交回调是否还要持有，P2 用回环测试定 |
| ⑤ CPU | 每对（报价 + CustomData 成交）进 DataEngine、Sandbox 和源码回调约 4.3 µs（10 万对 0.43 s CPU，约 21 万对/秒）；真实 BTC/ETH/SOL 流上源码的 `on_trade` 每笔约 5 µs | 209 个合约约 440～800 条/秒，节点开销不到 1% 个核，不挡路 |
| ⑥ WS 与来源逐 id 对照 | 2026-12-22 06:35～07:35 UTC 经 Nautilus `subscribe_trades` 收 BTC/ETH/SOL 共 163 082 笔，与 REST `fromId` 逐 id 比价、量、`T`、主动方：0 处不同，0 个 id 缺口，0 次重发，没有同 id 的重复；收到时刻（`ts_init`）比 `T` 晚中位 3～99 ms、p99 0.26～0.49 s、最大 0.70 s | 部分：只有一小时、不在 Demo、不是验收要的一整天；整天对照并入 P2 的 Demo 试跑。日归档那一段按第 1.4 节 REST 与归档逐 id 相同推过来，每次对账（P3）都会再核对，不一致记 `failed`。F1 的阈值 1 s 高于这一小时的最大延迟 |

### 7.2 P1 结果（2026-12-22）

`market.quotes.quote` 是规则的逐笔函数：批处理 `derive` 逐笔调用它，实时推断调用同一个函数。在本机市场目录已存的
BTC/ETH/SOL 全部 aggTrades 上（2020-01 至 2026-11，7 304 个合约日，只读）：

- **行为不变**：按 `states()` 的方式逐日接续状态，改前（`main`）与改后的 `derive` 输出逐日逐字节相同，共约 56 亿行
  报价状态，0 天不同，0 天拒绝。每笔多一次函数调用，微基准上 280 万笔多约 0.07 s，约为第 1.3 节一天 `derive` 用时的 15%（未在导出上实测）。
- **收敛**：每一天都从当天第一笔冷启动（保留序列，不带两侧报价）另推一遍：两侧各成交一次后，冷启动的状态与接续的
  状态相同，之后每一行相同；最多要 228 笔 aggTrades。补成交行（`agg_trade_fill`）的 13 天按行的位置核对（补成交行的 id
  为负，不能按 id 排）。
- **价位前视（第 4.2 节）**：当天的 `increment` 与运行条款的 `tick` 不同的日子 BTC 777 天（到 2022-02-15）、SOL 1 145 天
  （到 2024-10-14）、ETH 0 天，全在该合约最近一次改价位之前；之后 0 天。所以第 4.2 节的上限今天不触发；合约以后改价位，
  运行条款跟着变（条款检查），只有改价位当天可能不同。

## 8. 规模与风险

- 带宽：3 合约约 +0.75 GB/天，209 合约约 +7.8 GB/天，接近今天每运行的总量翻倍；VPS 流量配额要算进去。对账下载
  归档：209 合约约 0.3～0.6 GB/天（zip 更大，按 SOL 一天 3.4 MB 的 zip 对 2.4 MB 的 Parquet 估约 1.4 倍）。
- 磁盘：归档缓存一个月 209 合约约 9～18 GB，月末导入市场目录后，市场目录同样每月多 9～18 GB（一年约 110～220 GB）。
  这与被否的备选 (a) 一个运行的量相同，只是只付一次。
- 运行器：实时推断的内存可以忽略；Nautilus 每条成交过一次消息总线、Python 演员每秒处理约 440～800 条（209 合约），
  CPU 未测（P0 ⑤）。`runner_memory` 的每合约 8 MiB 不一定够，P2 测。
- 对账成本是最大的未知数（第 6 节），可能把大池的 Gate B 推出控制器上限；那时大池先只做 K 线撮合。
- Sandbox 没有强平与保证金模型（第 3.1 节）：保证金随 rc10 解决；强平没有原生办法，报价撮合的 Paper 要等上游。
- 来源一致性的样本小（第 1.4 节）；不一致时对账 `failed`，不会误判为一致。
- 价位前视（第 4.2 节）：极少数日子推开的一侧差一个价位以内，有上限。
- 次序（第 3.2 节）：单合约可以做到与回放相同，代价是成交信号最多晚一个等待；多合约同一毫秒的交错靠归因。

## 9. 不做什么

- 不用 `bookTicker`、不用 Binance 深度做撮合（L1 推断与回放一致是本设计的目的）。
- 不自写成交 WebSocket，不另建撮合、强平、保证金、账本或数据引擎；不用 Nautilus `StreamingConfig`（rc7 的自定义
  类型无法写入，`paper-trading-design.zh.md` 第 6.3 节）。
- 不把成交正文记进日志（第 4.1 节；备选 (a) 留给所有者）。
- 不改市场目录“只导入已结束月份”的规则，不改研究侧的回放、规则 bbo-v2 或任何门槛；不改 `kline_events`。
- 不让 K 线撮合的 Paper 订阅成交；不向源码开放报价订阅。

## 10. 独立审阅

2026-12-13，一个独立子代理只拿到本文初稿和仓库，只读核对。它没有 rc7 的 Rust 源码，只核对了安装包的 `.pyi` 和
仓库代码。下面是它的发现和本文的处理；两条挡路的事实由本会话再读代码确认过。

| # | 级别 | 发现 | 处理 |
|---|---|---|---|
| 1 | 挡路 | 市场目录只导入已结束的月份（`market/store.py` `closed_month`），“`market follow` 导入每天的归档、D+9 h 比”做不到；Paper 启动的恢复检查也重放最后两天 | 采纳：对账自取日归档进 `/tmp` 缓存，导出读缓存（第 6 节）；不改存储规则 |
| 2 | 挡路 | rc7 `SandboxExecutionClientConfig` 没有 `liquidation_enabled`、`margin_model`，初稿“用回放的 `execution_account`”不成立 | 采纳：所有者定一致为目标；原生探测后第 3.1 节改写为前置步骤 P0b |
| 3 | 重要 | 回放同一毫秒先报价后成交、K 线在这一毫秒的成交之后；实时不知道一毫秒何时结束 | 采纳：第 3.2 节第 1、2 条，带等待上限；不再承诺多合约逐字节一致 |
| 4 | 重要 | Paper 持有回调到下一次派发（`release_before`），报价 k+1 先进 Sandbox 会让成交 k 触发的单按 k+1 成交 | 采纳：第 3.2 节第 3 条，P0 ③ |
| 5 | 重要 | 源码在三条路径都不能订阅报价；初稿说 Live 把报价“交给订阅了报价的源码”是错的；要紧的是缓存 | 采纳：报价进缓存（P0 后经 Python 数据客户端），Live 只进缓存（第 3 节） |
| 6 | 重要 | 重复 id 的规则要 `f`、`l`，Nautilus 丢了 | 采纳：实时按 `a` 与 `T`，对账核对与归档一致（第 3 节） |
| 7 | 重要 | 冷启动没有预热；回放开始时是热的 | 采纳：启动也往前读 REST 预热（第 5 节）。审阅者核实了收敛的说法 |
| 8 | 重要 | 重启续接的语义没写；按每分钟最后 id 续接会重送 cut 到分钟末之间的成交；REST 回溯初稿写 2 天、实测 1.5 天 | 采纳：id 进 checkpoint（F2），停机期间的成交照补回 K 线的处理（第 5 节）；统一按 1.5 天 |
| 9 | 次要 | 没算市场目录的体量；每次 Gate B 从月初推断报价 | 采纳：第 6、8 节 |
| 10 | 次要 | Demo 之前缺一个回环精确一致测试，好把设计缺口和网络噪声分开 | 采纳：P2 验收 |
| 11 | 次要 | 价位前视的统计要有上限 | 采纳：第 4.2 节 |

审阅者对“不记成交正文”的结论：成立，WS、REST 与归档是同一事实，按 AGENTS.md 只存一次；前提是第 1 条解决、第 9 条
的体量写明。备选 (a) 只作退路。

逐字段（AGENTS.md：消费者、独立事实、为何已有数据表达不了）：

- **F1（初稿的每分钟 `trade_ids` 行）**：加，但缩小。到达时刻是归档没有的独立事实，消费者是迟到归因；照
  `late_aggregate` 的先例只在迟到过阈值时写；恢复用的 id 应该在 checkpoint 的 cut 里，分钟末的行是错的来源。→ 本文
  改为 `late_trade` 行（F1）加 checkpoint 键（F2）。
- **F2（初稿的 `trade_gap` 行）**：并入 F1。补齐的缺口让成交迟到，缩小后的 F1 已经记下；补不到的缺口只在停机超过
  约 1.5 天时出现，重放跨不过去，应当是恢复时的拒绝（停止，不加字段）。→ 去掉，改为 `TRADES_UNRECOVERABLE`。
- **F3（`config.execution` 取值 `paper-quotes`）**：加。启动时的选择推不出来，`config` 存了 `candidate`，没存跟随的
  那次回放，候选以后可以再回放；同时去掉写死的 `--execution bars`（`paper/runs.py` 约 405、528 行，`replay/rerun.py`
  约 232 行）。
- **F4（`trade_ticks` 布尔）**：不加。`--trade-ticks` 要求报价环境（`engine/run.py` 约 802 行），报价撮合的运行反正订阅
  全部合约的 aggTrades；报价撮合时一律供应成交，没订阅的源码看不到任何东西。单独的布尔还允许“K 线撮合加成交”这种
  无效组合。→ 去掉。

F2（checkpoint 的 `trade_ids`）是按审阅新提的形状，另一个独立子代理单独审过（2026-12-13，只读）：**加**。
消费者真实（恢复续接，P2 回环“重启续接”测试锁住）；记的是进程交出到哪一笔，归档和 REST 事后给不回；已有数据表达
不了（理由见第 4.2 节 F2 行，审阅者探测 rc7 默认 `save_market_data=False`）。它改了三处，都已采纳：放在记录器状态
`value["recorder"]`，不放 `current.json`（那里只放哈希）；记“交出”的不是“收到”的；存 `[a, T]` 而不只 `a`，因为
重复 id 时只有 id 分不清哪一次已交出；报价预热从这个 id 往前读。批准后在 `stored-fields.zh.md`“Paper 库与 Paper
日志”加一行。

## 11. 要所有者定的事

第 0.1 节的三项已定。剩下：

1. 强平（第 3.1 节）：没有原生办法。是否批准发附录 A 的 Nautilus issue；在上游实现之前报价撮合的 Paper 一律拒绝。

## 附录 A：Nautilus issue 草稿（未发，发帖要所有者批准）

**Title:** Sandbox execution client: support native liquidation (`liquidation_enabled`) like the backtest venue

**Body:**

> In 2.0.0rc10 `SandboxExecutionClientConfig` gained `margin_model` (thanks, de0bc362e). Liquidation is still only
> in the backtest `SimulatedExchange::process_liquidations` (gated by `liquidation_enabled`). The sandbox builds an
> `OrderMatchingEngine` per instrument and never runs that path, so a paper/sandbox margin account can drop below
> maintenance margin without being liquidated, while a backtest with the same config liquidates.
>
> We use the sandbox for paper trading against Binance USD-M futures and want paper and backtest to agree on the
> same orders. Request: a `liquidation_enabled` option on `SandboxExecutionClientConfig` that runs the same
> liquidation logic as the backtest venue on each quote/trade/bar processed by the sandbox. Is this something
> you would accept, and would you prefer it shared with `SimulatedExchange` rather than duplicated?
