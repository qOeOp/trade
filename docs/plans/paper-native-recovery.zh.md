# Paper 原生恢复实施方案

状态：2026-11-06，用户已明确授权“实施生产恢复，该合并的 PR 也合并”。显示修复 #2200–#2203 与原生恢复 #2207 均已合并上线。生产为 ema-entryvar@3 / run 8，受控 SIGTERM 后后台恢复同一个容器、同一个 run；原 started/input-start 和 journal prefix 未变。旧 run 7 空仓正常封存，旧 run 6 与策略 @2 原件不改。仍使用官方 Nautilus 2.0.0rc7，无框架 fork。下文保留早期探针的历史范围，当前结论以本段和末尾生产验收为准；早期未通过项不表示仍待实施，也不构成任意 crash 恢复承诺。

## 恢复语义

异常重启沿用同一个未封存 `paper_id` 和同一个 digest / inputs 的 runner，保留 journal，追加进程恢复事实；明确结束时才 seal。这样不新增 `resume_from_paper_id`，不凭相邻 run 推断承接关系，不复开已封存记录，也不复利叠加同一账户的累积收益。

不回填断线期间的模拟成交。缺口仍是缺口，恢复后由原生 Sandbox 按新收到的行情撮合。

## 最小持久化数据及独立评审

依 AGENTS.md，由独立子代理 `recovery_storage_review` 只读评审。既有状态与事件能证明旧持仓和最后权益，不能恢复完整执行态。新数据应只有带一致切点的原生恢复原件，放同 run 的现有 capture bundle，不新增 SQL 列、余额汇总、持仓账本或身份副本：

- 原生 cache 数据：原生账户、订单、仓位、必要索引，由 Nautilus 的 native Redis backing 读取；消费者为 ExecutionEngine.load_cache 和 Sandbox。现有 UI fields / repr 不是稳定完整的恢复格式。
- 策略自己的 `Strategy.save/on_save` 字节状态：消费者为同源码的 `Strategy.load/on_load`。不能从任意策略的行情/成交推导私有状态。
- 一个同时约束 cache、策略状态和 journal 的已完成切点。不能分别取三个文件的“最新”。切点之后的原始事件不得截断或删除。
- 日线聚合、MARK/funding cadence 与未交付回调：优先用原始事件和原生历史聚合补齐；不能遗漏后称为完整恢复。

选同 id 后无需新增来源关联字段。若以后支持“已结束运行作为新账户的显式承接”，来源 id 另作独立存储决定，不在本次隐式添加。

## 已核实的 native 边界

锁定 Nautilus `2.0.0rc7`，官方 tag 的 commit `55c0e82053142bce3a5cba4de4221d3929c2d3bc`，本地工作副本 `/tmp/nautilus-paper-recovery-rc7`。

- `crates/adapters/sandbox/src/execution.rs:638-658,946-988`：start 从 cache 读取 open orders，并用 native matching engine.restore_open_order 恢复 Accepted / PartiallyFilled / Triggered 状态。
- 同文件 `:134-160,701-708,560-566`：connect 从 config.starting_balances 建 AccountState，可能覆盖 cache 已恢复的账户金额并清空 locked。必须修正初始化输入并原生核对 total/free/locked/margin 与后续结算。
- `LiveNodeBuilder.with_cache_database_factory` 接受注册的 native config（Redis / Postgres），不是任意 Python adapter。Redis 能保存策略状态，Postgres 不支持。
- 原生 `Strategy.save/load` 只调用 on_save/on_load，不自动保存 Python 属性。独立探针中 counter=42 的无 hook 策略 save 为 {}，load 后 counter 未变；原生 EMA 对象也不能 pickle，__getstate__ 为 None。
- 当前 ema-entryvar@2 未实现保存钩子；构造会重置 desired/plan/sequence/decision_ns 等。旧 run 6 没有完整恢复原件，不能追认为可完整恢复。

## 需要改变的现行检查 / 控制流

