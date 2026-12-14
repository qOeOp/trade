# 三条路径都用交易所自己的 K 线

状态：已实施（0.7.0：第 2 步 #5094、第 3 步 #5099、第 4、5 步 #5100（`BUILD_DELAY_US` 已删）、第 6 步 #5101，见 CHANGELOG 0.7.0，2026-12-14 核对）。

2026-12-08 设计。第 2 到第 6 步已随 0.7.0（2026-12-08）发布（CHANGELOG.md 0.7.0 节）；本文是当时的设计记录，之后的改动不回写这里。

## 0. 用户的决定

2026-12-08，用户在 #5036 之后：

1. 「直接做法2」：回放也用 Binance 自己的高周期 K 线，存进市场目录。Paper 和 Live 以 EXTERNAL bar 订阅同样的周期，
   三条路径看到的都是交易所的 bar。Binance 没有的周期，继续从 1 分钟 bar 做原生 INTERNAL 聚合。
2. 「同意」：市场目录的规则「设计上统一 能重算的东西一律不存」改述为：存外部来源给出的原始数据，形态与 Paper、Live
   收到的一致；不存我们自己代码算出的东西（回执、版本、指纹、哈希、报告、聚合、缓存）。账本的“同一事实只存一次，
   不存已存数据能推出的值”是另一条规则，不变。
3. 照字面读，第 2 条排除了市场目录今天存的推断报价和合约名单。用户否决了列例外清单（例外清单记的是过去的结果，
   不是判断的办法，也难维护），批准（「可以」）按三问决定：
   1. 外部来源给出的原始数据（Binance 的 K 线、资金费、aggTrades）→ 存，照 Paper、Live 收到的形态。
   2. 回放或运行读的、我们自己代码算出的输入 → 默认用时现算。只有每次现算明显比存着贵时才存，那时它是缓存：
      同样的代码能从第 1 类数据重新生成，不手改。
   3. 只用来证明、描述或报告的东西（回执、版本、指纹、哈希、报告）→ 一律不存。

4. 2026-12-08，对第 12 节的七个开放问题：「按建议来」；对问题 3（导入哪些周期）：「可以」；对 INTERNAL 和构建延迟：
   「5s那个设定也不再需要相关设施了」。由此定下（第 12 节逐条）：
   - 现在删掉 INTERNAL 路径，连同 `BUILD_DELAY_US` 和它的全部设施；某个策略要 Binance 没有的周期时再加回。3 天、
     1 周、1 月等策略需要时再放开。
   - 删掉推出与交易所的对照报告；导入时一个月的价格不同就拒绝那个月，成交量不比。
   - 事先导入 15 分钟及以上的全部 Binance 周期（15m、30m、1h、2h、4h、6h、8h、12h、1d，约 2.5 GB），3m、5m 按需导入。
     策略声明了市场没有的周期，导出拒绝 `KLINE_INTERVAL_NOT_HELD`，它的 `next_actions` 给出确切的导入命令；回放从不
     自己导入。一个周期导入后，`market follow` 让它保持最新。
   - 破坏性的订阅一步随新的 0.7.0 版本线和新账本发；时间和标签由用户定。第 2、3 步（以及不依赖第 4 步的第 5、6 步）
     先合进 main；第 4 步单独一个 PR，等协调会话的话再合，与 0.7.0 一起落地。
   - 分钟来源的优先级（#5091）由另一个会话处理。
   - 桶边界上的次序以回放为准：Paper 和 Live 扣下其他事件，等 bar 到了再放。
   - 导出回执不加新的计数（第 9 节方案 a）。

### 0.1 按三问看市场目录今天存的东西

| 存的东西 | 类 | 结论 |
|---|---|---|
| `bar`（1 分钟 LAST、MARK）、`funding`、`agg_trade`、`metrics` | 1 | 存 |
| `instrument` 里 exchangeInfo 的条款和 `classification` | 1 | 存。`classification` 是 exchangeInfo 原样的 `contract_type`、`quote_asset`、`underlying_type`、`underlying_sub_types`（`market/store.py` `listed_terms`），不是算出来的 |
| `quote`（从 aggTrades 推断的买一卖一）、`universe_month`（按名单规则算的成员） | 2 | 缓存：每次现算太贵（quote 目录 3.1 GB，从 aggTrades 逐笔推；名单要读 30 天的分钟） |
| `instrument` 里 `inferred` 的步长（已下架、exchangeInfo 没有的合约） | 2 | 现算便宜，改为导出时现算（下面） |
| 从分钟推出的日线 | 2 | 便宜，今天就不存；也不能顶替交易所的第 1 类 K 线（本文） |
| 导入时“推出的与交易所日线”的对照报告 | 3 | 今天就不存；本文建议连计算也删掉（4.5） |

推断步长的实测（2026-12-08，只读活跃市场目录）：979 行条款里 30 行是 `inferred`。用产品同样的规则（交易用到的最多
小数位）从该合约**第一个已存月**的 LAST 分钟现算，30 行全部与存的相同；改从全部月份算，有 2 个不同（AERGOUSDT
0.0001 → 0.00001，ANCUSDT 0.001 → 0.0001：合约后来改过最小价位）。所以现算必须只读第一个月，与导入时一致。代价：
30 个合约全部扫一遍 84 个 bar 月文件共 16.8 s；导出只需要它导出的合约，每个合约读一个月文件，导出今天本来就读
这些文件（`history.contract_history`）。结论：便宜，改为导出时现算，`instrument` 只存 exchangeInfo 给的行。
这是一个单独的 PR（第 11 节），与 K 线无关。

## 1. 为什么改

今天日线是 `1-DAY-LAST-INTERNAL@1-MINUTE-EXTERNAL`：

