# Dolt 服务进 compose，首次启动自己建好（2026-10-29）

状态：已实施（`deploy/compose.yaml` 的 `ledger`，`ledger/service.py`、`ledger/first_run.py`；用法见 [`deploy/README.md`](../../deploy/README.md)）。市场库后来改为市场目录文件；服务器后来用 amd64 与 rootful Docker（见 [`deploy/remote/README.md`](../../deploy/remote/README.md)）。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/ledger-compose-service.zh.md)。

用户 2026-10-29：“服务器上一条 `docker compose up -d` 就起整套。”

## 4. 仍有效的设计理由

### 4.2 数据放在哪

- 服务目录、配置目录和备份目录在容器里挂到与宿主机相同的路径，这样 `service.json`、配置文件和 `DOLT_BACKUP` 的 `file://` 路径在各处指同一个东西。
- **`data` 一律放命名卷**：Dolt 的文件锁过不了 virtiofs。容器里的服务占着经 bind 挂载的目录时，宿主机上照样能再起一个服务并直接写，容器里看不到。bind 挂载与命名卷的性能没有差别（100 万行写入 7.3 秒）。
- 关掉 Dolt 的使用事件：它会在命令结束后另起后台进程往 home 里写，把失败自举清空的目录重新写满。

### 4.3 首次启动与每次启动

- 只有服务目录、数据卷和配置目录都没有文件时才自举；否则没有 `service.json` 就拒绝，什么也不动：自举绝不在别人的数据上动手。失败时只删这次自举自己建的东西。
- `service.json` 没有 `socket` 就说明服务归 compose 管，不另加键；`ledger service stop` 对它拒绝 `SERVICE_MANAGED`。
- 每次启动核对提交测试组、库是否齐、schema 版本，任何一项不对就不起服务，什么也不改。
- 健康检查用 `ledger service check`，不用 `status`：后者读不到也退出 0。

### 4.7 一个部署只有一个活动账本

同一个 DoltHub 仓库只能有一个写者。发布检查能挡住分叉，但被挡住的写入会一直留在本地发不出去。换机器按搬家做：旧处最后发布一次，`docker compose down`，新处 `up` 从 DoltHub 自举。

## 5. 用户授权（2026-10-29 按推荐批准）

1. **root 开放给网络连接**：建 `'root'@'%'`，口令与 `'root'@'localhost'` 相同，加分支控制 `('%', '%', 'root', '%', 'admin')`。端口只发布到宿主机回环地址，口令只在 0600 的 `service.json` 里。原因：Dolt 跑在容器里时，别的容器和宿主机连进来都不是 `localhost`。另建专用管理账户改动更多，安全上没有区别，不采用。
2. **本机切换**：已完成；2026-11-11 起这条路径作废（用户“全部授权”，T-6），账本由自举建成。
3. **新增和收紧的拒绝**：`SERVICE_MANAGED`、每次启动的核对、自举的各项拒绝。
4. **DoltHub 密钥目录**由 `.env` 指定，只有 `ledger` 容器挂它；与 `ledger publish --remote` 读 `~/.dolt` 是同一份东西、同一种读法。
5. **服务器选型**当时批准为 arm64 加 rootless Docker，后来没有采用。在 rootful Docker 上，能建容器就等于拿到主机的 root；在 rootless 上止于那一个普通用户。装 Docker、配 rootless 属于主机配置，要单独问。

不做：多个部署共写一个 DoltHub 仓库；自己写进程管理或部署工具。