现在 `Daemon.seal_found` 先 seal、删除旧容器，再按既有限额创建一个新账户。拟改为：先检查可恢复性和原有重启限额，成功才 CLI resume 同一 runner；缺失/不一致 checkpoint、源码或镜像不符、缺少策略状态 hook、journal 存在未能承接的尾部时明确拒绝恢复，绝不自动降级成新账户。用户 STOP 仍是最终停止，不自动恢复。

同 id 重启不能沿用按 sealed runs / created_at 计数的 crashes()，需要从每次实际启动事实计算同一限额；不放宽数值。

## 实施与验收顺序

1. 隔离原生探针：账户余额/保证金、挂单部分成交和触发状态、策略私有状态保存/加载、日线聚合恢复。
2. 确定原子切点与 crash tail 规则，写最小 codec / artifact capture / CLI resume / daemon 控制流；不写平行撮合或账户引擎。
3. 在支持保存钩子的合成策略上，比较未中断与多次恢复的 native orders / fills / fees / funding / accounts，并覆盖 kill、写一半 checkpoint、重复 resume、STOP、限额和缺失状态。
4. 当前 EMA 的保存钩子只能形成新源码版本，不能改已发表源码。先在 /tmp 准备，再做保持行为的成对原生验证。用户后续“实施生产恢复”的授权已覆盖发表新版本和部署；不得据此改写旧版本或旧运行。
5. 当前已封存 run 6 的“只承接仓位并重新预热”是另一种语义，不冒充完整状态恢复；若用户需要，单独声明和审批。

## 不改现行规则的替代

保留已提交的显示修复和现有中断记录，异常后仍是新账户；这不能满足连续持仓。只填回余额/持仓而缺少挂单、策略和聚合状态不能作为实现。

## 原生探针结果补充

`/tmp/paper-native-recovery-probe/native_state.py` 使用锁定版本 API、纯合成输入验证：显式 on_save/on_load 可以恢复私有计数、plan 和原生 EMA 的输入历史，恢复后下一次 EMA 更新与未中断路径相同。反例也验证：原生 MarginAccount 接收与 Sandbox.connect 同形的 AccountState 后，total/locked/free 可从 99950/3000/96950 变成 100000/0/100000。因此原生 cache 可加载不等于经济状态恢复正确。该探针没有证明 LiveNode + Redis 的整体恢复和原子切点；不能据此声称功能已完成。


## 用户选择后的 LiveNode + Redis 原生验证

2026-11-06，使用同一锁定 Nautilus 版本、官方 `redis:8.2.1-alpine` 的独立测试容器（只发布本机 loopback 临时端口，无账户凭据），无 Binance 连接、无市场回放或账本写入。脚本与原始结果仅放 `/tmp/paper-native-recovery-probe/`。

| 验证 | 结果 | 证据范围 |
|---|---|---|
| `LiveNode` + native Redis backing + Sandbox 初次启动 | 通过，原生生成并持久化 AccountState，启动观察器读到 100000/0/100000 的 total/locked/free | 实际执行原生节点与原生 Redis adapter，不是 mock |
| 使用 native adapter 将原生格式的合成账户状态加载入 cache | 通过，`RedisCacheDatabase.load_all()` 读到 total=99950、locked=3000、free=96950 | 合成账户，没有人为构造生产持仓或成交 |
| 同一节点连接时 config.starting_balances=100000 | **未保持经济状态**：启动观察器读到 100000/0/100000 | 实际 Sandbox.connect 路径覆盖恢复账户金额 |
| 把 config.starting_balances 改为99950 | **仅 total 保持**：读到99950/0/99950 | 证明只填余额不够；该账户探针没有底层订单/仓位，不能据此声称真实持仓的 margin 重建也已被验证 |
| 页面 `AccountState.to_dict()` 直接当作 native Redis cache payload | 不可替代 native 序列化：native load_all 未恢复账户；原生写出的 payload 可恢复 | 两种格式的键、Money 和 timestamp 表达不同，不能把 UI 快照当恢复原件 |

原始文件：`native_state.py`、`result.json`、`redis_account.py`、`redis-account-blank.json`、`redis-account-100000.json`、`redis-account-99950.json`。其中账户重置探针是反例，不是完整恢复通过证据。