- Binance 一个桶的最后一根 1 分钟 K 线可能在桶结束后才到（2026-11-11 Paper 试运行里晚了 174 ms，被丢掉），所以 Paper 和
  Live 的原生聚合等 `BUILD_DELAY_US` = 5 s（`engine/history.py`）。
- Nautilus rc7 的 `TimeBarAggregator::build_bar` 用定时器事件的时间做 `ts_event`，定时器在桶结束 + 延迟时触发，所以延迟被
  写进了 bar 的时间戳（#5083 引用 `crates/data/src/aggregation.rs`）。#4836 起回放也带这 5 s。
- 结果：每个按 `ts_event` 取日的策略都要减掉这个延迟。`(bar.ts_event - 1) // DAY_NS` 把日线记到了下一天，Paper @20
  在一次调仓后空仓（#5036）；#4836 以前研究出的 24 个候选全用这个写法（#5080）；把常量写进技能和策略源码，常量一改
  所有策略静默错一天（#5083）。根上的 Nautilus 时间戳修复另行排队向上游提。
- 回放和 Paper 的暖机历史今天就不同源：回放的日线历史由导出从 1 分钟推出（`market.series.derive_bars`），其他周期
  从窗口内的分钟推出（`engine.warmup.derive`，历史因此从 `--start` 才开始）；Paper 和 Live 的暖机历史直接读 Binance
  的 REST K 线（`engine/klines.py`）。

交易所的 K 线由交易所在桶结束时收盘，Nautilus 的 Binance 适配器把它作为 EXTERNAL bar 交出，时间戳是 K 线的收盘
时间，没有聚合定时器，也就没有构建延迟。

## 2. 证据：推出的日线与交易所日线

`market/README.md` 说推出的日线导入时与交易所日线核对，只报告。这些报告不存（导入结果里的 `derived_findings`），
文档、issue、PR 里都没有找到记录，所以重跑了一次（2026-12-08，只读；脚本和原始结果在会话的临时目录）。

做法：取 data.binance.vision 的 1 分钟月归档和 1 天月归档，用产品自己的 `store.bar_rows`、`series.derive_bars`、
`series.check_derived` 比，价格按 8 位、成交量按 4 位比，等于逐个比原始小数。

| 合约 | 月份 | 特点 |
|---|---|---|
| BTCUSDT、ETHUSDT | 2020-01..2025-12 | |
| SOLUSDT | 2021-01..2025-12 | |
| BTCDOMUSDT | 2021-06..2025-12 | 不活跃：10.8 万个无成交分钟；2021-06-21 只有 1229 分钟 |
| DEFIUSDT | 2024 | 2 万个无成交分钟 |
| WIFUSDT | 2024 | 2024-01-18 上市，首日 585 分钟 |

结果，共 8575 天：

- **开高低收：0 处不同。** 缺分钟、无成交分钟、上市首日都一样；没有一边有、一边没有的日子。
- **成交量：51 处不同**（BTC 14、ETH 16、SOL 14、BTCDOM 7、DEFI 和 WIF 0）。不同的日子在各合约大多相同：2021-01-12、
  2021-05-15、2022-06-18/22/23/24、2022-07-04/16、2022-08-19/21、2023-08-16、2023-11-10/14、2025-01-14/29，是交易所
  那边的数据事故。
- 1 天归档每行的收盘时间都是开盘 + 86 400 000 − 1 ms。
- 不同的日子大多是同一批日子，但不全是（ETH 另有 2021-02-22、2021-05-06）。
- 活跃市场目录（`market bars --timeframe 1d`，市场日 2026-12-06）给出的值与这里推出的逐个相同。

成交量的几个例子（BTCUSDT，单位 BTC）：

| 日 | 1 分钟月归档（推出；即市场目录） | 1 分钟日归档 | 1 小时归档求和 | 1 天归档 = REST 1d | REST 1m 求和 |
|---|---|---|---|---|---|
| 2023-11-10 | 263429.955 | 299373.892 | 299373.892 | 299373.892 | 299160.967 |
| 2023-08-16 | 280543.089 | 280543.089 | 280542.952 | 272023.138 | 280543.089 |
| 2025-01-29 | 168870.635 | 168870.635 | 169989.952 | 169989.952 | 169989.952 |
| 2022-06-18 | 1268424.265 | – | 1268591.388 | 1268591.388 | 1268424.265 |

- 2023-11-10：1 分钟月归档 15:00 和 16:00 两小时的量错了（1351.570、1965.131，1 小时归档和 1 分钟日归档是
  13404.865、25855.773）。导入优先月归档，所以市场目录今天存的是错的值。
- 2023-08-16：交易所自己的 1 天 K 线（归档和 REST 一致）比它自己的 1 小时、1 分钟求和少 8520 BTC。

结论：

1. 价格上，推出的日线就是交易所的日线；改用交易所日线不改变任何价格。
2. 成交量在交易所的几次事故日不同，而且交易所各来源之间也不同。存交易所日线不是换来“更对”的量，而是换来
   Paper 和 Live 收到的同一个量：REST 1d 与 1 天归档相同，Paper 和 Live 的 EXTERNAL 日线来自同一个 K 线服务。
3. 1 分钟月归档自己也会错（2023-11-10）。这是另一个问题：分钟的来源优先级，见 #5091，不在本文范围。
4. 所以这次修改的理由是时间戳和同源，不是价格差异。

## 3. 证据：Nautilus rc7 的 Binance 适配器

源码取 Nautilus 标签 `v2.0.0rc7`（`uv.lock` 的版本），下面的路径在 `crates/adapters/binance/src` 下，另注明的除外。
探针（2026-12-08 04:45–05:05 UTC，公开数据，无凭证，无订单）：R 是直连 `fstream.binance.com/market/stream` 的 BTCUSDT
1m、5m、15m、1h K 线（收到 1m 收盘 21 次，5m 3 次，15m、1h 各 1 次）；N 是只带 Binance USD-M 行情客户端（LIVE，没有
执行客户端、没有 API key）的 `LiveNode` 加一个 actor，跑了约 18 分钟。

