# IDE 直接读 compose 里的 ledger 服务（2026-10-30）

> 2026-12-26 精简；原文：[ide-reads-ledger-service.zh.md](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/ide-reads-ledger-service.zh.md)

状态：已实施（`ledger/service.py` 的 `<readers>/service.json`、`deploy/compose.yaml`）。用户 2026-10-30 批准全部五条授权点。

原来 IDE 从 DoltHub 克隆一份自己的副本（约 56 GB），每 5 秒拉取，页面落后于写入，远端历史被改写时还要人手修。这份副本保存的东西别处都有，所以去掉。

## 用户定的约束

- IDE 只拿只读账户；IDE 碰不到写入；旧卷先留着，不删。

## 理由

- **reader 文件由 ledger 服务写**：哪些密码进 IDE 容器，要由写 `service.json` 的进程决定。让 IDE 自己筛，它就得先拿到含 root 密码的完整文件。
- 放命名卷而不是宿主机目录：目录不存在时 Docker 会以 root 建它，以 `TRADE_UID` 运行的 ledger 就写不进去。
- 没有给 IDE 单独建 reader 账户（可单独吊销）：要改自举流程和账户的生命周期，现有 reader 已足够只读。
- 配置里 `kind: null` 让命令行从 IDE 永远不发布；加上文件里没有 writer，是两道独立的拦截。
- 页面看到的是活动账本的 head，不再是 DoltHub 上已发布的状态；只在发布失败时两者不同。

## 只读账户的边界（Dolt 2.4.2 实测）

- 写数据、改表、Dolt 过程、权限全部被拒。
- **但 reader 能执行 `SET GLOBAL` / `SET PERSIST`**，改动对管理员会话也生效（验证组、`read_only`、`max_connections`）。`ledger sql` 当时只看开头的词，
  会放过可执行注释 `/*! … */`，已改为拒绝（#1913）。
- reader 能用 `INTO OUTFILE`、`LOAD_FILE` 读写服务器上的文件，包括含 root 密码的 `service.json`。用户 2026-10-30 批准两层都修：
  `secure_file_priv` 设成不存在的目录，`ledger sql` 也拒绝这几种语句。
- 每次连接都读验证组，不是 `commit` 就拒绝（`COMMIT_CHECKS_DISABLED`）；市场导入在提交前再查一次，因为导入可能长达数小时。
- **剩余风险**：拿着 reader 密码直连的人仍能改全局变量让服务拒绝服务。所以 IDE 容器里能接触 reader 密码的只能是产品命令行；
  **不给 IDE 加任何直连 SQL 的入口，谁要加，先重新评估这一节。**

## 授权点（2026-10-30 全部批准）

1. 收紧 `ledger sql`；2. 市场导入提交前再查验证组；3. 活动服务的 reader 密码交给 IDE 容器；4. 删掉 `PULL_FAILED`、`REMOTE_REWRITTEN` 和 `DOLT_PULL`
例外；5. 放弃单独部署 IDE 观察站（以后要，再给 ledger 加不用密钥的只读镜像模式）。

## 没做

- 删除旧卷 `trade-ide_trade-ide-data`：破坏性写入，要用户另外授权。
- paper 和市场导入改用 reader 文件；其他服务级变量（`read_only`、`max_connections`、`dolt_transaction_commit`）被改掉时没有人发现。
- root 的提交路径（`upgrade`、`init`、`--skip-verification`）不查验证组。