### 仍未通过的整体验收

- 带实际持仓和部分成交挂单的 total/free/locked/margin 重建，以及恢复后撤单、剩余量成交和平仓结算；目前只核对了 pinned 源码的原生恢复实现和其已有测试，未在本机执行那些 Rust 测试。
- cache、策略、runner 状态和 journal 的原子切点及 crash tail 承接。
- 日线聚合器在盘中重启后的原生历史补齐；官方 request_bars 的 update_subscriptions 路径尚未完成动态探针。
- 完整未中断/多次恢复的 orders/fills/fees/funding/accounts 对比。

结论：**原生状态保存存在可用路径，但仅开持久 cache + save/load 不能满足本产品的完整恢复；当前不能宣称原生恢复验收通过。** 本轮交付限于方案、独立评审和上述可核验原生证据，不实施新拒绝语义、不发布当前 EMA 的新源码，也不启用生产恢复。


## 实施前的第二次独立存储评审

2026-11-06，`recovery_storage_review` 再次只读审查固定 rc7，结论如下：

- 四项原件仍必要；策略状态可同存 native Redis，不应再另复制一份。
- `Cache.add` sentinel 与 order/position 写共用同一个 native Redis FIFO，可证明已经入数据库队列的写被排空，但不能证明撮合器、风险命令和执行回调队列已排空。
- 无工作单的检查必须包括全部非 terminal 订单：submit 路径先缓存 INITIALIZED，再发 risk command，仅查 open/inflight 会漏。
- journal 无尾部也不能证明切点后没有处理：原生状态或策略可在 journal 写入前改变。必须有处理前持久 intent，或原生处理屏障。
- `with_reconciliation(False)` 跳过启动 portfolio 初始化。打开它并以 checkpoint 的 native total 初始化 Sandbox 后，原生 `initialize_positions()` 可能重建持仓保证金；尚无持仓 paired probe，不宣称已通过。

### 早期评审提出的通用屏障候选（未采用）

在 Nautilus 中提供一处暂停输入、排空已接收 risk/execution/data 命令与回调的屏障；在屏障内保存/加载 Sandbox 的匹配状态、延迟命令和模型状态、native cache 和账户，并给出处理边界。策略 hooks 与 runner journal 切点在同一屏障内绑定。恢复后先完成账户/订单/仓位初始化再放行数据和策略。

这部分属于原生依赖能力，不能用 Python 手工补余额、挂单或成交来替代。早期未找到通用屏障，曾据此考虑补丁构建；这不证明官方发布版不能恢复任何状态。最终使用下文经配对验证的 terminal-orders 子集，不采用该补丁候选，也不声称任意 crash 恢复成立。


## 对原生补丁方案的澄清

用户追问恢复为何涉及 Nautilus。已明确：Paper 的订单、持仓和结算由 Nautilus Sandbox 持有，当前新账户重启是本产品未实施状态承接，不能因此归因为 Nautilus 缺陷。前述补丁接口是候选方案，**现有证据只证明 cache + save/load 单独不足，尚未证明必须修改框架**。当前不更换 Nautilus 构建；继续评估既有 API 的可恢复子集与反例。

额外核对：Python MessageBus.subscribe 的 handler 只接受 PyMessage（common/src/python/msgbus.rs:333），不能把高 priority 的普通 Python 订阅当作原生 typed 行情的处理前 WAL；原生 dispatch_tap_publish 在 typed 行情处理前调用，但该 hook 未暴露 Python。插件公开 HostVTable 是 opaque token，也不能仅凭 add_plugin 的存在声称能访问完整恢复屏障。上述均是接口范围，不是完整恢复不可能的证明。


## 已上线的独立显示修复

2026-11-06，#2200/#2201/#2202/#2203 均已合并，生产 IDE 与 Paper 服务更新至 c2d297c330a0c2c73e890222ee829ea809e6c5aa。只更新这两个服务，运行中的 runner 7（bdca5af84a79，2026-11-05T04:42:46Z 启动）及 ledger/market-import/egress 均未重启。生产页面连续缩放、BTC/Equity 切换后 captured errors=0，root=1，canvas=7；这是显示验证，不是恢复验收。

