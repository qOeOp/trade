# 远程执行主机撤掉 Web、登录、对外入口、研究副本与研究镜像：计划（2026-12-20）

[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/remote-execution-removal-20261220.zh.md)。

状态：E1 已合并（#5810）；E2 由所有者批准（2027-01-02，「都同意」，#6965），部署部分已实施，手机页面另一个 PR；E3、E4 未实施。每一步都有前提（第 3 节），前提满足之前不开始。主机上的改动都由所有者执行（第 6 节）。

上位设计：[`product-distribution-20261208.zh.md`](product-distribution-20261208.zh.md) 9.2、第 11 节第 5 步；[`ceremony-audit-20261212.zh.md`](ceremony-audit-20261212.zh.md) D1、D2、D5；[`remote-execution-ssh-20261220.zh.md`](remote-execution-ssh-20261220.zh.md) 第 8 节 E 行。所有者原话：

- 「不会再有部署的web服务了」（2026-12-08）
- 「两条都按建议」（12.17：研究类准入在本地、账户类在远程，远程 Live 每次启动要口令；ceremony audit D2 撤副本的前提）
- 「在远程主机上输入」（8.4：远程 Live 的交易所密钥在远程主机上输入）

## 1. 撤完之后远程主机上有什么

| 留下 | 作用 |
|---|---|
| sshd 与 `trade-exec` 账户的强制命令 `exec-gateway` | 唯一的入口，不开其他端口 |
| 执行接口（服务镜像，独立的小进程，E1） | 在 `/var/lib/trade-exec/run/api.sock` 上只转发 `/api/live` 与 `/api/paper` |
| Live 控制（只执行模式） | 账户类检查、口令、运行；不读研究账本和市场目录 |
| Paper 控制与 `paper-router` | Paper 运行；源码与成分由本地随启动发来（C2） |
| `docker-api` 与运行时镜像 | Paper 与 Live 的容器 |
| 账本服务，只放 Paper 库 | Paper 执行记录；`dolt_backup` 照旧 |
| 发布 tick、Telegram 通知、Live 托管根与备份 | 不变 |
| 市场目录与 `market-import` | **待定**（第 5 节）：只在远程 Paper 还要它时留下 |

撤掉：远程 Web（IDE 镜像、`ide-router`、手机页面、市场概览）、OAuth2 Proxy、Caddy（`edge`，80/443 端口）、研究账本副本（`ledger mirror`、`ledger sync` 与 `REPLICA_*`）、远程的 IDE 镜像。

## 2. 撤之前要换掉的依赖

- **Web**：执行接口已独立（E1）；发布把 Live 控制与 Web 的版本配对，E2 改成与发布版本配对；通知读的 `/api/lines` 随 Web 删。
- **研究副本**：远程 Paper 启动从副本拷源码，每日比较读副本（C2 换掉）；完整模式的 Live 准备读副本（D2 换掉）。

## 3. 前提

1. **D2 已发版，主机已切到只执行模式**（`TRADE_LIVE_EXECUTION_ONLY=1`，所有者在主机上设）。从此远程 Live 的准备和启动都走 SSH，不再需要 Web 上的 Live 页面。
2. **C2 已发版**：远程 Paper 的启动由本地发源码与成分；Live 与回放的每日比较在本地跑。
3. **远程 Paper 的市场输入已定**（ceremony audit D2 的另一个前提，第 5 节）。
4. **E1 已上线**：执行接口不再由 Web 提供。

E2 的前提是 1 和 4，E3 的前提是 1、2、3，E4 的前提是 E2。

## 4. 步骤（每步一个 PR，都基于 `main`）

**E1 执行接口独立。** 执行接口改由服务镜像里的独立进程提供，作为长驻 compose 服务随版本移动（与 `ledger`、`docker-api` 一样）。发布把 Live 控制与发布版本配对，不再与 Web 配对。发布的健康检查改成经执行接口的套接字读 `/api/live` 和 `/api/paper`。Web 此时还在，照常可用。验收：发布在临时主机（或测试里的假主机）上配对、切换、回滚都只看执行接口；Web 停掉后 SSH 上的读和 D2 的操作不受影响。

E1 已合并（#5810）：执行接口是 `ide.py exec`，compose 服务 `exec`。它对每个请求读一次发布的提交点，所以切换和回滚不用重启它。Live 控制与“版本”配对挪到 E2，因为 Web 还在时改它只会让主机多重装一次 `live-key`。主机上要所有者做一次 `up -d --no-deps exec`；没起它之前，compose 服务的移动会等，提交后的健康检查会报失败，发布本身不回滚。

