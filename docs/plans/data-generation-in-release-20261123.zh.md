# 数据代际随版本发布自动切换（2026-11-23）

状态：已实施（PR #3482，`deploy/generation.py`、`deploy/update.py`、`.github/scripts/release-generation.py`）。现行步骤见 [`deploy/README.md`](../../deploy/README.md) 与 [`deploy/remote/README.md`](../../deploy/remote/README.md)。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/data-generation-in-release-20261123.zh.md)。

仓库与分支的安排、切换的触发和建库同日由 [`version-line-branches-20261123.zh.md`](version-line-branches-20261123.zh.md) 取代（一个研究仓库；升线即换代，schema 没变也换；不再有 `-g<N>`、API token 和建库），其中的分支安排又由 [`main-is-the-ledger-in-use-20261123.zh.md`](main-is-the-ledger-in-use-20261123.zh.md) 取代（`main` 始终是在用的账本，旧线归档为同名分支）。

## 用户决定（2026-11-23，本设计的授权）

所有者发布任何版本只做一件事：`gh workflow run release.yml -f version=X.Y.Z`。

1. 代际由代码决定，不由人决定：一个版本的数据库 schema 代际（`ledger/db.py` 的 `SCHEMA_VERSION`，以及同一 Dolt
   服务上 Paper 库的 `PAPER_SCHEMA_VERSION`）与正在运行的不同，就是代际切换；否则账本不动。发布工作流拒绝不相称的
   版本号：0.x 时，相对上一个发布标签改了 schema 代际的补丁号升级（0.5.1→0.5.2）被拒，必须升次版本号；1.0 起必须升
   主版本号。
2. 所有者启动 `release.yml` 就是随后自动化建立并切换活动账本的授权（AGENTS.md 那一行写明这个例外，其余不变）。
3. 旧数据归档（同一文件系统内改名进归档目录），只保留上一代的归档，更早的自动删除。Mac 与服务器同一规则。
4. Mac 一侧仍由 Agent 运行 `deploy/update.sh`（Paper 空闲时的常设授权），不加 launchd 定时器。所以 update.py 在目标
   版本的代际与 Mac 账本不同时自己完成切换。
5. 服务器在代际切换时不失败、不等人：等到 (a) 新一代的公开 DoltHub 副本有数据（Mac 已发布）且 (b) Paper runner 与
   Live 都空闲（Live 永不被自动停止），然后停 ledger 与 market-import、归档、用该版本自己的定义起服务、检查，并在同一
   或下一个 tick 继续发布。等待期间发一条 Telegram 通知，同现有的等待。（Paper 运行自 2026-12-01 起由切换自己停并封存，见下。）
6. 每一代的 DoltHub 仓库名由代码推出（基名加 `-g<N>`），不再每代改 env 文件。（同日取代，见上。）
7. 不为验证去建 DoltHub 仓库或推送任何东西。

## 2026-12-01 修订：切换自己结束旧一代的 Paper 运行

v0.6.0 发布时服务器一直在等运行中的 Paper 运行，每次升线都要所有者手动停。所有者对“升线时，切换自己暂停并封存旧一代的 Paper 运行、随旧账本一起归档、不再等所有者”答复「要改的」。暂停后跨切换再恢复做不到：候选与记录都在被归档的那一代里，0.x 也不保留跨版本兼容，所以结束就是封存。

- 用产品已有的 Stop 路径，不加新机制。服务器在其余条件都满足之后才去停，免得新线还没发布就停掉运行。Live 依旧只等不停。
- 同一线的补丁更新不碰 Paper 运行（工作站自 2026-12-12 起「同线内升级不停运行」）。

## 仍有效的理由

- **市场目录**的代际是成员规则 `universe.RULE`，只随新线提升；没变就不归档、不重建。例外是 `directory.REBUILT_LINE` 指定的线（0.7，#5095）；跳过这条线的部署保留旧市场。`TRADE_MARKET_ARGS` 是部署的范围设置，与代际无关，不动。
- **探测 DoltHub 只认明确的答复**：把未知答复当成空库，账本首启就会失败。
- **归档只用 `os.rename`**，只挂 `$TRADE_DATA` 一个挂载并比对 `st_dev`：跨挂载改名会变成复制。卷先打包落盘才删，因为 Paper 库也在卷里。`prune` 只删本代码命名格式的其它归档，不碰旧手工清单留下的 `/srv/trade-archive`。
- **每个 tick 只走一步**，使每步远在发布单元的超时（75 分钟）之内。日志在任何恢复之前先续做：恢复会解冻 Paper、读已删的账本容器。
- **切换后回滚从宽**：旧版本读不了新账本，所以失败的发布回滚时不等它答健康，仍标记失败。
- **拒绝都在 env 文件写新镜像之前**；旧账本发布失败一律拒绝，否则之后本地归档不可删。
- 切换等待期间，旧线镜像看到 `main` 被新线替换是预期的，不发“origin 历史在别处被改”的通知；切换自己停掉的服务不报不健康。
- 不加账本字段：`generation.json` 是部署状态，不是研究数据。
