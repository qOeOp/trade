# Paper 原生恢复

> 2026-12-26 精简；原文：[paper-native-recovery.zh.md](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/paper-native-recovery.zh.md)

状态：已实施（#2207，`engine/paper_session.py`、`engine/paper_checkpoint.py`、`engine/paper_redis.py`）。带持仓和工作单的恢复见
[paper-recovery-open-orders-20261117](paper-recovery-open-orders-20261117.zh.md)。现行规则见 `paper/README.md`。

用户 2026-11-06 授权：“实施生产恢复，该合并的 PR 也合并”。

## 决定

- **续跑同一个 run**：同一个 `paper_id`、同一个 digest 与输入，日志只追加，明确结束才封存。不新开账户、不从相邻 run 推断承接关系，
  所以不新增 `resume_from_paper_id`。缺少可信切点时拒绝恢复，绝不降级成新账户。
- **不回填停机期间的模拟成交**：缺口仍是缺口。
- **不改 Nautilus**：已发布的 API 够用，由配对测试证明；不采用给 Nautilus 加通用暂停屏障的补丁方案。不声称任意崩溃都能恢复，
  只在能证明的切点上恢复，其余保留原件并拒绝。

## 切点存什么（独立评审后的最小集）

- 原生 Redis 的 RDB：账户、订单、仓位、必要索引、源码 `save()` 的字节、订单工厂计数，以及记录器的计时状态。页面用的字段表示不能当
  恢复原件：键、Money、时间戳的表达不同，原生 `load_all` 读不回。
- 外部 manifest 只有 schema、run 与输入的身份哈希、日志的字节切点与哈希、RDB 哈希。
- 能从切点前的日志推出的（最后一根 bar、已结算、findings）不复制。策略的预热量由原始预热和 `native_daily` 原件重建，不存读数副本。
- 封存用 `events/native-<n>.jsonl.gz`（每约 16 MiB 在行尾切开，按路径顺序相接）保留日志原始字节（含半行），因为切点哈希只能对原始前缀核对，不能对重新编码的事件核对。
  当前切点的 RDB 与 manifest 留在运行目录供续跑，不进封存（封存后不能续跑，#5806）。

## rc7 的事实

- 只开持久缓存加 `save`/`load` 不够：Sandbox `connect` 用 `starting_balances` 建账户，会覆盖恢复的余额并清空 locked。所以起始余额取缓存账户，
  并开 reconciliation，由原生重建持仓保证金。
- 原生 `Strategy.save/load` 只调 `on_save`/`on_load`，不自动存 Python 属性；原生 EMA 对象不能 pickle。
- Redis 适配器会吞掉部分写错误，所以 FIFO 标记只证明进度，不证明写成功；发布切点前必须用原生 `load_all` 读回比较。
- 在 LiveNode 的 Tokio 回调线程里读原生 Redis 会触发嵌套 runtime 中止，所以读回和 SAVE 在单独线程里做，属主线程等着。
- `run()` 自己监听 SIGINT/SIGTERM 并直接关停，会绕过记录器的排空；`run_async` 又拒绝带缓存数据库的节点。所以进程入口先屏蔽这些信号，由一个
  `sigwait` 线程只调 `request_stop`。Redis 子进程要清掉继承的信号屏蔽，否则它自己关不掉；不用 `preexec_fn`（多线程进程里不安全）。
- 只查当前 `timer_names` 不够：已触发的一次性用户定时器会被恢复后的 `on_start` 再建一次，所以注册过用户定时器的运行不发布切点。
- 原生聚合按分钟 bar 的 `ts_init` 分桶，不按 `ts_event`；日线发布后才到的前一日最后一分钟属于新桶。补历史的请求边界要对齐到微秒，
  Python datetime 只到微秒，否则会触发 Binance REST 补取。

## 未成交订单的回读不比 `liquidity_side`（2026-11-13，用户答“都同意”，#2882）

Sandbox 给挂着的限价单设 `liquidity_side=MAKER` 时不发事件，Redis 按事件重建订单，成交前一直是 `NO_LIQUIDITY_SIDE`，于是一张限价单只要没成交
就结束，之后每个切点都会被拒。所以从未成交的订单不比这一项；已成交订单照常比。

## 恢复后的仓位号（2026-11-15 用户授权）

撮合引擎生成的仓位号每个进程从 0 数，恢复后会撞上旧仓位：撞到别的合约的，成交被丢掉；撞到同合约已平仓位的，旧仓位记录被顶掉。Sandbox 设
`use_position_ids=False`（与 Live 一致），仓位号由执行引擎生成。没选的办法：新增一个恢复拒绝，因为已有配置就能修好。回放不动；二者只在仓位号上
不同。恢复后每次下新单日志里会有一条 `Generated venue order ID conflict`，原生逻辑跳过冲突号，不覆盖旧订单。

## 缓存进程中途死掉（2026-11-15 用户授权）

runner 里的 Redis 子进程死掉后：声明恢复协议的源码，定时器回调里抛异常，之后回调不再执行、容器仍显示在运行；没声明的，照常交易而缓存写全部丢失，
`node.dispose()` 因默认重试等 90 多秒后被强杀。处置：

1. 读写两侧用 Live 同样的快速失败参数（`NATIVE_CONNECTION`：1 秒、不重试）。
2. 每秒检查子进程；进程已退出，或 `PING`（每次等 2 秒）连续至少 5 次、跨至少 30 秒不答，运行以 `PAPER_CACHE_UNAVAILABLE` 结束。
   30 秒是用户 2026-11-21 放宽的：主机卡顿几秒不该结束运行，期间丢的写由切点回读发现。
3. `try_cut` 接住切点路径上的任何异常，转成推迟。

已知限度：检查是节点线程上的定时器，节点线程因别的原因停住时它也不运行。
