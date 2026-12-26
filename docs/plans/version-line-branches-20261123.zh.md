# 一个研究仓库，一个版本线一个账本（2026-11-23）

状态：已实施。每个版本线发布为同名分支的安排同日由 [`main-is-the-ledger-in-use-20261123.zh.md`](main-is-the-ledger-in-use-20261123.zh.md) 取代；一线一账本、只取一个分支、不用 API token 与不建库的规则照旧。它取代 [`data-generation-in-release-20261123.zh.md`](data-generation-in-release-20261123.zh.md) 里“每一代一个仓库 `<基名>-g<N>`”的部分。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/version-line-branches-20261123.zh.md)。

## 所有者决定（2026-11-23，本设计的授权）

1. 只有一个 DoltHub 研究仓库 `TRADE_RESEARCH_ORIGIN`（不加后缀）。版本线在 1.0 之前是 `v0.<次版本号>`，1.0 起是 `v<主版本号>`。
   版本号规则：前一版本的账本不能再用时、且只在那时，升次版本号（1.0 前）或主版本号（1.0 起）；补丁版本共用其线。所以
   版本线 ⇔ 账本代际。线由 `pyproject.toml` 的版本推出，不由 `SCHEMA_VERSION` 推出。
2. 升线总是开一个新的空账本，即使 schema 没变：所有者可以只为从头重做研究（研究流程改进）而升线。因此只保留“补丁版本改了
   `SCHEMA_VERSION`/`PAPER_SCHEMA_VERSION` 就拒绝”这条发布规则；不加“升线必须改 schema”。换代的触发是“目标版本的线 ≠
   主机账本所在的线”。同一线内 schema 不同只可能来自没发布的 main 构建或发错的版本，部署拒绝（Mac）或等待并通知（服务器）。
3. 本地分支在所有地方仍叫 `main`。
4. 每次取数据只取当前线的分支，不带其它线的 chunk。
5. 不再建库：去掉 API token 路径；推送用已有的 `dolt login` 密钥。
6. 0.5.3 的一次性过渡（`-g2` 移到 `v0.5`）自动完成；DoltHub 上不删除、不强推任何东西，`-g2` 留给所有者处理。

## 仍有效的事实与理由

- DoltHub API 没有设默认分支的调用；默认分支只影响网页首先显示什么。
- `dolt clone --single-branch` 仍先下载所有分支的 chunk，所以首启用 `init`、`remote add` 和单分支 `fetch`。
- 线从数据读，不从账本容器的镜像版本读：容器缺失或更新的控制接手时，两者可能不符，会把旧线数据推上新线。有数据没容器就拒绝。

## 所有者需要知道的后果

- 每次升线，服务器的卷先打包进归档再删，新账本不读里面的 Paper 库；归档只留最近一代。
- `main` 渠道在版本号升线之前带着 schema 变更时，Mac 的 update 会拒绝。
- 发布工作流在打标签前就合并升线的版本号；这之后、打标签之前用 `main` 渠道更新的 Mac 会把新线真正推到 DoltHub。