| 问题 | 看到的 | 依据 |
|---|---|---|
| 接受哪些 EXTERNAL 周期 | 分钟 1、3、5、15、30；小时 1、2、4、6、8、12；天 1、3；周 1；月 1。其余拒绝；`60-MINUTE`、`24-HOUR` 在解析 BarType 时就被拒 | `futures/data.rs:1726-1750` → `common/parse.rs:1535-1578`；N |
| MARK 的 K 线 | 不支持：适配器不订 `markPriceKline`，解析时一律重建为 LAST/EXTERNAL；`1-MINUTE-MARK-EXTERNAL` 订阅被接受却不来 bar，历史请求失败 | `parse_data.rs:487-488`、`data.rs:2733`；N |
| WebSocket bar 的时间戳 | `ts_event` = K 线收盘时间 T（开盘 + 周期 − 1 ms，`…59.999`），不是 T + 1 ms；`ts_init` = 本机收到时刻 | `parse_data.rs:506`；N：`ts_init − ts_event` 18–286 ms，有一次 −5.5 ms（本机时钟慢） |
| REST bar 的时间戳 | `ts_event` = `ts_init` = T | `futures/http/client.rs:3382, 3634`；N |
| 有没有 `bars_timestamp_on_close` 一类的设置 | 没有。`BinanceDataClientConfig` 的字段里没有时间戳开关；`time_bars_timestamp_on_close`、`time_bars_build_delay` 是数据引擎的，只作用于 INTERNAL 聚合 | rc7 配置自省；`docs/concepts/data/index.md:395, 399` |
| 何时交出最后一根 | 只有收盘的 K 线（`x: true`）变成 bar，未收盘的丢弃。Binance 发出时刻 E 比收盘晚 6–408 ms；整点那一刻 5m、15m、1h 的收盘与 1m 的收盘 E 相同（E − T = 6 ms）。之后同一根 K 线再没有消息（没有修订） | `parse_data.rs:479`、`data.rs:803`；R |
| 部分 bar | 没有。每根 bar 在 `ts_init` 后约 0.2 ms 到 `on_bar` | N |
| 历史请求 | `request_bars` 要求 EXTERNAL、LAST、按时间聚合，调用一次 `/fapi/v1/klines`，不分页（默认 500，最多 1500），去掉还没收盘的那根，所以 `limit = N` 给 N − 1 根 | `data.rs:2716-2767`、`futures/http/client.rs:3339-3396`；N：从 2000 天前请求日线，正好 500 根 |
| 中途订阅 | 04:47 订 `1-DAY`，运行期间什么也没来；13:00 订的策略要到 00:00 收盘才拿到一根 `23:59:59.999` 的日线 | N；源码 |
| 同一收盘的重复 bar | `validate_bar_sequence` 只丢时间戳严格更早的 bar，同一时间戳的修订会再发一次 | `crates/data/src/engine/dispatch.rs:471-496` |
| INTERNAL 聚合的时间戳 | 定时器在开盘 + `bar_build_delay` 起算，`build_bar` 的 `ts_init` = 定时器时刻，`timestamp_on_close` 时 `ts_event` 也是，所以 INTERNAL bar 戳在边界 + 延迟（#5083 说的问题） | `crates/data/src/aggregation.rs:1649-1650, 1741-1744` |

Nautilus 的 bar 执行文档（`docs/concepts/backtesting/bar-execution.md:10-21`，与 nautilustrader.io 相同）：`ts_init` 要
表示区间的收盘；按收盘戳的 bar，`ts_init` 等于 `ts_event`。

结论：交易所的 K 线在 Paper 和 Live 里戳在 T，回放导出也戳在 T（`ts_event` = `ts_init` = T），三条路径同一根 K 线的
`ts_event` 相同，没有构建延迟可以减。日线的日子就是 `ts_event // DAY_NS`。

## 4. 市场目录

### 4.1 导入哪些周期

WARMUP 今天允许的周期（`engine/warmup.py` `PERIODS`）是 1、3、5、15、30 分钟，1、2、4、6、8、12 小时，1 天，全是 Binance
发布的 K 线周期（`engine/klines.py` `INTERVALS`）。策略声明的周期之外不导出也不订阅。

data.binance.vision 的 USD-M `klines` 有 1m 3m 5m 15m 30m 1h 2h 4h 6h 8h 12h 1d 3d 1w 1mo，月归档和日归档都有；
`/fapi/v1/klines` 接受同样 15 个周期，`limit` 最大 1500，最后一行总是还没收盘的那根。前一天 D 的 1 天日归档在 D+1 的
08:08–13:20 UTC 出现，与同一天的 1 分钟日归档时间戳相同，所以不会让市场日更晚。

大小（实测）：

- 活跃市场目录 84 GB，其中 `bar/` 24 GB（1 分钟 LAST 和 MARK）。
- BTCUSDT 2024 年 LAST 按 `bar` 的写法（zstd 3，每月一个文件）：1 分钟 15.76 MB，1 小时 324 KB（1 分钟的 2.1%），
  1 天 43.6 KB（主要是文件开销）。
- 按 550 个合约、2020-01..2026-11 抽样 10 个合约放大，ZIP 大小（LAST）：1m 19.8 GB，5m 4.4 GB，15m 1.6 GB，1h 0.43 GB，
  4h 0.12 GB，1d 约 20 MB。样本平均上市 24.5 个月，总数随这个假设变。