本次显示代码验证：806 个 Python 单元及隔离 Dolt 集成测试通过；整合后 80 个前端测试通过，dark/light + viewport resize + DPR 1/1.5 的只读实际历史数据浏览器测试通过。


## published API 持仓原生配对测试

`/tmp/paper-native-recovery-probe/live_roundtrip.py` 使用本机合成 Binance HTTP/WS 协议夹具、真正的 native LiveNode / Binance data adapter / Sandbox / Redis backing，无外部行情或交易连接。baseline 买入 0.4 @100、卖出 @110；first 在持仓后正常停止，resume 由原生 cache + hooks 读取同一 trader 状态，以原生 total 配置 Sandbox 并启用 reconciliation 后继续同一平仓序列。

- first 停止时 total/locked/free = 99999.98 / 4 / 99995.98 USDT，持仓 0.4。
- resume 策略开始时三项金额与持仓完全相同；hooks 恢复 phase=1 与 OrderFactory counter=1。
- 两条路径的两次 native fill 价格/数量和手续费相同（0.02 + 0.022 USDT）；最终 native total/free=100003.958、locked=0、无持仓、两张订单。
- `live-roundtrip-comparison.json` 保存逐项断言；这证明 published API 的持仓+保证金+后续平仓路径可用，纠正仅账户裸样例的过度外推。
- 恢复后 native venue ID generator 先遇已占用 ID，原生逻辑跳过冲突并分配下一 ID，未覆盖旧订单。
- 范围仅正常停机、无工作单、合成简单 hooks 策略。尚未覆盖 crash 原子性、当前 EMA 源码钩子或日线 partial，不能当成生产完整恢复验收。


## 已验证的原生历史聚合承接路径

`bar_history_probe.py` 用实际 native Catalog + request_bars(update_subscriptions=True) 填入两分钟复合 bar 的第一分钟，再接相同的实时第二分钟；与不中断路径得到完全相同的 native OHLCV（100 / 111 / 99 / 110 / 30）。原件 `bar-history-comparison.json`。此测试使用 native time_bars_build_delay=1000000 微秒，让已闭合一分钟 bar 能在聚合 timer 前交付；native 输出的 ts_event 也随 build delay 后移一秒，必须纳入因果时钟验收，不能默改生产时钟。

这证明 published API 可承接 partial 聚合状态，不是必须 fork 的证据。仍不是当前 EMA 的全日、真实时序或 crash 原子切点验收。原 native 日线实际交付序列未记录于旧 journal；其 wall_ns 不是原生 timer/输入先后顺序的完整证据，不能盲目用按时间排序的 BacktestEngine 聚合替代。原生交付日线原件可能是需要保存的最小异步观察事实，正在独立评审。

## 用户提出的后续部署方向

固定公网 IP 的常驻服务器，接收 Paper 与未来 Live 的运行指令，稳定运行多个隔离容器。当前恢复沿用同一 Compose / digest 镜像结构，为迁移准备；Paper / Live 的账户状态、凭据和容器分离。服务器选型采购、开通部署和真实交易接入属于后续工作，不在当前会话执行。


## 最终存储最小集（独立评审后的实施决定）

`recovery_storage_review` 已按消费者、独立事实、派生替代逐项复核。恢复原件同存 native Redis：source hooks bytes、两个 OrderFactory count、source Cadence mark_minute/next_funding_ns、Recorder 独立 next_funding_ns / 最新 marks / minute；保护单策略仅保留未完成的稀疏 uncovered streak。last_bar、settlements、findings 从截止 journal 派生，不复制。活跃订阅及参数由 hooks 负责恢复，或在需要 native 历史聚合时保存实际 composite 类型、路由和 params。最小外部 manifest 只有 schema、既有 run/inputs 派生 identity hash、journal bytecut/hash、RDB hash；Native FIFO 使用唯一 sentinel 确证排空。原始 warmup hash 必须在首次执行前留下 receipt，不能依赖缺失的最终 summary。

