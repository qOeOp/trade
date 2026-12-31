# R1 运行契约（2026-11-10）

> 2026-12-26 精简；原文：[r1-runtime-contract-20261110.zh.md](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/r1-runtime-contract-20261110.zh.md)

状态：已实施，`replay-contract@v8`。现在的行为以代码和 `engine/README.md` 为准；这里留决定、理由和实测数。节号沿用原文，代码按节号引用。

用户 2026-11-10 "Start step 2"；第 9 节的检查改动答复 "Authorize as recommended"，并追加 "Also allow stop entries"。

仍未做：第 5 节第 1 条的回放首个分块显式 `run(start=T)`，`engine/run.py` 仍是 `start = None`，没有"决定不做"的记录。

后来改变的：

- 策略由 NETTING 改为 HEDGING，取消一时一仓（[cross-line-fusion](cross-line-fusion-20261111.zh.md) §4）。
- 高周期 K 线改用 Binance 自己的 K 线，本地聚合器及其预热删去（[venue-klines-20261208](venue-klines-20261208.zh.md)）。
- 下单频率（A7 当时不改）2026-12-12 起三处统一为 Binance 的每 10 秒 300 单，用户「三条链路统一用 Binance 限额」（#5168）。

## 3. 源码契约

- 源码不写 `__new__`，由 runner 分配并注入原生配置，所以身份和安全设置不靠作者自觉。
- `WARMUP` 声明周期到根数，加载时用 AST 读，不执行文件。`USES_STOP_LOSS` 必须为 `True`。
- 源码不能定义 `on_stop`：运行结束由 runner 负责，三处一致。

## 4. 数据

三处拒绝同样的订阅：没有三处都有的来源，用了它的候选就上不了 Live。每分钟只送第一个 MARK，每次结算只送一条资金费。

## 5. 预热

- 回放的 T 是 `--trade-start`；Paper 和 Live 是启动后至少 30 秒的第一个整分钟。
- **T + 15 秒才取数**：5 个品种连续十多分钟实测，刚收盘 K 线的收盘价、成交量、笔数在收盘后 5–10 秒内还会变，10 秒之后没再变过。
- **T + 55 秒仍未送完，或第一根实时 K 线先到，就拒绝**（`WARMUP_TIMEOUT`）。留 5 秒给源码启动和实时价格的订阅。原来一律是 T + 45 秒：那时源码预热完才订阅，要给订阅留时间；现在分钟线的订阅与预热分开，提前做好（#6705）。那一分钟若正好结束一个整点（资金费结算）或一根没能提前订阅的更长 K 线，仍是 T + 45 秒，因为这些要源码启动后才订阅。
- `WARMUP` 根数不另设上限：15000 根 1 分钟 K 线取完用 1.15 秒，30 秒约容得下 30 万根，再多就是 `WARMUP_TIMEOUT`。
- 历史必须先到、核对通过，才调用源码的 `on_start`；之前提交订单一律拒绝。历史不足时回放推迟实例，Paper 和 Live 拒绝启动。
- Paper 和 Live 从 Binance 公开 K 线取历史，不读市场目录（它也来自 Binance 的公开归档）。
- Catalog 边界没有对齐到微秒时，原生会用 Binance REST 补边缘，所以用精确边界并逐根核对回应。
- 建好 `LiveNode` 之后写进 Catalog 的数据能读到；同一 T 的多个实例各自只收到自己的历史（均为 rc7 实测）。

接受的差异：历史 K 线的时间戳是 close_time（桶结束前 1 ms）；回放只读 `--start` 之后的数据，这是它的数据暴露边界，作者要把 `--start` 放得足够早。

## 6. 账户与合约条款

杠杆、保证金率和条款比对的决定见 [r1-2d-leverage-terms](r1-2d-leverage-terms-20261111.zh.md)。Live 从不改账户设置，杠杆由用户在 Binance 上设好。
`bars` 不模拟爆仓，`quotes` 模拟。手续费由账户等级决定，差异由对照工具归因。

## 7. 订单规则与保护单覆盖

### 7.1 订单规则：一个函数，三处调用

以前只有 Live 检查，研究出来的候选可能上不了 Live。现在违规的源码在回放里就被拒绝；Live 当场拒绝并走停止路径。规则见 `engine/order_rules.py`。

Live 另外保留自己的账户准入，这是真实账户托管的需要，不放进共用规则：开跑时账户为空，之后账户上不能有运行合约之外的持仓和挂单，
3 倍限额再按交易所读数量一次。两种口径不一致时 Live 更严。

### 7.2 保护单覆盖：一个语义

`engine/protection.py` 只有一个判定，研究审计、Paper、Live 共用：同合约、同策略、平仓方向、reduce-only 的止损类订单，状态 ACCEPTED，
按剩余数量求和不小于持仓才算覆盖。已触发的止损不算覆盖（收紧，A5）；2026-12-17 起，它正在平掉整个仓位时，每次成交重新开始缺口计时
（#5474，用户「授权是合理的啊」）。

允许时长 60 秒，Live 另加 30 秒检测延迟（`LIVE_DETECTION_NS`）。当初的理由（REST 接受的止损没有 WebSocket 事件）已被证否：rc7 适配器对
`ALGO_UPDATE` 的 New 发 `OrderAccepted`；真实 Binance 推不推 NEW 没有读数，常量保留。

## 9. 用户授权（2026-11-10）

A1–A6、A8、A9 照建议授权，A7 按建议不改：

| 编号 | 改动 |
| --- | --- |
| A1 | 三处拒绝同样的订阅，Live 加入同一检查 |
| A2 | 三处都不跳过首根 K 线，由预热保证首根完整 |
| A3 | 预热契约：完成前拒绝下单；核对、衔接、超时、历史不足时拒绝启动；`DAILY_WARMUP` 换成 `WARMUP` |
| A4 | 订单规则三处执行，新增 GTD 至少 600 秒；`USES_STOP_LOSS` 必须为 `True`；Live 的账户级准入保留 |
| A5 | 保护单覆盖合一，审计收紧 |
| A6 | runner 注入配置，源码写 `__new__` 在加载时拒绝 |
| A7 | 不改下单频率（后来由 #5168 改变） |
| A8 | 源码定义 `on_stop` 在加载时拒绝 |
| A9 | `--leverage`；Live 杠杆不等于契约值就拒绝；Paper 和 Live 的合约条款与市场不一致就拒绝 |

追加授权：三条路径的入场都可以是 LIMIT 或 STOP_MARKET，STOP_MARKET 的 3 倍限额按触发价计。市价入场仍拒绝，用可成交的限价单代替。