按周期占 1 分钟的比例估 `kline` 表（LAST 约占 `bar/` 的六成，约 15 GB；比例按行数加上 1 小时实测的文件开销算，3m、30m、2h、6h、8h、12h 没有单独实测）：

| 导入的周期 | 占 1 分钟 LAST | 约 |
|---|---|---|
| 全部 11 个（3m..1d） | 约 0.72 | 约 11 GB |
| 15m 及以上 | 约 0.17 | 约 2.5 GB |
| 1h 及以上 | 0.04 | 0.6 GB |
| 只 1d | < 0.001 | < 70 MB |

定下的做法（第 12 节问题 3 的回答）：15m 及以上的 9 个周期（15m、30m、1h、2h、4h、6h、8h、12h、1d）预先导入，
`market follow` 不用配置就保持它们最新；3m、5m 按需用 `market import-klines` 导入，一旦目录里有了，`market follow`
也保持它最新。策略声明了市场没有的周期，导出拒绝（`KLINE_INTERVAL_NOT_HELD`，`next_actions` 写出要跑的
`market import-klines` 命令），不退回推导，回放也不自己导入。

### 4.2 来源

- 已结束的月：`https://data.binance.vision/data/futures/um/monthly/klines/<SYM>/<interval>/<SYM>-<interval>-<YYYY-MM>.zip`
  及其 `.CHECKSUM`，与 1 分钟相同的取法（`market/sources.py`）。
- 没有月归档的日子：`.../daily/klines/<SYM>/<interval>/<SYM>-<interval>-<YYYY-MM-DD>.zip`。
- 归档里没有的：`GET /fapi/v1/klines?symbol=&interval=&startTime=&endTime=`，只取已收盘的 K 线（收盘时间早于
  请求时刻）。用法与 1 分钟相同：`market follow` 等最后一个已收盘日的归档出来再导；REST 只补归档始终没有的，以及
  `paper compare --preliminary` 的临时目录。
- 只存 LAST。MARK 的高周期 K 线没有消费者：合约只允许 LAST 聚合（`engine/strategy.py`），MARK 只以 1 分钟更新进回放。

### 4.3 文件

新表 `kline`，每个合约每月一个文件，装这个合约这个月导入过的全部周期，与 `bar` 同一套写法（排序、主键严格递增、
固定写入参数、逐批行规则）：

```
kline/<YYYY-MM>/<symbol>.parquet    symbol, interval, ts_open, open, high, low, close, volume
```

按合约分文件（与 `metrics`、`quote` 相同），一个合约的拒绝只挡它自己的这个月，补一个周期也只重写一个合约的文件。

- 主键 `(symbol, interval, ts_open)`，`interval` 是 Binance 的周期名（`5m`、`1h`、`1d`），整数比例与 `bar` 相同
  （`series.PRICE_SCALE`、`VOLUME_SCALE`）。K 线按开盘时间归到它开盘的那个月。
- 不放进 `bar`：`bar` 是导出最重的读，按 `(symbol, price_type, ts_open)` 排；加一列会让每次 1 分钟读都过滤周期，
  而高周期的行数只有它的零头。
- 行规则：与 `bar` 的 LAST 行相同（`low > 0`、`low <= open, close <= high`、`volume >= 0`），加 `ts_open` 在该周期的
  网格上（UTC 对齐）、`interval` 属于导入的周期。
- 这是市场文件的列，不是账本字段（第 9 节）。

### 4.4 跟进与回填

- 独立的命令 `market import-klines --month YYYY-MM --intervals ... [--symbols ...]`：每个合约导入到它已存的 1 分钟
  为止（一根 K 线只有它的分钟都已存、收盘以后才导入），所以 K 线的市场日就是分钟的市场日，不另设规则。`market
  import` 不变。
- 已有某个周期的月再导入时，只加在已存的之后；已存的须与来源重读逐行相同（MONTH_EXISTS），与 1 分钟相同。
- `market follow` 每轮在 bar 之后、metrics 之前多一步：每个 bar 月、每个合约，导入到期的周期（预先导入的 9 个，加上
  目录里任何地方已有的周期）。会重复出现的拒绝（来源冲突、已存的被来源推翻）跳过这个合约的这个月，直到进程重启。
- 两个来源的同一根 K 线须每个字段相同（`SOURCE_CONFLICT`），与 1 分钟的拼接规则相同。
- 高于 1 天的周期（3d、1w、1M）只在策略需要时再开。
- 回填一个周期的实测（2026-12-08，本机，单进程，1h，活跃市场只读、不写，归档下载到空缓存）：按导入的步骤（读已存
  分钟、拼接来源含下载、行转换、价格检验）计时 3 个月：2020-06 30 个合约 4.3 s，2023-06 192 个 22.5 s，2026-10
  653 个 90.2 s，合计每个合约月约 0.13 s（下载拼接约 65%，读分钟约 35%，检验约 1%），全部价格检验通过。按 23,203 个
  合约月放大，一个周期约 52 分钟，另加写文件。9 个周期一次导入时分钟只读一次，按同样比例估约 4–5 小时。

### 4.5 数据检验

- 推出的与交易所的对照（`_derived_findings`）删掉（第 12 节问题 2 的回答）：报告不存，没有消费者。
- 改为导入时检验：一根 K 线的桶里分钟齐全时，开高低收须等于这些已存分钟推出的值（`series.derive_bars`），不同就
  拒绝这个合约的这个月（`SOURCE_CONFLICT`）。桶里缺分钟的 K 线照存，计数（`unchecked`）。成交量不比，因为交易所
  自己就不一致。