另批准 minute bar 的原 native ts_init，以及在 source on_bar 的 _hold 入队前记录 native_daily（完整 native Bar 原件）。这是 timer/data publication 的独立异步观察；不另加可由 journal 全序派生的 minute cursor。仅记录存在源回调、且通过 input-start 过滤的 native daily；切点要求 held 空、回调已完成、无 callback failure。未经配对证明，daily 之后出现 minute.ts_init <= daily.ts_init，或恢复跨聚合 bucket 时应拒绝，不丢弃或改写输入。

当前实施范围为 CryptoPerpetual、可验证的 terminal-orders 切点、无用户定时器，以及显式实现恢复 hooks 的策略。其他情形保留原件、拒绝自动恢复。先验证这些条件，不将守护线程或 Python guard 声称为通用 native WAL。


## 产品接入与追加独立核验（2026-11-06）

同一原件上的原生磁盘验证已通过：`live_disk.py` 将 first 的 RDB 冻结，再在全新的 Redis 服务加载，恢复 .4@100 的持仓、99999.98/4/99995.98 total/locked/free，随后 @110 平仓得100003.958，与 baseline 相同。`product_probe.py` 进一步调用实际 `engine.paper.main` / Session / Journal：分钟策略 SIGTERM 暂停、从新 Redis 实例加载、同一run继续平仓；两笔fill/fees与连续运行相同，`product-comparison.json` 留断言。此测试不是任意 crash 或 EMA 全路径证明。

独立评审源码排除了本 Sandbox 子集的“filled已终态、但该fill的账户/仓位另排队”窗口：execution Filled 同步完成portfolio/position/account更新，msgbus直接调用handler。前提为独立owner timer、无其他execution/adaptor/调整生产者，并在所有save hooks之后复查terminal/held/timers/depth/FAILURES。停机前也要检查，不能等native stop清除时钟后才检查用户timer。

Redis adapter会吞部分write/pipeline错误，故FIFO marker只能证明进度，不能证明写成功。发布前必须经native load_all读回，对比owner的原生orders/positions/account余额及保证金。仅在瞬时账户比较中忽略factory重置的calculate_account_state flag，压缩相邻、同UUID且完整payload相同的AccountState；不同payload拒绝，非相邻重复保留，RDB不改。owner与恢复后账户都必须是已初始化的Sandbox计算模式。当前协议排除依赖account.events/event_count表现的策略。

Native Redis读接口在LiveNode的Tokio callback线程内会触发nested runtime abort；实际失败探针已找到此边界，改为owner保持阻塞、单独I/O线程读回和SAVE。未声称普通Python线程是通用native屏障。

`daily_history_backtest.py` / `daily_history_padded.py` / `daily_history_nanosecond.py` 使用实际native BacktestEngine、VirtualClock、Catalog和request_bars(update_subscriptions)：恢复前720个一分钟输入，再继续721条，日线OHLCV及双时间戳与连续1441条完全一致。实际native nanosecond字段不改。Python datetime仅精确到微秒，因此工作Catalog用同一组微秒对齐的覆盖边界（write_bars start/end）包住原始行，请求同边界，避免纳秒边缘触发Binance REST补取。Catalog只在/tmp，原始Bar字段与顺序逐项校验。

Native聚合按minute.ts_init推进历史clock与builder，不按ts_event分桶。daily发布后晚到的前一日最后一分钟（ts_event在昨日、ts_init在今日）属于新bucket；检查按ts_init，不因市场事件日期拒绝。未经验证的乱序/相等ts_init、跨daily bucket、跨未观察funding settlement仍拒绝。首个被跳过的日线边界未被实际daily观察承接时也拒绝。无partial但已有daily观察时，恢复不能再次skip首桶；waiting point尚无聚合器，可以跨午夜继续等待原input start。

新协议封存用events/native.jsonl.gz替代按日parse/dump编码，保留完整原始字节（含半行），gzip mtime=0；不双存journal。manifest字节切点只能对解压原始prefix核hash，不能拿UI已解析事件重编码验证。current及实际used的RDB/manifest只在运行目录里供未封存的恢复使用，封存不存（#5806：封存后的运行不能续跑，没人读回）；临时Redis工作文件和历史Catalog均在/tmp。此编码决定经独立存储评审通过。

