# 0.5.0 探针与计量（2026-11-21）

状态：历史记录，来自 [0.5.0 复判](https://github.com/qOeOp/trade/blob/74073c2c176f541117345b86e1c69727d074479c/docs/plans/rejudge-0.5-20261121.zh.md)。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/probes-0.5-20261121.zh.md)（含每个情形的经过和 D-090、C-023 的读数）。

## 结论仍在用的

- **C-005**：最近 15 个改技能的提交、248 个用例里，覆盖改动的用例 60%（宽口径 87%）在该 PR 里没改也没跑，超过 20% 的门槛，按 diff 选用例的脚本值得做（`.github/scripts/eval-cases.py`）。
- **C-025，不加 `--quotes-pool`**：675 个合约、18,603 个成员月的 aggTrades zip 合计 965 GB；全部导入外推约 870 GB、串行约 200 小时；只跟新月份每月约 19 GB、4.5 小时，几年后才够一个开发期。池上要 `quotes` 撮合**须先由用户定磁盘与主机**。
- **C-027，结算价未定**：160 个当过成员的合约已下架。公开来源能补 `PRE_CLOSE` 与 `CLOSE`，补不了 `InstrumentClose`（模块规则“不编价格”）：抽读的公告都没有结算价数字。币安规则说结算价是下架前 30 分钟指数价的均值，指数价归档仍在；用它算结算价算不算交易所公布的价格，**要先改生命周期规则，由用户定**。
- **C-172，决定（2026-11-22，收紧拒绝，由协调者在用户授权「需要我定的部份最后也是一样由你决定按推荐做」下决定）**：Paper 与 Live 一样在每笔入场时读 `fapi/v1/exchangeInfo`，对照运行市场日的条款；不一致或读不到时该入场不发出，记 `refusal TERMS_CHANGED` 并停止运行；只减仓单不读、照常发出。原因：运行中条款变化时，原来 Live 拒绝入场，Paper 照常交易。回放整段窗口只用一份条款快照，按设计不同，不改。
- **C-158 Live 回环夹具**（`tests/live_loopback/`）：下单、成交、对账都由 Nautilus 完成，夹具只扮演交易所。对冲模式平仓超量返回 -2022 是按只减仓拒绝设定的，没有真实币安的读数。没有 `/opt/trade/redis` 时用内存缓存，不证明持久化。
- **两条 `expectedFailure` 是回归闸门**：C-067（同一根收盘 K 线推两次）和 C-140（手动平仓或强平后 STOP，以 `unresolved` 结束），修好后去掉标记。当时还看到：合约改为 `SETTLING` 后 150 秒内运行没有反应，STOP 时平仓被 -4140 拒，留下仓位。
- **C-174**：`tests/engine/test_nautilus_behaviour.py` 锁定 rc7 的行为。没做：N2、N12、N13（Sandbox 一侧）、N7、M-05。
- **C-176**：磁盘写满、缓存进程被杀、主机休眠的探针在 `tests/live_loopback/test_host_faults.py`、`tests/engine/test_paper_cache_faults.py`。Paper 的休眠与 Live 的时钟偏移没有单独做。
- **B-74**：Live 每 10 秒一轮的 docker CLI 调用，本机每次约 24 ms，可忽略；生产主机没有量。
