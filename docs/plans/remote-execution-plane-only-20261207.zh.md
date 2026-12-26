# 远程主机只留执行面

状态：S1 至 S3 已实施（2026-12-07、12-08）。下一步把远程 Web 也撤掉，见 [remote-execution-removal](remote-execution-removal-20261220.zh.md)。取代 [remote-paper-data-split](remote-paper-data-split.zh.md) 里“云端只读研究展示”的那一半。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/remote-execution-plane-only-20261207.zh.md)。

用户 2026-12-07：

> 我只买的8G服务器也没钱扩充 我们是不是该考虑换架构了 大量服务放在本地吃内存 这都是些中断也没关系的服务 和远程服务器通过API接通的只有不能中断 长时间运行的部分 比如跑的paper 跑的live之类的

## 结论

不需要换架构，研究本来就在 Mac 上跑；要做的是删掉远程上重复的研究展示。

一个服务留在远程，要满足两条之一：它一中断就会伤到正在跑的 Paper 或 Live；或者它是 Paper、Live 的信任边界，结果必须由主机自己算，不能由写研究的那台机器提供。

## 已做的三步

- **S1 价格来源**：Live 控制读 Binance 公开的 `premiumIndex` 和 `klines`（`live/prices.py`），Live 页面不再依赖市场概览；每个 run 按自己的环境读，Demo run 用 Demo 的价格；只在有人读时每 10 秒读一次，60 秒没人看就停，超过 60 秒的价格不显示。中断或未决的 run 也可能持仓，所以也给价格。发布主机的 `TRADE_IDE_OVERVIEW` 为 0。
- **S2 只服务执行面**：`--execution-plane` 下研究图和它背后的读取、镜像同步一律回 409 `RESEARCH_ON_WORKSTATION`，不是空数据。启动 Paper 和 Live 用不依赖研究图的版本选择器。发布探针改用 `/api/lines`。主要收益是不再有研究图子进程 450–768 MiB 的瞬时占用，Paper 准入看不见这种占用。
- **S3 远程不起 Agent**：认证探针改探 `/api/paper/health`、`/api/lines`、`/api/live`。`trade-ide-agent` 卷原样保留，不读也不删。

发布时的探针都是审计检查，每去掉一个都要有替代，不能直接删。

## 内存（8 GB 主机，2026-12-07 实测）

v0.6.14 刚重启、没有 run 时可用约 5,620 MiB（v0.6.13 为 4,692）；容器运行久了会回落。当时准入是 `min(3584, MemAvailable − 2048)`：单合约 run 预留 640 MiB，209 个合约的全币池 2,304 MiB。按当时的数，全币池加 1 个单合约放得下；**两个全币池在这台主机上做不到，减重也改变不了。** Paper 预算后来按主机现算（`paper/memory.py`）。

准入只在启动那一刻读一次 MemAvailable，之后的瞬时占用（一轮导入、每日对比、按钱包重放）它看不见，会把 runner 推进交换区。

## 仍在用的理由

- **比较和对账留在哪里**：如果改用 Mac 推过来的市场文件，写研究的机器就能自己评判 Paper 与回放是否一致，`LIVE_PAPER_UNRECONCILED` 就失去作用。这一条后来由所有者改定：挪回本地，远程 Live 另加口令（[产品分发 9.3](product-distribution-20261208.zh.md)）。
- **不让 Mac 推候选包**（当时）：包由写研究、跑 Agent 的同一台机器组装，主机要么无条件信它，要么回 DoltHub 核对。镜像不是新的保护，只是不放松现有的。这一条同样由 9.3 改定。
- **不调 Dolt 的上限**：约 500 MiB 的常驻和上限无关，被杀会连带 Paper 的写入。
- **不把 Paper 库拆成第二个数据库进程**：多一个进程反而更费内存。
- 新的比较容器要有自己的上限，并写明峰值。Paper 库和 Live 私有根不进账本、DoltHub 和 Git。

## 当时留给用户、没有记录回答的

| # | 决定 | 建议 |
|---|---|---|
| D2 | 主机的 `TRADE_MARKET_IMPORT_MEMORY` 是否按一轮实测峰值下调（运维配置，属于收紧上限） | 实测后下调 |
| D3 | S2、S3 之后发布候选变小了，是否把 `RELEASE_MEMORY_MIB`（发布余量，同时也是 Paper 的主机余量）按实测从 2048 MiB 下调 | 先不动，S3 实测后再提。这是放宽检查，需要授权 |
| D5 | S2 之后卡住的是 Paper 预算 `TRADE_PAPER_MEMORY`（3584 MiB，主机配置），是否按实测调高 | S2 实测后再定。它只放宽预算本身，主机仍保留 2048 MiB 的余量检查 |