当前EMA新源码仍仅在/tmp。额外独立评审将on_save缩到plan/halted/risk_not_ready；stopping只断言false，sequence由同strategy/iid native orders tags最大plan序号派生（save核等，on_start派生；on_load不可重入读取NativeStrategy属性）。Native EMA与风险向量由原始external warmup和原顺序native_daily确定性重建，不保存派生读数副本，也不为hashlib放宽source import拒绝。固定参考方差在原external边界计算。ema_hooks_probe.py通过旧/新观察状态、恢复后下一次原生EMA更新与参考方差核对；仍待CI镜像下orders/fees/funding/account与实际Paper整体验收。


## CI 候选与首次镜像验收

PR #2207 已创建，首个提交43f6d16e4的全部CI检查通过。对应runtime digest为sha256:51d2eca20e2e690cb211bd0144314148f43f4ac3670e4f75050855830e1bf17e。该镜像在--network none、只读root、drop ALL capabilities、普通用户、只读inputs与单一reports写挂载下，实际启动随镜像携带的Redis，完成首次带仓暂停并生成有效原件；不是外部Redis替代测试。后续完整恢复/配对仍在验收。

本地必跑unittest suite通过831项（565.974秒），追加变更的聚焦测试另跑；ruff/mypy通过，前端TypeScript/规则检查/80测试与build通过。额外关闭一个timer漏洞：只检查当前timer_names不够，已经触发的一次性用户timer可能被恢复on_start再次创建。因此协议记录是否曾注册用户timer，曾注册者不发布point；内部HOLD直接走native clock，不被误标。此标记仅在内存，不能新增一项“恢复已触发timer”的存储机制。

## 实际 OS 信号边界

正常调用request_stop的探针不能替代Docker SIGTERM。固定rc7的run()自己监听SIGINT/SIGTERM并直接initiate_shutdown，可能绕过Paper recorder排空；run_async虽然由host拥有signal，却明确拒绝带cache database的node。故用标准POSIX进程集成：模块入口在导入Nautilus或生成worker之前屏蔽SIGINT/SIGTERM及私有wake信号；一个sigwait线程同步收信，只request_stop，由recorder完成drain和handle.stop。采用sigwait而非sigtimedwait以兼容macOS；wake信号退出线程并恢复调用者mask。Redis子进程由独立Python exec入口清除继承的mask，避免其正常关闭被屏蔽；不使用多线程进程中不安全的preexec_fn。不改Nautilus源码、不更换框架构建。真实OS信号与native container验证通过后才启用。

## 最终配对与生产验收（2026-11-06 04:25 UTC）

