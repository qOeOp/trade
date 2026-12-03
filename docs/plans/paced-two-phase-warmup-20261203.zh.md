# 分批两段式预热：让 Paper 和 Live 能启动几百个合约

日期：2026-12-03。问题：#4143。用户选定方案："Paced two-phase REST"。设计经一次独立评审后修订（评审意见见第 6 节）。

## 1. 问题

2026-12-03 在隔离 Paper 库上试了 `cs_funding_carry_pool@20`（每个合约 `WARMUP = {"1-DAY": n, "FUNDING": 9}`，订阅资金费率）：

| 合约数 | 结果 |
|---|---|
| 209（单独跑） | 读了 220 次预热数据后被 Binance 按 IP 限流（429），T + 45 s 时 `WARMUP_TIMEOUT` |
| 518 | 不到一分钟 runner 崩溃：每个合约开一个预热线程，超过 `--pids-limit 256`（"can't start new thread"） |

原因有三：
- 所有合约的读取都挤在 T + 15 s 到 T + 45 s 之间。
- klines 请求固定带 `limit=1500`（Binance 权重 10）。
- `fundingRate` 和 `fundingInfo` 每个合约各读一次，而这两个端点共用每 IP 每 5 分钟 500 次的限额。

## 2. 设计

全部改动都在 runner 内（`engine/`），Paper 和 Live 共用。replay 不读 REST，不变。

**资金结算整池共读。**
- `fapi/v1/fundingRate` 不带 symbol、带时间窗口时，一次返回所有合约在窗口内的结算。2026-12-03 实测：3 小时窗口返回 845 行、822 个合约，内容与按合约查询的记录相同。
- 进程内的 `FundingTable` 按时间分页读取窗口 [at − count × 8 h − 1 h, at + 1 min]，每页最多 1000 行，下一页从上一页最后的 `fundingTime` 开始并去重。各合约从这张表里取自己的结算。
- `FundingPending` 重试时只补读表尾（从已知的最新整点前 1 小时起），多个合约的重试合并成一次读。
- `fundingInfo` 每个进程只读一次，然后缓存。
- 结果：整个 pool 的资金结算只要十几次请求，不再随合约数增长。`follow` 和"T 在整点时补读本小时结算"的规则保持不变。

**按需且分块的 kline 请求。** `klines.bars` 每次最多请求 499 根（权重 2）。需要的根数少于 100 时用对应的 `limit`（权重 1）。读一天的 1 分钟线从权重 10 降到 6，读日线历史从 10 降到 1。

**限速器 `engine/rest_pace.py`。** 进程内唯一，按 REST 主机分开（Live 的 demo 与正式环境各算各的）。`klines.get_json` 发出请求前先取额度：
- `fapi/v1` 的权重：每分钟滑动窗口 1 200，即 Binance 每 IP 2 400 的一半，余量留给同一主机上的其他 run。klines 按 `limit` 计权重，其他端点按 Binance 公布的权重计。
- `fundingRate` 与 `fundingInfo`：每 5 分钟 250 次（Binance 是 500）。
- `futures/data/*`（metrics）不限速。它的限额是否按端点计算还没核实；减半可能让 Paper 和 Live 比 replay 系统性地少行。
- 额度不够时，读取线程等待。`binance_ban` 的封禁处理不变。

**固定线程池。** 一个进程内的 `ThreadPoolExecutor`（8 个线程），代替预热和 metrics 的"每个合约一个线程"。状态里的 `thread` 换成 `Future`。线程数不再随合约数增长。

**两段式。**
- 第一段（预读）：runner 加载 source 之后、确定 T 之前执行，阻塞到读完为止。
  - 先用暂定的 T₀ = `start_at(now)` 算出每个合约的请求区间，然后读截止点 C 之前的 kline 原始行，以及整池的资金结算表。C 为预读开始时刻减 `SETTLE_NS` 后向下取整的分钟。
  - 原始行留在进程内缓存里，不转成 bar，因为合约精度要等节点启动后才知道；也不写 Catalog。
  - 预读只是尽力而为：网络错误或数据不足都只留下空缺，不产生拒绝。是否拒绝仍由第二段按原规则决定。
- T：预读结束后才取 T = `start_at(now)`，和今天一样是"至少 30 s 后的整分钟"。
- 第二段：在 T + `SETTLE_NS`，按真实的 T 算请求区间。缓存覆盖的部分直接用，其余部分（通常只是 (C, T) 的几分钟，权重 1）现读。然后在合并后的完整区间上一次性转成 bar、写 Catalog，并做原有检查：bar 齐全、升序且相邻，与写入的完全一致（`_same`）。
  - 资金结算从表里取，`FundingPending` 时补读表尾。
  - 截止时间仍是 T + 45 s。
  - 如果预读期间跨过了日界或桶界，或者 Paper 恢复带了 `since`，第二段会把缺的部分补读完整，只是读得多一些。
- Paper 恢复走同一流程：先预读，再由 `Session` 确定 `warm_at`。`read_downtime` 只涉及有挂单的合约，仍在第二段读。

## 3. 不变的东西

- source 收到的历史 bar、资金结算和顺序不变：同样的 Binance 数据，只是分两次读、合并后一次写入。
- `WARMUP_TIMEOUT`、`WARMUP_INSUFFICIENT`、`WARMUP_NOT_ADJACENT` 的条件和截止时间不变。没有放宽任何拒绝：预读的失败不会产生拒绝，拒绝只由第二段在完整区间上判定。
- replay 路径（`fetch is None`）不变，配对回放不受影响。

## 4. 已知代价

- 启动更慢：518 个合约的预读约需 3 分钟（每个合约约 7 权重，每分钟 1 200 权重）。T 相应后移。
- 月末：`paper start` 按当前时刻检查成员资格，runner 按 T 检查（#4115）。预读把两者的间隔从约 90 s 拉长到几分钟。
- 多个 runner 之间不共享限速。同一主机同时启动两个大 pool 时仍可能被限流，由 `binance_ban` 兜底。

## 5. 验收

- 单元测试：
  - 限速器的窗口和按主机分开；
  - kline 分块与 `limit`；
  - 资金结算表的分页、去重和补读表尾；
  - 预读缓存与第二段合并后，结果与一次读完相同；
  - 线程池复用。
- 离线：`tests/live_loopback/` 通过。
- 实测：在隔离 Paper 库上用 `cs_funding_carry_pool@20` 跑 209 和 518 个合约，越过预热并收到实时 bar；同时用 `docker stats` 记录 runner 内存，据此重新拟合 `paper/runs.py` 的预留公式。

## 6. 评审意见与处理

| 评审意见 | 处理 |
|---|---|
| 预读时没有合约精度 | 预读只缓存原始行，第二段才转换 |
| 恢复只走第二段，大 pool 会再次被限流 | 恢复也先预读 |
| 第二段和预读抢额度 | 预读完成后才定 T，两段不重叠；滑动窗口在 T + 15 s 时已有余量 |
| 减半 `futures/data` 会造成 Paper/Live 与 replay 不一致 | metrics 不限速，只改用线程池 |
| Catalog 分两次写，区间相接时报 `OSError` | 只在第二段写一次完整区间 |
| 第二段区间为空时误报 `WARMUP_INSUFFICIENT` | 检查在合并后的完整区间上做 |
| 按估计时长定 T 不可靠 | 改成预读完成后再取 T |
| 避开整点的规则 | 去掉，资金结算改为整池共读 |
| 已有问题：重试时整个 `fetch` 重跑 | 区间相同时可以重写，与本改动无关 |
