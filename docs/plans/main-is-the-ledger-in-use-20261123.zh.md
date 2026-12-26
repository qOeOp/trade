# DoltHub 的 `main` 始终是在用的账本（2026-11-23）

状态：已实施（0.5.4；`ledger/publish.py`、`deploy/generation.py`、`shared/version.py`）。取代 [`version-line-branches-20261123.zh.md`](version-line-branches-20261123.zh.md) 的分支安排；[`data-generation-in-release-20261123.zh.md`](data-generation-in-release-20261123.zh.md) 的切换步骤照旧。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/main-is-the-ledger-in-use-20261123.zh.md)。

## 所有者决定（2026-11-23，本设计与其中远端改写的授权）

1. DoltHub 研究仓库的 `main` 始终是在用的账本（生产用 `main`）。
2. 升线（如 0.5.x → 0.6.0）时按此顺序：当前账本照常发布到 `main`；把远端 `main` 推成以旧线命名的归档分支
   （`v0.5`），核对它的头等于 `main` 的头；只有这之后，才把远端 `main` 强制替换为新的空账本（无关历史）。所有者授权
   每次升线都这样改写已发布的 `main`，前提是归档分支核对通过。归档分支此后永不改写、永不删除。补丁版本沿用 `main`。
3. 本地分支在所有地方仍叫 `main`；推送是 `main:main`；镜像与首启只取 `main`。
4. 线的身份不得是账本里存的字段、表或列；建议用 Dolt 标签（如 `line/v0.6`）。如果没有存字段就做不成，停下来报告。
5. 服务器等到：远端 `main` 属于目标线且有数据、旧线的归档分支存在且含旧镜像的头、Paper/Live 空闲；然后归档并重新
   镜像 `main`，不合并历史。
6. 0.5.4 的一次性过渡自动完成（已完成）；其中远端分支 `v0.5` 只有在 `main` 核实含有它的头之后才删除。不碰 `vincent/trade-research-g2`。
7. AGENTS.md 只改切换例外那一句：点明升线切换在核对旧线归档分支之后改写 DoltHub `main`，授权来自所有者启动发布
   工作流。

## 规则与理由

- 线是根提交上的标签 `line/<线>`，是 Dolt 引用，不是存储字段。`main` 的历史里恰有一个线标签才算数：多于一个拒绝，没有则为“无线”。写账号不能打标签。
- 先推标签再推 `main`，远端 `main` 不会以无标签状态出现。
- 归档从不强推，推后取回核对；中断后重来是无操作。推送“成功”却落在别的提交上由核对拦下（有测试）。
- 读线按“哪个 `line/` 标签的哈希在 `main` 的历史里”：按 `commit_order = 1` 走全历史在 DoltHub API 上超时。
- 所有者日后若在 DoltHub 给 `main` 设禁止强推，升线的替换会以 `PUBLISH_FAILED` 停下，`main` 不变，归档分支已在。
- 不做强推前再取一次 `main` 的租约检查：Dolt 没有 `--force-with-lease`，再取只把窗口缩短几秒，也挡不住强推之后的提交。

## 接受的剩余风险

- 归档核对与强推之间，别处若推 `main`，强推会覆盖它；这些提交仍在推送者本地。有人违反 AGENTS.md 在别处首启更晚线的活动账本时，旧账本之后的发布被拒（`PUBLISH_REJECTED`），那些提交只留在它本地。
- 同名标签推送不带 `--force` 也会覆盖远端（重做升线时正是需要的）。