- #2207 合并为 `c4853abb6ee0ce0aabb8f10d99677e16e3debd4d`；该 head 的全部 PR CI 及合并后的 main CI 通过。此前本地全套831测试、追加聚焦测试、ruff/mypy、前端80测试和build通过。
- 隔离 Dolt 的 BTC/ETH、2026-10-01 至 11-01 配对：旧 runtime/旧 source、恢复 runtime/旧 source、恢复 runtime/新 source 三条路径的 native reports 语义比较均零差异，audit/integrity通过。8 orders / 8 fills / 4 positions / 187 account rows，fees 58.80059145、funding 73.82713559、final balance 100372.06924414 完全相同。这是工程行为保持证据，不是独立盈利验证。
- 最终 PR 镜像 `sha256:bd22ba2eb2a766ba27fde9c0f9d7801b037bca4c25d708a78023a78c88915ebf` 在无外网、只读root与内置Redis环境完成实际 OS SIGTERM 带仓暂停、磁盘加载和平仓；恢复与不中断余额均100003.95800000 USDT，费用0.020 + 0.022，runtime failures=0。EMA hooks/日线原生历史路径通过。半行尾部、曾触发用户timer、仍有ACCEPTED工作单均拒绝发布可恢复切点并保留原件。
- 新源码以 CLI 追加发表 `ema-entryvar@3`，parent @2，SHA256 `c250a30263f534ed8d439b0ef6ed004ab701e415f282e09d431bdf4e8ebd34b2`。@2 不改，不复制其研究资格或历史收益。
- 部署仅更新 ide/paper：IDE digest `sha256:ff181543edeefb1a47232debfbd68cd9478fa9d44aa95c85532a8fa29f5fd220`，service digest `sha256:e57623d4046b7470edcd174793d5e39b124f80bde6aa6bcdd6404584a9521d2f`，均核对 revision=c4853abb6。ledger/market-import未重启。
- run 7 停止前空仓无挂单，正常STOP封存：fills=0、final equity=100000、exit=0、reasons=[]。新 run 8 / BTCUSDT 明确使用新账户，runtime `ghcr.io/qoeop/trade-runtime@sha256:40dedf763163e20538fefe884ac18d06376db4306de43bd8aabaf9812155bfaa`，market commit `20261104000000000000000000000000`。不追认为旧 run 6 的持仓延续。
- 生产 runner `3f6415528fe2` 经受控 Docker SIGTERM 正常退出，后台自动恢复同一容器。原journal prefix逐字节相同，started=1、resumed=1，launches为start/resume，checkpoint hash校验通过，无STOP文件。等待阶段原 input_start=2026-11-07 00:00 UTC 保持不变；该验证不是已有真实持仓的生产恢复证明。
- 原始证据仅在 `/tmp/paper-native-recovery-probe/`：`parity/acceptance-summary.json`、`ci-acceptance-v3.json`、`production-acceptance.json`。授权的6个测试Redis容器与隔离Dolt服务已清理/停止；数据库目录、脚本、结果和镜像保留。固定IP服务器仍是后续工作，未采购或开通。

## 未成交订单的回读不比 liquidity_side（2026-11-13）

用户答"都同意"，授权放宽回读检查的这一项。

起因：多合约 Paper 探针在 04:18 存下一个切点后，每次空仓保存都被拒，报 native cache readback differs from the owner。在 rc7 运行镜像里做原生探针（Sandbox LiveNode 接 Redis 缓存，比较属主缓存的 `NativeCache._native` 与 FIFO 标记之后的 `load_all()`），查明原因：

- Sandbox 给挂着的限价单设 `liquidity_side=MAKER` 时不发事件；
- Redis 按事件列表重建订单（`OrderAny::from_events`），在成交之前一直是 `NO_LIQUIDITY_SIDE`；
- 所以一张限价单只要没成交就结束（过期或撤单），之后每个切点都会被拒。对冲持仓和 Sandbox 自动撤掉的只减仓止损都能原样读回。

决定：从未成交的订单（`filled_qty` 为 0）比较时不比 `liquidity_side`。已成交订单的 `liquidity_side` 和其余字段照常比较。修复见 #2882。


## 恢复后的仓位号（2026-11-15，发现 20261114-33）

用户 2026-11-15 授权修复。原因：Paper 的 Sandbox 执行客户端按默认 `use_position_ids=True` 建立，挂着的限价进场单（含 GTD）在 HEDGING 下的仓位号由撮合引擎生成，形如 `BINANCE-<合约序号>-<计数>`。计数每个进程从 0 起，合约序号按各合约撮合引擎首次建立的顺序、即各合约数据先到的顺序；恢复后新成交的仓位号撞上缓存里的旧仓位号：撞到另一个合约的仓位，执行引擎记 `Cannot apply fill … instrument_id mismatch` 并丢掉成交，进场单一直停在已接受；撞到同合约的已平仓位，记 `Received fill for closed position … archiving closed cycle`，仓位号被复用、旧仓位记录被顶掉。市价进场的仓位号本来就由执行引擎生成（`P-…`），不受影响。上游在 rc8 修了这个缺陷；升级 Nautilus 不在本次范围内。

