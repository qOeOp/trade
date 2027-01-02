# 存储字段登记表

状态：现行规范（AGENTS.md 要求新增存储字段先审阅并在 `docs/plans/` 记下决定，本表是登记处，最近一次增补在 #6517，2026-12-27）。

AGENTS.md 要求新增存储字段（账本或记录的列、表或存储值）前先由独立子代理审阅，并在本目录记下决定。本表把 2026-10-18..11-21 的 10 份审阅合成一份：每个经过审阅的字段一行，写它的消费者、它记的独立事实、为什么不能从已存数据推出，以及用户的授权原话。审阅的完整推理、备选做法与实测在各自 PR 和 [合并前的原文](https://github.com/qOeOp/trade/tree/fb37817f4c3d6a26ca472ccae298db239ccfcd81/docs/plans)（`*-field-review*`、`report-storage-fields`、`store-once-review`、`paper-run-storage-decision`、`live-paper-reconciliation-gate-review-20261121`）。

2026-11-21 合并，依据 [0.5.0 计划](https://github.com/qOeOp/trade/blob/74073c2c176f541117345b86e1c69727d074479c/docs/plans/breaking-release-0.5-20261121.zh.md) X3（Claude 决定，用户委托：「需要我定的部份最后也是一样由你决定按推荐做」）。0.5.0 从新一代账本开始，表名按 schema 第 2 代写。

**新增字段加在这里**：独立审阅之后，在对应的节里加一行（字段、位置、消费者、独立事实、为何不能派生、授权原话与日期、PR）；审阅过但决定不存的，加在最后一节。审阅过程写进 PR 正文，不另开文件。

## 研究账本

账本只存回放给不回来的东西；能从下表推出的读数（年化、夏普、计划胜率、利润来源拆分、交易结构等）读时按当前代码算，不存。

| 字段 | 消费者 | 独立事实 | 为何不能派生 | 授权 |
|---|---|---|---|---|
| `run`：状态、无效原因、原生报告语义指纹 | 复现与重封核对、`ledger review`、读取入口 | 封存时的审计发现与原生报告指纹 | 指纹是账本与 `/tmp` 缓存之间唯一的连接；审计发现是封存时的观察 | 2026-10-18 用户同意「一套度量目录、两种报告、其余动态」 |
| `run_reading.report`：资格事实、标记价回撤及区间与主导合约、资金使用峰值与在市时间、锁定保证金峰值、按流动性方向的手续费与成交额、订单漏斗、计划统计是否成立、本运行特有的局限 | `replay report`、`research status`、比较报告 | 封存时从原生报告一次算出的读数 | 要逐分钟敞口、账户状态或订单明细，这些原件不进账本，每次读都重放不现实 | 同上 |
| `run_reading.report` 资金块里的 `participation@1`（每笔市场成交占那一分钟 LAST 成交量的比，及计数） | 研究资金规模（G3）的 Agent 读单运行报告；不进度量目录，不设门槛 | 每笔成交那一分钟的 K 线成交量（引擎写 `fill_volumes.csv`，只记哈希，纳入指纹） | 账本不存成交，只能复现后再算；每读一次都要重放 | 2026-10-31 用户同意加字段，按审阅的 (a) 做（记录里没有原话） |
| `run_reading.report` 回撤块里的 `years`（每个开发年的标记价最大回撤及其峰、谷时刻；年按交易起点的周年切，末尾不满一年的算一段，峰值跨年延续；一年及以内的窗口为 null） | `replay report` 的 `dev_years` 逐年读数，Agent 按用户的回撤目标逐年看 | 每年内逐 K 线收盘标记价权益离延续峰值的最大跌幅 | 要逐 K 线的标记价权益路径，原件不进账本；`run_return` 只给日收盘权益，算出的是日收盘回撤，是另一种口径，会漏掉日内谷底；否决年是各自独立的回放，不是从一个运行切出来的 | 2026-11-21 用户「全按推荐」（D-107：评审认定回放之外给不回就加） |
| `run_return`：日收益、当日平均名义敞口 | 配对检验、回撤与资金使用读数 | 引擎的逐日收益 | 日收益是配对检验的单位；逐分钟敞口不进账本后，平均敞口无处可算 | 2026-10-18，同第一行 |
| `run_cycle`：合约、方向、开平时刻、已实现盈亏、手续费、资金费、期末浮动、计划标签、最后一张平仓单的类型与标签 | 交易结构、交易配对、出场类别（含 `exit_net`）、逐合约与逐月下钻 | 原生持仓的每个周期 | 订单、成交、持仓明细不进账本；价格盈亏由三列推出，不存 | 2026-10-18，同第一行 |
| `judgment.variants`（`INT NULL`，只在 `kind = 'search_exposure'` 时有值且 ≥ 0，CHECK）与 `judgment.decision`（`ENUM('approach_change','line_decision') NULL`，只在 `priority` 上，CHECK），取代正文首行 `Evaluated variants: K` 和开头句 `Change of approach.` / `Line decision.`；随下一代模式（#5608）落地 | `variants`：`research status` 的 `multiple_testing`（`sweep_variants`、`trials_with_sweeps`，折扣夏普上端）；`decision`：`research status` 的换思路计数（`approach_changed_through`、`runs_without_narrowing`，决定何时该换思路）和研究图的 `approach_change`、`line_decision` 事件（IDE 谱系标记） | `variants`：Agent 离线评估过、没登记也没回放的变体个数；`decision`：Agent 声明替用户做了一项决定 | 扫描跑在 `/tmp`，跑完就没了，只有写判断的 Agent 知道；决定是 Agent 的声明，`kind` 与判断主体都表达不了。原来存在正文里，代码按措辞解析，与“代码不读判断正文”相悖；两个拒绝码保留并改按字段判断：`SEARCH_EXPOSURE_VARIANTS_MISSING`（`search_exposure` 缺 `--variants`，或别的种类给了它），`DECISION_OPENING_INVALID`（`priority` 首行点名了决定却没给 `--decision`，或别的种类给了它），读者不再解析正文 | 2026-12-19 独立子代理审阅（结论：存，此形状；#5610）；同日所有者「Approve」，回答“批准新增 judgment.variants 和 judgment.decision 两个字段吗？”。原决定 2026-11-12 用户“按建议做”，理由是加列会让第一代账本读不了；1.0 前每代从新账本开始、不迁移，这个理由已不成立 |
| `trial.purpose` 新增取值 `check`。批准后未实现：它服务的机制 2026-12-12 已结束、不实现（[研究验收方案](research-acceptance-without-user-targets-20261212.zh.md) 状态行），`ledger/schema.sql` 的 `purpose` 不含它（产品在开发期隐藏检查段上回放路线当前参照候选，每 5 次研究运行一次；关线前对所有读者屏蔽，跨线的 `overlapping_trials` 也过滤） | 过拟合自动停线（`line check`、`CHECK_DUE`、`LINE_STOPPED`）、自动关线、IDE 检查次数、计数试验 | 产品在路线某一时点、对当时的参照候选做过一次检查，结果封存 | `history` 会冻结参与者并结束登记；`research` 要有登记和网格点，还会进入换思路、停滞、预算计数；`precheck`、`explore` 由 Agent 发起，不封存运行；没有任何关系记下"产品跑过检查"。不加列，只给已有枚举加一个取值 | 2026-12-12 独立子代理审阅（结论：新增）；所有者「批准」（经协调会话转达，[研究验收方案（原文）](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/research-acceptance-without-user-targets-20261212.zh.md) A2、第 8 节，#5218） |

**每件事实只存一份**（2026-10-20，用户授权去掉新试验和新运行的重复存储，请求方转述）：策略源码只在候选行（没有候选时留在开始回执）；覆盖回执只在开始回执；指纹只在 `run.fingerprints`；捕获里的这些副本只记哈希；引擎不再把摘要回显到标准输出；导出回执不存资金费逐次时刻（钉住的市场提交能读回）。

## Paper 库与 Paper 日志

Paper 记录只在远端主机的私有 Paper 库，不进研究账本、DoltHub 或 Git。

| 字段 | 消费者 | 独立事实 | 为何不能派生 | 授权 |
|---|---|---|---|---|
| `paper_source`、`paper_run`：源码、镜像、合约、成员市场日、生效配置 | `paper list`、IDE 运行卡片、`paper compare` 找回同一份源码和镜像 | 用户启动了哪一次 Paper 运行 | 用户的决定，重放不出来；复用 `trial` 会让试验计数、暴露检查和指纹语义都变错 | 2026-10-25 决定；2026-11-11 移出研究账本（#2587） |
| `paper_seal`、`paper_file`：按 UTC 日切的事件日志、原生订单事件、`seal.json` 读数、出网与运行器日志（停止概要、缓存原件与 csv 报表只留在运行目录，不封存，#5806） | 对账逐笔比较成交与 K 线；`paper compare` 比较订单事件；IDE 回看已停止的运行；封存读数 | 不会再发生的实时观测，含实时 K 线（归档补不回来） | 实时数据不可重放；标记价与资金费估计不进日志，持仓与订单明细只在 `state.json` | 同上；删除已封存运行由用户本人在面板操作（2026-10-29 用户定） |
| 日志 `warmup` 事件的 `FUNDING` 周期（每合约条数、首末时刻、哈希） | `paper compare` 的预热比对 | 这个 Paper 进程从 REST 收到的结算的摘要 | 事后重读 REST 是那时的答案，不是当时收到的 | 2026-11-15 用户“授权”，选了“#3016 的两项”；2026-11-21 起与 Live 同一函数写出（`engine.realtime.MarketRows`），不再写 `fetched_ns` |
| 日志 `metrics` 行（`wall_ns`、`instrument_id`、`ts_event`、持仓量与三个多空比，不存 `ts_init`） | `paper compare` → `crosscheck.fed.compare`：缺失、数值不同、迟到 | Feed 实际交给源的行与时刻 | REST 只留 30 天且给最终值；只存摘要定位不到行 | 2026-11-15 用户授权加这个字段，并要求 Paper 与 Live 同样比较（记录里没有原话） |
| 日志 `metrics_unsubscribed` 行（`wall_ns`、`instrument_id`） | 同上，按退订切分跟随区间 | 源何时不再要 metrics | 不记就把退订后的档案行全算成缺失；截在最后收到的一行会藏住真缺的尾部 | 同上 |
| 日志 `premium_index` 行（`wall_ns`、`instrument_id`、`ts_event`、`close`）、`premium_index_unsubscribed` 行（`wall_ns`、`instrument_id`） | `paper compare` → `crosscheck.fed.compare`；Paper 恢复由它们得知跟着哪些合约 | Feed 实际交给源的收盘值与时刻；源何时不再要 | 归档只有币安后来发布的值，不知道哪行被跳过、读到的是不是没定稿的值 | 独立审阅后用户 2026-12-24 批准「两样都接」；[方案](premium-index-20261224.zh.md) |
| 日志 `index_price` 行、`index_price_unsubscribed` 行（字段同 `premium_index` 的两种行） | 同上 | 同上，值是指数价格 | 同上 | 独立审阅后用户 2026-12-24「批准」；[方案](premium-index-20261224.zh.md) |
| 日志 `late_aggregate` 行（`wall_ns` 收到时刻、`bar_type`、`ts_event`），只在源收到的聚合时间 K 线比它的桶末晚 60 秒以上时写；与 Live 同一函数写出（`engine.realtime.MarketRows`） | `paper compare` → `crosscheck.comparison.attribute`：差异原因 `late_aggregate`，按合约在 (since, last] 计数；IDE 比较视图 | 主机休眠或 VM 挂起后 rc7 的聚合定时器错位，源按过时的桶做决策；这时一分钟线仍准时 | 一分钟线和档案都看不出聚合 K 线何时送到源；桶末与迟到时长由三列读时推出（`engine.history.bucket_end`），不存；不存价格 | 2026-11-21 用户「批准」，回答“批准新存 late_aggregate 这种行（三列），并给对照加 late_aggregate 原因吗？”（C-142） |
| 日志 `kline_missing` 行（`wall_ns`、`bar_type`、`missing_ns` 缺的那根 K 线的时间戳，收盘前 1 ms）：源即将做决定时，这根长于一分钟的 K 线还没有来；不是“永远没来”，之后可能会到。每根每个运行一行；`entry_not_sent` 的 `code` 同时多一个取值 `PAPER_KLINE_MISSING` | `paper compare` → `attribute` 的原因 `late_aggregate`、`entry_gate`，以及判词里写出缺的是哪根；IDE 日志页 | 本进程做决定时没有收到这根 K 线 | 档案里有这根 K 线，一分钟线也齐全，两者都看不出本进程没有收到；`late_aggregate` 行只在收到时写 | 独立审阅后用户 2026-12-31「都同意」；[方案](paper-kline-missing-20261231.zh.md) |
| `paper_run.config.scope`（`symbols`、`pool`、`last`：启动是按 `--symbols` 点名、取池，还是取候选最后一次研究回放的合约） | `paper start` 的 `op_id` 重试比较：范围不同即 `OP_ID_CONFLICT`，`symbols` 还要合约相同（网页 `paper-web:` 断网重发、命令行 `--op-id`） | 用户这次启动选的合约取法 | 存下的合约、市场日、`universe_rule`、`inputs/universe.json` 与 `op_id` 都只记结果不记取法；合约同时等于池和最后回放时三种启动写出同一行；事后按两个时钟时刻重建池、读当前研究回放是猜测（市场日解析不了、新一代账本、后加的回放都会判不了或判错）；二值“是否点名”分不开池与默认。不加列，存在已有的 `config` JSON 里，`PAPER_SCHEMA_VERSION` 不变 | 2026-12-06 独立子代理审阅（结论：不可派生）；用户「授权 #4637」（#4637） |
| 日志 `late_trade` 行（`wall_ns`、`instrument_id`、`first_id`、`last_id`），只在一批成交交给源码比它的 `T` 晚过阈值时写；Live 证据包同形（`engine.realtime.MarketRows`）。设计已批，未实现 | `paper compare`、Gate B、`live compare` → `attribute` 的原因 `late_trade` | 实时进程交给源码的时刻晚于成交时刻 | 归档只有 `T`，没有收到时刻；只记计数定位不到哪几笔 | 2026-12-13 所有者「这个你自己讨论并判断吧 必要的字段可以加的」，协调会话按[成交流设计](paper-live-trade-stream-20261213.zh.md)第 4.2、10 节批准 |
| checkpoint 记录器状态 `trade_ids`（每合约在 cut 时最后交给推断和源码的 `[a, T]`）。设计已批，未实现 | Paper 恢复：REST `fromId` 续接、报价预热的起点 | 进程在 cut 时处理到哪一笔 | 原生缓存不存行情，内存里的是“收到”的；按 `cut_ns` 取在同一毫秒和未到的成交上重送或漏送；`T` 分开重复 id | 同上 |
| `paper_run.config.execution` 新取值 `paper-quotes`（已有键）。设计已批，未实现 | `paper start`、恢复检查、`paper compare`、Gate B 选执行方式 | 这次 Paper 用哪种撮合 | `config` 存了候选，没存它跟随的那次回放；候选以后可以再回放 | 同上 |

## Live 证据包

只在 Live 私有根的 `evidence/market.jsonl`，不进研究账本、DoltHub 或 Git。2026-11-21 起与 Paper 日志的行情行是同一格式（`engine.realtime.MarketRows`），两边的比较读同一个 `crosscheck.comparison.run_record`。

| 字段 | 消费者 | 独立事实 | 为何不能派生 | 授权 |
|---|---|---|---|---|
| `warmup` 行，每合约每周期一行（`wall_ns`、`instrument_id`、`period`，资金费为 `FUNDING`；`bars`、`first_ts_event`、`last_ts_event`、`sha256`），取代原始的 `historical_bar`、`historical_funding` 行 | `live compare`：`crosscheck.comparison.warmup` 与档案同一 T 的聚合比对，算出差异原因 `warmup` 的影响范围；`history_start` 定回放起点；`segment` 按 `wall_ns` 把重启后的预热分给各自进程 | 源在预热时实际收到的历史与结算。与原始行是同一事实，不是新增一份：过去 `received_warmup` 也只是把原始行压成这份摘要，别处不读原始行 | 原始行不再写后无处可推：原生报告不含历史，档案是比较的另一边；事后重读 REST 不是当时收到的 | 0.5.0 计划 E7，Claude 决定，用户委托：「需要我定的部份最后也是一样由你决定按推荐做」（2026-11-21） |
| `metrics` 行（字段同 Paper 日志） | `live compare` → `crosscheck.fed.compare`；差异原因 `metrics`；IDE 比较视图 | Feed 实际交给源的行与时刻，含截止时为 None 的比值、因无持仓量跳过的行 | REST 只留 30 天、给最终值；永不结束的运行没有写摘要的时点 | 2026-11-15 用户选“Live 记录 metrics” |
| `metrics_unsubscribed` 行（`wall_ns`、`instrument_id`） | `crosscheck.fed.compare` 切分跟随区间 | 源何时退订 metrics | 回放给的是回放里的退订时刻，两边一分岔就不同；与 `metrics` 行同文件，一起丢或一起在 | 随 #3077 合入（记录里没有原话） |
| `premium_index` 行、`premium_index_unsubscribed` 行（字段同 Paper 日志） | `live compare` → `crosscheck.fed.compare`；差异原因 `premium_index`；IDE 比较视图 | 同 Paper 日志 | 同 Paper 日志 | 同上：2026-12-24 批准，[方案](premium-index-20261224.zh.md) |
| `index_price` 行、`index_price_unsubscribed` 行（字段同 Paper 日志） | `live compare` → `crosscheck.fed.compare`；差异原因 `index_price`；IDE 比较视图 | 同 Paper 日志 | 同 Paper 日志 | 同上：2026-12-24「批准」，[方案](premium-index-20261224.zh.md) |
| `late_aggregate` 行（字段同 Paper 日志）；入场闸门关闭时也写 | `live compare` → `attribute`：原因 `late_aggregate`，覆盖入场闸门（`entry_gate`）管不到的迟到 K 线触发的出场 | 同 Paper 日志 | 同 Paper 日志；日志的 `entries_closed` 事件只记 `bar_type` 与这根 K 线的 `received_ns`（它的 `ts_event`），#3356 加的 `bucket_end_ns`、`late_ns` 能由这两列与本行推出，删去 | 同上 |

## Live 运行清单

只在 Live 私有根的 `runs/<run>/inputs/manifest.json`，不进研究账本、DoltHub 或 Git。

| 字段 | 消费者 | 独立事实 | 为何不能派生 | 授权 |
|---|---|---|---|---|
| `config.environment`（`live` 或 `demo`，清单格式升为 `live-run-6`）（D-102） | 运行器选 Binance 主机与 Nautilus `BinanceEnvironment`（`engine/live.py`、`engine/live_node.py`、`engine/realtime.py`、`engine/klines.py`、`engine/kline_events.py`）；出口代理按运行放行的主机（`live/host.py`、`engine/egress.py`）；密钥检查（`live/key.py`，demo 没有 `apiRestrictions`）；`live compare`、每日对照、Telegram 与 Live 页标出 Demo | 用户为这次运行选的 Binance 环境 | `account_id`、`credential_binding`（API key 的 SHA-256）、`credential_ref` 都不含它；向交易所试探要有效 key 和一次网络调用，key 被撤销时两边答得一样，而运行器在第一次读之前就要选主机；出口日志要启动后才有 | 2026-11-21 用户「同意」（#3367） |
| 凭证按环境分目录：`credentials/<environment>/`（各自的版本、`metadata.jsonl` 与选中），环境是路径，不是记录里的值 | Live 页的 Live/Demo 开关（列出、保存、删除、检查哪个环境的 key）；准备运行时只从运行的环境里取选中的 key（`live/credentials.py`） | 这把 key 属于哪个环境 | 独立审阅（#3367）认为一次只跑一个运行时不必存：交易所在准入时拒绝另一环境的 key，运行经 `credential_ref` 绑定 key 版本，代价是换环境要重新保存。用户不接受这个代价，两个环境各有自己的 key；key 字符串、`credential_binding`、`credential_ref` 都推不出环境。选了最省的形状：按目录分，不在行里加值 | 2026-11-21 用户「为什么只存一把 这是两个不同的环境吧 应该有按钮切换 demo 和 live都有各自的key才对吧」（#3367） |
| `evidence` 条目含义放宽（不加键、不改类型）：`{trial_id, starting_balance_usdt, image_ref}` 的 `starting_balance_usdt` 可以不是该试验自己的起始资金——是 Live 控制端在该已封存运行自己的窗口里，用这次运行的合约（按市场最新的行情日）、账户检查读到的钱包（取到分）和执行镜像重放、审计通过后的余额（`live/wallet_replay.py`） | 运行器 `require_evidence` 比钱包与余额（不改）；运行审阅与运行页列出证据 | 这次运行由哪次已审计的重放、从哪个余额支撑 | 重放结果只在控制端内存，账本里没有这次重放；但窗口、杠杆由 `trial_id` 在 `research_at` 推出，合约就是这份清单自己的，行情日是重放时市场最新的一天，与清单 `market` 的行情日同一读法，所以不新增键；是否为重新定额的条目可由余额与该试验存的 `starting_balance` 比较得出 | 2026-11-29 用户「保留，页面上补操作」（Keep gates, add buttons：Live 自己跑钱包规模的重放）；独立审阅推荐此形状（选项 d），审阅过程在 PR 正文；合约可以不同：2026-12-27 用户「我同意放宽」「用全部合约并放宽」（只限收盘检验判定通过的候选、它自己研究或收盘检验跑过的窗口，#6508）；`trial_id` 可以是报价环境的运行，它背后的重放仍在 K 线环境里跑：2027-01-02 用户「都同意」（#7050） |

## Live 运行日志与账户读数

只在 Live 私有根的 `runs/<run>/out/`，不进研究账本、DoltHub 或 Git。

| 字段 | 消费者 | 独立事实 | 为何不能派生 | 授权 |
|---|---|---|---|---|
| `events.jsonl` 的 `contract_settled` 行（`symbol`、`observation`，每合约每次启动至多一行）及所指账户读数 `settlement-account-<ns>.json` 里的 `settlements`（币安结算订单与成交原文）；其他保留的账户读数若在同一时刻读到，也含 `settlements` | `live compare` → `attribute` 的原因 `settlement`（订单号、`deliveryDate`）；价格、手续费、订单名无代码读者，依 #6394 要求供运营者查看 | 币安以自己的哪张订单、什么价格和手续费结算了退市合约 | 已入账时原生成交价按最小变动价位取整，且没有币安订单名；多笔成交或停机期间结算时没有原生成交；其他账户读数不保证留下。方向、数量、笔数可推出，不另存 | 独立审阅后用户 2026-12-25「批准」（#6394） |

## Live 每日对照记录

只在 Live 私有根的 `runs/<run>/compare.json`，每天整份替换，不进研究账本、DoltHub 或 Git。

| 字段 | 消费者 | 独立事实 | 为何不能派生 | 授权 |
|---|---|---|---|---|
| `measures.fills_apart`（整数；`live compare` 的 `comparison.json` 里同名同义）（#5461） | Telegram 周报：平均滑点之后说明排除了几笔 | 两边都成交、但因发单时刻相差超过一分钟或订单类型不同而不计入平均滑点的订单数 | 记录里只有计入的 `fills_paired` 与 `groups`、`entries_unfilled` 等汇总，凑不出它；逐笔配对只在对照容器的临时目录，对照结束即删，再算要重放整周 | 2026-12-17 独立子代理审阅（结论：存，此形状）；同日用户「同意」，回答“同意新增 `fills_apart` 这个字段吗？”（#5461） |
| `measures.unclear`（整数；`live compare` 的 `comparison.json` 里同名同义）（#6944） | Telegram 周报：不为 0 时说明有几组分不清，请人用 `live compare` 读 | 一周内标为 `by_hand` 的订单组数：差异可能是入场成交价带来的，也可能是另一个决定；已按“原因不明的决定”报过的不算在内 | 逐组结果只在对照容器的临时目录，对照结束即删，记录里的其他汇总凑不出它，再算要重放整周；并入 `unexplained_count` 会误报 | 2027-01-02 独立子代理审阅（结论：存，此形状，只进周报）；同日用户「同意」，回答“Live 的每日对比记录里，要不要多存一个‘分不清的组数’？” |

## 市场目录

| 字段 | 消费者 | 独立事实 | 为何不能派生 | 授权 |
|---|---|---|---|---|
| `instrument.max_market_quantity`（可空字符串，交易所原文，取自 exchangeInfo `MARKET_LOT_SIZE.maxQty`；`inferred` 行为 null，交易所行缺这个过滤器时也为 null，即“上限未知、不检查”；同时加进 `instrument.TERMS`）（#3552） | `engine/order_rules.violation`：上限非 null 时，市价类订单（`MARKET`、`STOP_MARKET`、`MARKET_IF_TOUCHED`、`TRAILING_STOP_MARKET`）数量超出就拒绝，回放、Paper、Live 读同一份运行条款快照，拒绝一致。今天没有已存运行接近上限（2026-11-24 只读核对：83 个运行只交易 BTC、ETH、SOL，最大到 SOL 上限的 10.5%）；消费者是今后集中在低上限合约上的研究线（2026-11-24 有 171/522 个永续的市价上限不到 5 万 USDT） | 交易所对市价单另设的数量上限，与限价单的 `LOT_SIZE.maxQty`（今天的 `max_quantity`）不同 | 两个上限之比因合约而异，不能互推；Nautilus 2.0.0rc7 的合约只有一个 `max_quantity`，它的 Binance 解析器只读 `LOT_SIZE`，安装包和 `_libnautilus` 里都没有 `MARKET_LOT_SIZE`；市场目录、导出快照都不存 exchangeInfo 原始过滤器；回放时现读 exchangeInfo 会让回放随运行日变、下市合约读不到；用市价上限覆盖 `max_quantity` 会错拒限价单，还会缩小推断报价的数量（`market/export.py` 取 `max_quantity`）；只在 Paper/Live 检查会让 Paper 拒绝回放接受的订单 | 2026-11-29 用户「Approve the field」（#3552），只含这一个字段；同日独立审阅结论：存。早于这一列写下的条款行读作 null：那时没有观测到上限，公开档案也不存过去的 exchangeInfo，重建取不回（协调会话在用户委托下定，同日）。2026-11-29 Demo 探明 Binance 在下单时以 -4005 拒绝超上限的只减仓 `MARKET` 与 `STOP_MARKET`（#3869），出场随之同样检查（#3938）；历史上限取不回，和 `max_quantity` 一样整段窗口用快照当日的值；第一次跟随后每个合约追加一行条款 |
| `agg_trade_fill` 表（市场目录，每合约每月一个文件，排在当月 `agg_trade` 文件之前放置：symbol、transact_time、trade_id、price、quantity 按 `schema.TRADE_SCALE` 的整数、is_buyer_maker）（#5423） | `market/quotes.states` 推断报价时把补全行按成交 id 位置插进聚合之间；`market/quotes.trade_rows` 把它们导出为 TradeTick（成交 id `t` 加原始成交 id）；有了它，缺口月不再整月缺 aggTrades，`--execution quotes` 与逐笔成交回放不再因这些月份拒绝 `QUOTES_MISSING`/`TRADES_MISSING` | Binance 原始 `trades` 日归档里，有 aggTrades 交易所级断点的日子里不属于任何聚合的成交（断点内的，以及聚合 id 连续处漏掉的，#5434）：时间、成交 id、价格、数量、方向 | `agg_trade` 里没有这些成交，重新下载也补不上；原始成交没有吃单订单信息，重建不出聚合；导出或回放时现取原始归档会让回放依赖网络和归档的可得性；只存断点、读时再算，等于把整天的原始归档（最大约 130 MB）留成规范输入 | 2026-12-15 所有者「批准实施」（#5423）；独立子代理审查结论"存，按所列修改"，见 PR #5424 正文；设计见 [agg-trade-gap-fill-20261215.zh.md](agg-trade-gap-fill-20261215.zh.md) |
| `kline_flow` 表（市场目录，每合约每月一个文件，主键 `symbol`、`interval`、`ts_open` 与 `kline` 相同；`count` 整数，`quote_volume`、`taker_buy_quote_volume` 为 decimal128(38, 8)，`taker_buy_volume` 按 `series.VOLUME_SCALE` 的整数；不含 1 分钟）。设计已批，未实现 | 回放导出，经 `--kline-flow` 以原生 `BinanceBar` 送给策略的 `on_data`（#5949 C24 用主动买入量，C7、C9 用成交额）；笔数和主动买入额没有单独的消费者，因 `BinanceBar` 四列必填而存 | Binance 对每根 K 线给出的成交笔数、成交额、主动买入量、主动买入额 | 只有 BTC、ETH、SOL 存了逐笔成交；K 线价量推不出方向，量乘收盘价只是成交额的近似。回放开关不存，从导出回执的计数得出 | 2026-12-24 用户「批准，开始做」，按[设计](kline-taker-flow-20261224.zh.md) |
| `premium_index` 表（市场目录，每合约每月一个文件，主键 `symbol`、`ts_open`；`close` 为 int64 ×10⁸，可为负） | 回放导出 → 策略 `on_data` | 币安在该 5 分钟周期最后一次采样的溢价指数 | 要用当时的盘口深度算，没有存；标记价、K 线、资金费率都推不出。开、高、低和采样次数没有消费者，不存 | 独立审阅后用户 2026-12-24 批准「两样都接」；[方案](premium-index-20261224.zh.md) |
| `index_price` 表（市场目录，形状同 `premium_index`；`close` 为 int64 ×10⁸，大于 0） | 回放导出 → 策略 `on_data` | 币安在该 5 分钟周期最后一次算出的指数价格 | 由几家现货交易所的价格加权而成，成分和权重会变，都没有存；标记价混了资金费率和合约价 | 独立审阅后用户 2026-12-24「批准」；[方案](premium-index-20261224.zh.md) |
| `instrument.classification` 里的 `onboard_date`（毫秒整数，取自 exchangeInfo `onboardDate`；重新上市的合约是最近一次上市；交易所没给就没有这个键，读作“不知道”；旧行没有，下次导入各补一行，不用重建目录，加列则会让已有目录整个读不了）（#6517） | `market.listed_later`（回放导出）：窗口末或之后才上市、窗口末之前没有成交 K 线的合约，给一段从上市时刻开始的推导片段，审计照原规则跳过它，不再报 `DATA_ENDS_WITHOUT_TERMINATION`；整池实盘前按钱包回放旧窗口要用。取记下的最早值，不按市场日截断；标记价不算，币安上市前就发布。第一根成交 K 线早于上市时刻一天以上的不算（重新上市，缺的是数据）。上市时间不知道的照旧拒绝 | 币安公布的上市时刻 | 首根已存 K 线分不清“还没上市”和“缺数据”；`observed_at` 只是上市时刻的上限，重建目录后重置；`universe_month` 由同一批 K 线算出；导出时现读 exchangeInfo 会让钉住的回放依赖网络。剩下的漏洞：重新上市的合约，重新上市前的月份一个都没导入（只用 `--symbols` 导入后面的月份）时，会当成还没上市；全量导入会读到这些归档 | 独立审阅后存（结论“改后存”，两处改动都已采纳）；2026-12-27 用户「批准」 |

## 浏览器偏好

| 字段 | 消费者 | 独立事实 | 为何不能派生 | 授权 |
|---|---|---|---|---|
| localStorage `rg-time-zone`（`UTC`、`America/New_York`、`Asia/Shanghai`、`Asia/Tokyo`，错值回退 UTC） | IDE 全部时刻展示、图表轴与浮层、Settings | 用户选的展示时区 | 同一 UTC 时刻有四种合法展示，推不出用户选哪个；只转换展示，不动原始时刻与 UTC 业务日 | 2026-11-08 用户选默认 UTC，加纽约、中国、日本（审阅稿转述，没有原话） |

## 审阅过、决定不存

| 提议 | 决定 | 依据 |
|---|---|---|
| Live 准入记下放行它的 Paper 对账（缓存文件或清单字段） | 不存：后台从 Paper 库、市场与镜像推导，每次发布后重算；不过就拒绝 `LIVE_PAPER_UNRECONCILED` | 2026-11-21「我都授权」，「需要我拍板的都按照你的建议来」；哪些 Paper 运行算数见[原决定](https://github.com/qOeOp/trade/blob/fb37817f4c3d6a26ca472ccae298db239ccfcd81/docs/plans/live-paper-reconciliation-gate-review-20261121.zh.md) |
| Paper 与 Live `warmup` 行的 `fetched_ns`；Live 日志 `warmup` 事件的 `fetched_ns` 与每周期根数 `bars` | 不存：没有读者，根数与证据包 `warmup` 行的 `bars` 重复；日志事件只留 `at_ns`（T） | 0.5.0 E7 独立审阅，2026-11-21，委托同上 |
| Live 证据包的聚合 K 线与 `bar` 行的 `bar_type` | 聚合 K 线的价格仍不存：只记一分钟线，与 Paper 同形；聚合由一分钟线算出，比较、`window`、`journal` 都只读一分钟行。迟到的送达时刻改存为 `late_aggregate` 行（见上） | 同上；迟到时刻见 `late_aggregate` 行的授权 |
| 离线扫描变体数单开一列 `judgment.variants` | 不开列，写在正文首行（见上） | 2026-11-12；2026-11-21 重审（D-108），用户看过评审后定「108按你建议来」：K 已在正文首行，格式由 `SEARCH_EXPOSURE_VARIANTS_MISSING` 严格检查，已有字段能表达，加列只换格式不添事实，反要改 CLI、拒绝码、op_id 载荷和 research-round 技能，维持不开列。2026-12-19 重审（#5610）：D-108 的“只换格式不添事实”仍成立，但成本已低于收益（换代不迁移；产品与测试净减；读者不再依赖措辞），改为存，见上；同日所有者「Approve」 |
| 参与率读时现算或封存时读市场库 | 不采用：读时每次重放；封存不能多一个对市场库的依赖 | 2026-10-20、10-31 审阅 |
| 环境写进 `prepared` 行、`events.jsonl`、`compare.json` 或通知状态 | 不存：从清单读 | 2026-11-21 独立审阅（D-102，#3367） |
| 源在每次入场决定时读到的权益（#3542：`paper compare` 用它给数量差异定原因）。Paper 侧会是日志里的一个键，落在私有 Paper 库 `paper_file.content`，是存储字段；回放侧的报告是复现出来的工作副本，不是存储字段 | 审阅建议不存，待用户定。(1) 取不到可信的值：源在同一进程里可从多处账户接口读、可缓存、可不用；源自写的标签今天两侧都存得下（`tags`），但造得出来；提交时由引擎取样又不是源读的那个值（技能要求读更早事件的权益），这样的入场只复现 3/50 与 11/18。(2) 定不出精确规则：不知道取量函数，只能假设按比例；±1 步的错量接受一半（155/310），非比例的取量（权益分档、先减固定额）只解释 5/38、40/184。(3) 加一个原因会比公式松得多：`attribute` 只判每个合约的第一组差异，其后算 `consequence`，准入不看，116/155 组任何错量都会记成 `consequence`（链规则本已如此，有解释的首组会让准入放行整条链）。(4) 第 2 轮还有三分钟权益差单独拒绝（同类见 #3617），加了字段也不放行。只加 Paper 侧不够，`live compare` 同样要。若一定要存：不是逐入场的权益，是 Paper 日志行 `account_read`（`wall_ns`、`strategy_id`、`dispatch`、`call`、`seq`、`value`；粒度：每个策略、每次回调中值变化的那次读；`value` 为 USDT 的十进制文本、8 位小数，引擎没给值时为 null；每行约 180 B，六合约每分钟各读一次约 1.6 MB/天未压缩，估算），对照回放把这些读数喂回去，数量逐个精确相等才算解释，不开 `consequence` 链；回放侧不存。不加字段的先行办法：源用确定的权益（只计上一分钟收盘前已成交的、按那一分钟 LAST 收盘估值），两侧计入的成交集合 0/155、0/54 处不同；2026-11-25 用户选定，闭环 Paper 运行（六合约 3 小时）151/151 个入场与回放逐位相同（期间没有带持仓的资金费结算；Paper 账户不记资金费，跨结算后仍会不同），成交的截断取两次收盘的中点（容器时钟慢约 2 秒时，取收盘时刻会把本分钟的成交算进来） | 2026-11-24 独立审阅；用户「授权全部按建议修」只含先审阅，字段未授权 |
| 回放运行的峰值下单速率（任一秒内原生 `OrderSubmitted` 加 `OrderDenied` 的最大个数，#5195；回放与 Paper 允许每秒 200 单，Live 只许 10 单，Live 上任何 `OrderDenied` 都让运行失败） | 审阅建议：不放进 `audit/audit.json`；要存就只在 `run_reading.report` 加一个键（个数与该秒的时刻），封存时从带指纹的订单事件算出（`replay reseal` 已随 #5548 删除），不存阈值说明，读时与 Live 的 10/s 比较；也可以不存，只对保留或复现的目录读时算。待用户定。(1) `audit.json` 的字节存在不可改的捕获证据里，审计结果“不加发现”、决定运行是否有效，放提示会混淆这条边界，旧捕获也加不上。(2) 它是订单事件的纯函数，不是独立事实；`run_cycle` 只有开平仓时刻，数不到止损替换与被拒单。(3) 存了也答不了“已有运行多常超限”：2026-12-12 只读测了 `/tmp` 里保留的 60 个研究工作副本，42 个峰值超过 10；19 个三年开发窗口运行（2021-10..2024-10）峰值 20–124，都在 K 线收盘时（横截面入场与止损一起提交）；一个 2024-10..2026-10 运行峰值 207，有 14 个 `RATE_LIMIT_EXCEEDED` | 2026-12-12 独立子代理审阅；用户对 #5168 Q3「先加审计提示再定」；字段未授权。同日撤回：用户改定「三条链路统一用 Binance 限额」，回放、Paper 与 Live 同一限频（每 10 秒 300 单），超限的拒单在回放审计里带原因显示（#5227），不再需要这个值；#5195 关闭 |
| Paper 日志 `order` 事件记下移动止损的条款（`activation_price`、`trailing_offset`、`trailing_offset_type`，#5512） | 不存：封存的 `reports/order_events.jsonl.gz`（每个原生订单事件的 Nautilus `to_dict`）已含这三项，进私有 Paper 库，不进研究账本、DoltHub 或 Git；`paper compare` 从那里读，日志的事件 repr 里没有它们。剩下的缺口：崩溃或 `reports_failed` 没留原生报告的运行、运行中的 `--preliminary --until` 比较读不到条款，比较把这样的订单对标为条款未知（`trail_unknown`），不当作相同 | 2026-12-19 独立子代理审阅（结论：已有数据能表达）；所有者「1批准」（经协调会话转达，“#5512: add the Paper trailing-stop terms to the journal”）准许加字段，但不需要 |
| Live 日志 `entry_refused` 行的合约（#7057） | 不存，改为删去读它的规则：`live compare` 不再用被拒入场的时刻解释只有回放做出的决定 | 日志里确实推不出合约（订单不进原生缓存，订单号是 UUID），但用不着：入场被拒时运行就停止，之后不再记 K 线，扣留通常至多 60 秒，同一合约的回放入场一般已归 `window_end`。例外：被拒前又收到一根 K 线（决定晚了，或只因原生缓存迟答而扣留得更久），届时显示 `unexplained`，只会多报，不会漏报。2027-01-02 独立子代理审阅 |