- 缺的 K 线（交易所某个周期没有某根）照 1 分钟的方式报出，不补。
- 覆盖按“有没有 1 分钟 K 线”判断，不按有没有成交：暂停交易时交易所照样发成交量为 0 的 K 线，不能当成错。
- 实测（2026-12-08）：BTCUSDT 的 2023-11（≤ 4h 的周期）和 2025-01（4h，开盘 2025-01-14 12:00）被拒，已存分钟与
  交易所的 K 线价格不同：2023-11 是月归档与日归档的分钟不同（#5091），2025-01 是两种归档都存了占位分钟（零成交量、
  价格平），而 REST 和交易所的 K 线有成交（#5096）。`market follow` 只跳过冲突的那个周期，同月的别的周期照导入。一个周期
  缺了中间的月，回放的暖机历史要相邻，T 就推到缺口之后，不拒绝，与缺分钟相同。

## 5. 回放的导出

- 每个合约（每个分片）导出策略 WARMUP 声明的每个周期的 `{iid}-{P}-LAST-EXTERNAL` bar，来自 `kline` 表，用今天的
  `market.write_bars`：`ts_event` = `ts_init` = 收盘时间（开盘 + 周期 − 1 ms）。1 分钟 bar 今天也是这样戳的
  （`market/export.py` `write_bars`），Paper 和 Live 收到的 1 分钟 EXTERNAL bar 也是（第 3 节），所以三条路径对同一根
  K 线给同一个时间戳。Nautilus 的 bar 执行文档要求 bar 按收盘时间戳（第 3 节引用）。
- 导出范围：窗口内收盘的 K 线流入回放（今天日线只作历史，`engine/run.py` 的 `_files` 跳过它），窗口前的作为声明的
  暖机历史，从合约（分片）第一根 K 线起。一根跨分片边界（暂停、下架）的 K 线不导出：分片只含完全在它里面的数据，
  与 1 分钟相同。
- **同一时刻的次序（要定规则，不能只说“别依赖”）**：一个桶最后一分钟的 1 分钟 bar 和这个桶的高周期 bar 收盘时间
  都是 T。Paper 和 Live 里两者的 E 相同（第 3 节），是两条不同的流消息，到达的先后不定（探针里相差约 0.03 ms）。
  这会影响成交：Sandbox 的盘口跟着 1 分钟 bar 走，日线若先到，策略据它下的单撮合在上一分钟的状态上，而回放总在
  最后一分钟收盘价上撮合。今天的 5 s 延迟把这个问题盖住了。回放也没有固定的次序：`engine/run.py:557-562` 的流只给
  1 分钟 bar 类型编了号（别的 bar 类型会 KeyError），所有 bar 共用 `STREAM_TYPES.index("Bar")` 一个位置。
  规则：**同一合约、同一 T，先 1 分钟，后高周期（周期短的在前）**。回放在流里给每个 bar 类型一个固定次序；Paper 和
  Live 先扣下高周期 bar，等同一合约、同一 T 的 1 分钟 bar 处理完再放（已有的 `_hold` 和放行机制）。两边都要有测试。
  1 分钟 bar 没来（缺分钟），在 Paper 和 Live 里等多久再放，实现时定，并记进 journal。
- **桶边界上的资金费、metrics 和定时器**：回放里新的 bar 戳在边界前 1 ms，所以先于 00:00、08:00、16:00 的资金费更新、
  边界上到期的 metrics 行（`METRICS_VISIBLE_NS`，`engine/run.py:530`）和整分钟定时器。Paper 和 Live 里 bar 在边界后
  6–408 ms 才到，这三样反而在前。今天三条路径都是“行或定时器先，bar 在 +5 s 后”（`engine/paper_session.py:36-38, 416`，
  技能 `strategy-authoring.md:100-102`），所以是一致的；改了以后不一致。规则：**以回放为准，bar 在前**。T 是收盘的
  一刻，交易所在 T 已有这根 K 线；Paper 和 Live 里，边界上的资金费、metrics 和定时器回调等这个 bar 放行之后再交给
  策略。这与 1 分钟 bar 和定时器今天的关系（回放里 bar 在前，Paper 里定时器在前，技能写明了）不同：要么都按回放
  统一，要么照旧写进技能让策略自己处理。这是开放问题 6。`paper_session.backfill` 里“行先于 bar”的次序随规则改。
- 暖机：声明 n 根 P 的历史，回放请求 `{iid}-{P}-LAST-EXTERNAL` 的 [floor(T, P) − nP, floor(T, P) − 1 ms]，与今天的
  请求形式相同，只是所有周期都来自导出，不再从窗口分钟推出。`engine.warmup.derive` 和 `run.history_stamps` 里的
  推导删掉，历史不再从 `--start` 才开始。这会让 `warmup.first_start` 更早满足，实例的开始时刻 T 也就变了，所以这一步
  不是保行为的（第 11 节）。
- 导出缓存的键（`market/export.py:714-715`）今天不含周期，登记那边（`registration/seams.py:123`）也不传周期。实现时
  定为一律导出市场里有的全部周期：导出在宿主上、在读策略之前运行，不知道 WARMUP。缓存键已含 `kline` 文件的大小和
  修改时间（`files_read`），导入一个周期后不会用到旧的导出。声明了市场没有的周期，由回放（`run.history_stamps`）
  拒绝 `KLINE_INTERVAL_NOT_HELD`，消息写出从哪个月到哪个月要跑的 `market import-klines` 命令；只在本次回放没有一个
  合约有这个周期的 K 线时拒绝。单个合约分片没有（上市或恢复交易不到一个周期），照旧给一条限制，不拒绝整次回放。
  升级后市场里还没有 K 线，要等 `market follow` 把预备的周期按月从旧到新补完（全市场约 4–5 小时），其间 IDE 的
  日线图和声明这些周期的回放都拒绝。