修法：Paper 的 Sandbox 设 `use_position_ids=False`，与 Live 的执行客户端一致，仓位号全部由执行引擎生成并存在缓存里。这是 Nautilus 已有的配置，没有新增或改动任何拒绝。回放一侧不动，仍用默认值；二者只在仓位号上不同，订单、成交、手续费、仓位、账户相同（同输入进程内对照，以回放的 `add_venue` 为底，仓位号取真与假各跑一次：orders 18、fills 12、positions 6、account 37 行，除各类 ID 外逐列相同）。依赖仓位号的消费者都只在同一次运行内部用它：封存审计按运行自己的事件核对覆盖，`paper compare` 与 `replay/comparison.py` 在各自一侧用仓位号分组、查资金费，配对时屏蔽仓位号。

另一条没改的事实：恢复后撮合引擎的 venue 订单号计数同样从头数，每次新单运行器日志有一条 `Generated venue order ID conflict`（ERROR 级），原生逻辑跳过冲突号，不覆盖旧订单，见上文“published API 持仓原生配对测试”。

没选另一种修法（新增 `PAPER_RECOVERY_UNAVAILABLE` 拒绝）：Sandbox 本就有这个配置，改用它即可让恢复在这类运行上正确，不必拒绝。


## 缓存进程中途死掉（2026-11-15，发现 20261114-34）

用户 2026-11-15 授权修复（新增存活检查与结束原因）。每个 Paper 运行都带一个 runner 容器内的 Redis 子进程（`engine/paper_redis.py`），不论源码有没有声明恢复协议。2026-11-15 在隔离 Paper 库、当前 `main` 的执行镜像上杀掉运行中的这个子进程，两种源码各实跑一次：

- 声明恢复协议的源码：下一次 `try_cut`（每个回调之后一秒）里读回抛 `RuntimeError: broken pipe`。`try_cut` 只接 `Refusal`，异常从定时器回调里出去；此后事件日志不再前进，检查点不再更新，`STOP` 文件无人响应，容器仍在运行。运行器网络的接收字节仍在涨（行情仍被读进来，约 1.3 KB/s），所有 Python 线程都停在 futex 上：数据到了，回调不再执行。`paper stop` 用了 93 秒，靠 SIGKILL 收场，封存 `complete`、`reasons []`、`stop_reason KILLED`。
- 没声明恢复协议的源码：`cut` 在到读回之前就以 `Refusal` 返回，没有异常；节点照常处理行情、照常进场成交，只是原生缓存的写全部丢了。`paper stop` 的 STOP 文件被处理、概要写出，但 `node.dispose()` 不返回（rc7 默认连接参数：20 秒超时、100 次重试，关闭时等写任务重试完），用了 92 秒，被强杀，封存 `RUNNER_EXIT_NONZERO`。

处置，三件互相独立：

1. 读写两侧用 Live 同样的快速失败参数（`NATIVE_CONNECTION`：超时 1 秒、不重试），死掉的缓存立即读写失败，`dispose` 不再等重试。
2. 运行中每秒检查缓存子进程：进程已退出，或 `PING`（每次等 2 秒）连续至少 5 次、跨至少 30 秒不答（用户 2026-11-21 放宽，之前是一次 2 秒不答就结束；主机卡顿造成的短暂未应答只记进 runner 日志，期间丢的写由检查点回读发现），运行以 `PAPER_CACHE_UNAVAILABLE` 结束：事件日志记一条 `refusal`，停止序列照常（撤单、写概要，持仓留着），封存 `reasons` 里有 `REFUSED:PAPER_CACHE_UNAVAILABLE`、`STOPPED:PAPER_CACHE_UNAVAILABLE`，状态 `complete`。检查不写任何键，检查点的 RDB 里仍只有 Nautilus 自己的键。守护进程只对暂停和没有概要的中断续跑，这个结束有概要，所以只封存。
3. `try_cut` 接住切点路径上的任何异常，非 `Refusal` 的转成 `PAPER_RECOVERY_UNAVAILABLE` 的推迟，同一条消息只打印一次；不再有异常从定时器回调里出去。

已知的限度：检查是节点线程上的定时器。若节点线程自己因别的原因停住，检查也不会运行；本次查清的触发原因（定时器回调抛异常）已堵上，别的停住原因没有观察到。
