# 分批两段式预热：让 Paper 和 Live 能启动几百个合约

状态：已实施（#4143 已关闭，`engine/rest_pace.py`、`engine/warmup_read.py`）。用户 2026-12-03 选定方案："Paced two-phase REST"。当时要求的 209、518 个合约实测，结果没有在仓库里核到。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/paced-two-phase-warmup-20261203.zh.md)。

**问题**：209 个合约读了 220 次预热数据后被 Binance 按 IP 限流（429）；518 个合约每个开一个线程，超过 `--pids-limit 256` 崩溃。

## 决定与原因

- **资金结算整池共读**：`fundingRate` 不带 symbol 时一次返回所有合约（3 小时窗口 845 行、822 个合约，与按合约查询相同），请求数不随合约数增长。`fundingInfo` 每个进程只读一次。
- **K 线请求**每次最多 499 根（权重 2），少于 100 根用对应的 `limit`（权重 1）。
- **限速**，按 REST 主机分开：`fapi/v1` 每分钟 1,200 权重，是 Binance 每 IP 2,400 的一半，余量留给同机的其他运行；`fundingRate` 与 `fundingInfo` 每 5 分钟 250 次（Binance 500）。
- **固定 8 个线程**，不随合约数增长。
- **两段式**：第一段在定 T 之前读完历史，只是尽力而为，**失败不产生拒绝**；读完才取 T（按估计时长定 T 不可靠）。第二段在 T + 15 s 按真实的 T 补齐，在完整区间上做原有检查，截止仍是 T + 45 s（后来多数情况放宽到第一根实时 K 线到来时，见 [运行时契约](r1-runtime-contract-20261110.zh.md) §5）。`WARMUP_TIMEOUT`、`WARMUP_INSUFFICIENT`、`WARMUP_NOT_ADJACENT` 的条件都没有放宽。
- 第一段只缓存原始行：合约精度要等节点启动后才知道；Catalog 不接受区间重叠的两次写入。
- **提前订阅分钟线**：Nautilus rc7 每 300 ms 才发一条订阅、每连接最多 200 个流，T + 3 s 才订阅会赶不上 T + 1 min 的分钟线。也不能简单提前：rc7 的缓存会跳过比最新一根更早的 bar。所以 T − 45 s 先把到 T − 1 min 的历史填进缓存，答复后再订阅。
- 回放不读 REST，不受影响。

当时 `futures/data/*`（metrics）不限速，因为减半可能让 Paper 和 Live 比回放少行；后来的上限见 [全池持仓量](metrics-pool-20261224.zh.md)。

## 已知代价

- 启动更慢：518 个合约的预读约 3 分钟。
- 月末：`paper start` 按当前时刻检查成员资格，runner 按 T 检查（#4115），间隔从约 90 s 拉长到几分钟。
- 多个 runner 之间不共享限速，同机同时启动两个大池仍可能被限流，由 `binance_ban` 兜底。