- 策略怎样声明：不变，仍是 `WARMUP = {period: bars}`。改的是它能订阅的类型：`{iid}-{P}-LAST-EXTERNAL`（P 为
  WARMUP 的键、Binance 的周期）。`engine/strategy.py` 的 `contract_bar_type` 接受它，不再接受同周期的
  `-LAST-INTERNAL@1-MINUTE-EXTERNAL`（`SUBSCRIPTION_OUTSIDE_CONTRACT`）。历史和实时同一个 bar 类型，技能里“按
  instrument 和 spec 分路由，两种类型都别丢”的说法也就不需要了。
- 中途开始：对 EXTERNAL 周期，不再有“当前桶的暖机”（今天第 2 步给聚合器喂 [floor(T, P), T) 的分钟）。T 之后第一根
  P 的 bar 是交易所的整根，包含 T 之前的分钟；T 不再需要等桶的开头落在导出的第一分钟之后。

## 6. Paper 和 Live

- **订阅**：策略订阅 `{iid}-{P}-LAST-EXTERNAL`，Paper 和 Live 把它交给 Nautilus 的 Binance 行情客户端（第 3 节：
  适配器支持 WARMUP 允许的全部周期）。不再给数据引擎设 `time_bars_build_delay`（`engine/realtime.py`），除非保留
  INTERNAL（开放问题 1）。一个连接最多 200 个流、订阅间隔 300 ms（`engine/README.md`）：每个合约每个周期多一个流，
  池子的订阅时间按流数增加，暖机的预订阅顺序（`warmup_venue.WarmupActor.prime`）要把这些流算进去。
- **重复的 bar**：适配器对同一收盘的修订会再发一次（第 3 节）。Paper 的 `_repeated`（`engine/paper_source.py`）和
  Live 的 `live_connection.bar` 已经按 bar 类型挡住不晚于上一根的 EXTERNAL bar，对新周期同样生效，不用改。
- **迟到**：Paper 和 Live 的旁路连接（`engine/kline_events.py`）今天只记 1 分钟 K 线的 E。它要把订阅的周期也加进去，
  “迟到”照旧按 `ts_init − E` 判断。不再需要按 `bucket_end` 倒推桶（`engine/history.py`）。
- **暖机历史**：不变。Paper 和 Live 今天就用 Binance 的公开 K 线（`engine/klines.py`，自己分页，写进运行的临时
  Catalog 再按原生方式请求），不走适配器的 `request_bars`（那条路不分页、只给 N − 1 根）。变的只是回放这边，改为读
  导出的交易所 K 线（第 5 节），两边从此同源。
- **当前桶的暖机**（今天的第 2 步：用 [floor(T, P), T) 的分钟喂聚合器）对 EXTERNAL 周期删掉。
- **中途开始**：T 是 13:00，策略在 T 之前收到声明的 n 根历史日线（最后一根是前一天的），下一根日线在 00:00 收盘时
  到，是交易所的整天。Paper @20 那种情况（#5036）就不会出现：没有部分 bar，也没有 5 s 偏移，`ts_event // DAY_NS`
  就是它的日子。回放在同一个 T 开始时，送的是同一根（窗口里收盘的导出 K 线）。
- **次序**：第 5 节的两条规则在 Paper 和 Live 里靠扣下再放行实现（高周期 bar 等同一 T 的 1 分钟 bar；边界上的资金费、
  metrics、定时器等 bar）。
- **检查点等待留下**：`engine/paper_session.py:524-544` 的 `due` 在一个桶已结束、它的 bar 还没到策略时不切检查点。
  EXTERNAL bar 也在桶结束后才到（最多 408 ms，断线重连后更久），没有这个等待，切点会越过桶的结束，之后从切点起的
  REST 回补就漏掉那根 bar。所以 `due` 留下，改按 K 线的收盘时间判断；只删掉构建延迟的算术（`bucket_end`、`crossed`
  里平移一分钟的部分、`submitted`）。
- **恢复**：一次恢复跨过某个周期的收盘时，今天由原生聚合器重建这些桶再交给策略（`paper_session.Session.backfill`）。
  EXTERNAL 周期改为与分钟一样：从 REST 读漏掉的已收盘 K 线，按时间交给 `on_bar`。读要等到 T + 15 s 以后
  （`engine/README.md`：刚收盘的 K 线到那时才定），与暖机同一个等待。
- **对比**：`paper compare --preliminary` 在归档出来以前用 REST 建临时市场目录，K 线也同样从 REST 取。

## 7. 一致性怎样证明

- **配对原生回放**（`engine/README.md` Paired acceptance）不适用于整体：这是改变行为的修改，参考和候选会不同。
  它适用于两处：(a) 只加 `kline` 表（第 11 节第 2 步），同一个策略在前后版本上的配对回放必须相同；(b) 只用 1 分钟、
  不声明历史的策略，在第 3、4 步前后必须相同。第 3 步对声明了历史的策略会变（T 和历史的数值），配对回放用来逐项
  列出这些差异，不是用来证明相同。
- **行为变化本身**由原生探针证明（`tests/engine/test_nautilus_behaviour.py` 一类）：导出的 EXTERNAL 日线在回放里
  以收盘时间送达、`ts_event` 落在它自己的 UTC 日、窗口中途开始时第一根是交易所的整根；Paper 的同一根来自适配器，
  时间戳相同。
- **次序的测试**：回放和 Paper 各一个测试，同一合约同一 T 的 1 分钟 bar 和日线以两种到达次序进来，策略看到的次序都是
  先分钟后日线，日线上下的单在最后一分钟的价格上撮合；边界上的资金费和定时器在日线之后。
- **Paper 对比**：`paper compare` 用归档回放 Paper 的窗口。Paper 的记录器今天只记 1 分钟 bar 的到达；它要同样记
  订阅的高周期 bar（类型、收盘时间、到达时间，以及收盘价和成交量），对比时与 `kline` 表核对缺失、迟到和数值。
  WebSocket 收盘的那根若与归档不同，只有这样才看得到。这些记在 Paper 的 journal（执行记录），不进账本。