**E2 撤 Web、登录和对外入口。** 从发布和 compose 里删掉 Web、`ide-router`、`oauth2`、`edge`，以及 `Caddyfile`、`oauth2-proxy.cfg`、GitHub OAuth 的配置与密钥文件变量、`TRADE_DOMAIN`、发布内存等待里 Web 那一份（ceremony audit D5）。删掉对应的测试与检查脚本里的 Web 部分，README 的"Login and HTTPS"一节改成"只经 SSH"。同一 PR 加主机上的紧急停止命令 `/opt/trade-exec/live-stop`（第 7 节）。保留 Live 空闲等待、账户锁、受保护容器的身份检查（ceremony audit D1）。

**E3 撤研究副本。** 远程账本服务只放 Paper 库：不再有研究库、研究读者、DoltHub 来源，也不再同步。删掉 `ledger mirror`、`ledger sync`、`ledger/replica.py` 与 `REPLICA_*` 拒绝码、远程的 `TRADE_RESEARCH_ORIGIN`、发布每轮写的研究读者配置、IDE 的 `--research` 同步状态。数据代切换在远程只做"空的 Paper 库"那一半。完整模式的 Live 控制留给工作站以外不存在的场景，没有就一并删（只执行成为远程唯一的模式；本地 Demo 控制不受影响）。

**E4 远程不再拉 IDE 镜像。** 发布与 `deploy.images` 在远程主机上只命名服务镜像和运行时镜像；保留镜像的清理照旧。

E1 和 E3 互不依赖，可以并行；E2 要等 E1。

## 5. 待定：远程 Paper 的市场输入

远程 Paper 现在读主机上的市场目录：启动时的预热 K 线、成分（哪个月有哪些合约）、合约条款。C2 先实测预热要多少数据：

- 本地能随启动一起发（成分、条款、预热窗口的 K 线在执行接口的请求上限内）：远程撤掉市场目录和 `market-import`，主机只剩第 1 节表里的其余各项。
- 发不了（太大或要按月补）：远程保留市场目录和 `market-import`，只给 Paper 用；Live 只执行模式照旧不挂载它。

实测结果和选哪一条写进 C2 的 PR，由所有者确认后再定 E3 的范围。

## 6. 主机上由所有者执行的步骤

这些都动主机配置或删数据，按 AGENTS.md 由所有者授权、所有者执行，写进对应版本的发版说明：

1. E2 发版之后：防火墙关掉 80 和 443；在 GitHub 上删掉远程 Web 的 OAuth 应用；删掉 `/etc/trade/remote.env` 里 Web 的变量和两个密钥文件；Caddy 的证书卷 `remote-caddy-data`、`remote-caddy-config` 在确认不再回滚到旧版本之后再删。
2. E3 发版之后：确认 Paper 库的备份是新的，再删掉研究副本的数据（`trade-dolt-data` 卷里研究库的部分由新版本的账本服务不再读取；删数据是破坏性写入，单独确认）。
3. E4 发版之后：旧的 IDE 镜像按保留规则自然清掉，不需要手动删。

回滚：E2、E3 之后回到更早的版本需要 Web 或副本，所以发版说明写明这两个版本之后的回滚只到它们自己。

## 7. 撤掉 Web 之后的停止路径

Web 撤掉之后，停止远程 Live 的路有两条：

- 已登记的工作站经 SSH 发 `stop`（D2 起可用）。
- 主机上：`sudo /opt/trade-exec/live-stop <run_id>`，不要口令（停止从不要口令）。工作站坏了或丢了时用它。

实施时改了一处：原计划经 `docker exec` 交给正在运行的 Live 控制，发布交接中（两个控制）拒绝。那样升级当中或控制没在运行时就停不了，而停止必须随时可用。现在它用已提交版本的服务镜像起一个一次性容器，执行产品自己的 `live stop`：同一把账户锁、同一个 STOP 文件，不依赖任何控制在运行。

Telegram 通知照旧，告诉所有者要不要去停。

## 8. 情况矩阵（实施时逐项有测试或主机验收）

| 编号 | 情况 | 期望 |
|---|---|---|
| R1 | E1 后停掉 Web | SSH 上 Paper 与 Live 的读、D2 的操作照常；发布的健康检查通过 |
| R2 | E1 后的发布、切换、回滚 | 只看执行接口；Live 控制与发布版本配对，空闲等待和账户锁不变 |
| R3 | E2 后从外网访问 80/443 | 没有监听（主机验收） |
| R4 | E2 后的 `live-stop` | 停止一次运行；不要口令；发布交接中（两个控制）、控制没在运行时也能停 |
| R5 | E3 后启动远程 Paper | 源码和成分来自本地的请求；主机上没有研究库也能启动 |
| R6 | E3 后的数据代切换 | 只重建空的 Paper 库，不读 DoltHub |
| R7 | E3 后完整模式的 Live 准备 | 不存在（远程只有只执行模式） |
| R8 | E4 后的发布 | 不拉 IDE 镜像；旧版本的 IDE 镜像按保留规则清掉 |
| R9 | 任一步回滚到上一个版本 | 只回到同一步之后的版本；跨过 E2、E3 的回滚由发版说明拒绝 |