- **Live 对比**（`live compare`、每日对账 `live/daily.py`）同 Paper。
- Demo 试运行可以在 Binance Demo 上跑一次带日线订阅的源码看适配器行为，但按 AGENTS.md，Demo 的对比不是 Live 与
  回放一致的证据。

## 8. 删掉什么，留下什么

| 东西 | 去留 |
|---|---|
| 订阅 `{iid}-{P}-LAST-INTERNAL@1-MINUTE-EXTERNAL`（`engine/strategy.py` `AGGREGATED_BARS`） | Binance 有的周期一律删。今天允许的周期（`warmup.PERIODS`）全是 Binance 的，所以删完后 INTERNAL 没有使用者。见开放问题 1 |
| `BUILD_DELAY_US` 与 `time_bars_build_delay`（`engine/history.py`、`engine/realtime.py`、`engine/run.py`） | 没有 INTERNAL 周期就删；保留 INTERNAL 就只给那些周期用 |
| `history.bucket_end`、`aligned_step`，Paper 的 `bucket_end`、`crossed` 里的构建延迟平移、`submitted`（`engine/paper_session.py`），聚合器的回补 `backfill` | 删，改为第 6 节的 REST 回补。**检查点等待 `due` 留下**，改按 K 线收盘判断 |
| 暖机第 2 步“当前桶”（`history.requests` 的 `warm`），`warmup.first_start` 里“桶的开头在导出之内”的条件 | 对 EXTERNAL 周期删 |
| 导出推出的日线（`market/export.py` 的 `daily`、`history.daily_bars`、`series.derive_bars` 的导出用途），回放从分钟推出的其他周期（`warmup.derive`、`run.history_stamps` 的推导） | 删，改读 `kline` 表 |
| 推出与交易所的对照（`store._derived_findings`、`series.check_derived`、导入结果的 `derived_findings`） | 用户同意后删（4.5，开放问题 2）；要不要换成按合约的拒绝，实测后再定 |
| 回放迭代的检查里跳过 `daily` 的地方（`engine/run.py:855-856`、`engine/load.py:630`） | 随导出的计数一起改 |
| `market bars --timeframe 1d` 和报告的日收益（`market/read.py`） | 改读 `kline` 的 `1d` |
| 技能 `research-round/references/strategy-authoring.md`：“stamped 5 s after the bucket's end … take its bucket from `ts_event - 5 s`”，以及历史和实时两种 bar 类型分路由的说法 | 改为：订阅 `{iid}-{P}-LAST-EXTERNAL`，bar 戳在收盘前 1 ms，它的桶是 `ts_event // P`；历史和实时是同一个类型。按 `.agents/README.md` 改，评测案例 `aggregated-bar-arrives-standard` 随之改 |
| #5083 的写法（`(ts_event - MINUTE_NS) // DAY_NS`，由另一个会话合并） | 对 EXTERNAL bar 也给出正确的日子（T − 1 分钟仍在同一天），所以不是错的，但不再需要。技能随上一行改写时去掉；若保留 INTERNAL，它只留给那些周期。#5083 的“`BUILD_DELAY_US` 到 60 s 就失败”的测试随常量一起去留 |
| 用 `BUILD_DELAY_US` 的测试（`tests/engine/test_warmup.py`、`test_nautilus_behaviour.py`、`test_paper_session.py`、`test_paper.py`、`test_live_gate.py`、`test_live_evidence.py`、`test_stream.py`） | 随代码改：原生行为探针保留并改测 EXTERNAL 周期的戳和送达 |
| `instrument` 的 `inferred` 步长 | 改为导出时从第一个已存月现算（0.1 节），单独一个 PR |

## 9. 存储字段

- **账本：一个要用户授权的存储值。** 导出回执 `export.json` 的 `counts`（今天有 `"daily"`，`market/export.py:609`）
  会进账本：开始包存了 `input_coverage` 的原字节（`ledger/trials.py:171, 197`）。每个周期各一个计数，就是账本里的
  新存储值。做法二选一，由用户定（开放问题 7）：
  (a) 不加新键：删掉 `"daily"`，高周期 bar 不计数（回放迭代的计数检查只核对 1 分钟和其他已有的键）；
  (b) 按周期计数：`counts` 里每个导出的周期一个键（例如 `"kline_1d"`），实现前由独立子代理评审（消费者是回放的
  计数检查），记进 `docs/plans/`，再逐键问用户。
  建议 (a)：计数的消费者只是回放自己的完整性检查，导出的 K 线可以在回放时按收盘时间重新数，不必存。
- 运行、登记、读数都不记周期：策略声明的周期在源码里，源码已经存了。Paper 记录器的 journal 是执行记录，不进账本
  （AGENTS.md），不算存储字段。
- **市场文件（不是账本字段，列出供核对）：** 新表 `kline` 的列 `symbol`、`interval`、`ts_open`、`open`、`high`、
  `low`、`close`、`volume`。都是交易所 K 线归档里原有的值（`interval` 是归档路径里的周期名），符合改述后的规则。

## 10. 破坏性与版本线

- 1.0 之前不兼容旧版本（AGENTS.md）。订阅 `-LAST-INTERNAL@1-MINUTE-EXTERNAL`（Binance 有的周期）的已发布源码在新版本
  上被拒绝（`SUBSCRIPTION_OUTSIDE_CONTRACT`），不迁移、不加别名。已发布的候选不能改，所以新版本要在新研究线上重新
  研究；`changelog.d/` 的条目写明：这些订阅不再被接受，日线时间戳改为收盘时间、没有 5 s 延迟。
- 市场多一张表，不改已有表的规则：同一版本线内可以在现有目录上补导（回填 `kline` 的月份），不需要新的市场目录。
  但是改动订阅的那个版本要开新研究线；是否借此开新的版本线（新账本），是用户的决定（开放问题 4）。
- 正在跑的 Paper 和 Live 运行：升级前空仓停下（已有的发布规则：Live 空闲时才发布）。

## 11. PR 顺序

1. 本文（规则措辞已在 #5090）。
2. 市场：`kline` 表、来源、导入（`market import-klines`）、跟进、按合约的价格检验，删掉推出与交易所的对照报告
   （`market/`）。不改导出和订阅，导出读不到这张表，所以配对回放必须相同。回填一个周期的实测见 4.4 节。
3. 回放导出和暖机历史：导出声明的周期（周期进任务和缓存键），暖机历史改读它们，删掉 `warmup.derive` 和导出推出的
   日线。窗口里的 K 线**还不**进流。这一步**不是**保行为的：历史提早可得，实例的 T 会变，历史的成交量会变（第 2 节）。
   用配对回放逐项列出 T 和历史的差异，解释每一处。回执计数按开放问题 7 的答案做。
   配对回放（2026-12-08，main 1694ed477 对本步，BTCUSDT 和 ETHUSDT，窗口 2025-01-01 到 07-01，交易从 02-01 起，
   WARMUP 1 天 20 根、4 小时 12 根，INTERNAL 订阅；临时市场导入 1d 全部月份、4h 从 2024-12 起）：ETH 的 T 相同
   （02-01），两种历史逐根相同，连成交量也同。BTC 的 T 从 02-01 推到 02-03：临时市场没有 BTC 2025-01 的 4h（价格
   冲突被拒，4.5 节），历史要相邻，所以从 02-01 的 4h 起算；main 从窗口分钟推出，不受影响。两边成交（方向、数量、
   价格、时间）逐笔相同：BTC 第一笔在 02-21。窗口改为 02-01 开始（等于交易开始）再配一次：main 的日线历史本来就从
   窗口前的分钟推出，只有 4h 受窗口限制，所以 main 两个合约的 T 都是 02-03；本步 ETH 的 T 提早到 02-01，历史与第一次
   相同，BTC 仍是 02-03（同上的缺口）。成交仍逐笔相同（提早的两天里没有信号）。
4. 订阅契约，一个 PR 里一起改：`engine/strategy.py` 接受 EXTERNAL 周期、拒绝同周期的 INTERNAL；回放把窗口里的 K 线
   放进流，定好同一时刻的次序；Paper 和 Live 订阅适配器的 K 线，实现扣下再放行、`due` 按收盘判断、REST 回补；
   旁路连接和记录器加上周期；**技能也在这个 PR 改**（否则在这个 PR 和下一个之间，技能教人用一个会被拒绝的订阅）。
   原生探针和次序测试。破坏性，`changelog.d/` 条目。
5. 删除：`BUILD_DELAY_US` 及相关代码（若开放问题 1 定为不留 INTERNAL）、#5083 的测试、不再用的测试。
6. `instrument` 的 `inferred` 步长改为导出时现算（0.1 节），与上面各步无关，可以任何时候做。

每个改产品代码的 PR 开之前，由新的子代理跑 product-doctor 的变更检查（AGENTS.md）。技能改动按 `.agents/README.md`
跑评测。

## 12. 给用户的开放问题（2026-12-08 已答：「按建议来」，问题 3「可以」，见第 0 节第 4 条）

1. **INTERNAL 聚合还留不留？** 决定 1 说 Binance 没有的周期继续用 INTERNAL。但今天允许的周期全是 Binance 的
   （1–30 分钟、1–12 小时、1 天），适配器还支持 3 天、1 周、1 月。所以改完以后没有周期走 INTERNAL，
   `BUILD_DELAY_US`、桶的推算、聚合器回补都只是给没人用的路径留着。建议：现在删掉 INTERNAL 路径，等某个策略真要
   一个 Binance 没有的周期（例如 10 分钟、90 分钟）时再按需加回；要不要同时放开 3 天、1 周、1 月（适配器和归档都有）
   也请定。
2. **删掉推出与交易所的对照报告？** 第 2 节：8575 天价格全同，成交量只在交易所事故日不同。建议删掉报告，换成导入时
   价格不同就拒绝那个月（加一个拒绝，不放松检验）；成交量不比。
3. **导入哪些周期？** 建议按部署配置导入，先只导 1 天（< 70 MB），策略需要时再加。全部 11 个周期约 11 GB，3m、5m
   单独约 8 GB。
4. **第 4 步发哪个版本？** 订阅契约是破坏性的。按 AGENTS.md，旧研究在新账本上重来，所以这一步要开新的版本线
   （1.0 之前是新的 minor 版本），由你启动 release 工作流。市场目录只多一张表，不必换代。要定的只是哪个版本、
   什么时候发。
5. **1 分钟月归档自己有错**（第 2 节 2023-11-10：两个小时的量比日归档和 1 小时归档少一个数量级，市场目录存的是错的）。
   这不在本文范围，已开 #5091 讨论分钟来源的优先级（月归档优先还是日归档优先、不一致时怎么办）。
6. **桶边界上的次序以谁为准？** 第 5 节建议以回放为准：收盘的 bar 先于边界上的资金费、metrics 和定时器，Paper 和
   Live 扣下后者等 bar。另一种是照今天 1 分钟 bar 的做法，不统一，只在技能里写明两边不同。前者多一点 Paper 和
   Live 的代码，换来三条路径的次序相同。
7. **导出回执里高周期 bar 的计数存不存？** 存就是账本里的新存储值，要你逐键授权（第 9 节）。建议不存（方案 a）。
