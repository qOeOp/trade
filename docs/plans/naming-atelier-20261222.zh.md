# 本地部署的命名：compose 项目 `atelier`、无 `-1` 的容器名、固定卷名（2026-12-22，设计，0.10 实施）

状态：已实施（#5928），随 0.10 合并，0.9.x 不动。实施时定下的细节和偏离见第 7 节。

## 1. 所有者已定的事

所有者嫌 agy 里重复的 `atelier_atelier` 和 compose 容器名的 `-1` 难看。2026-12-22 的提案：0.9.1 把插件的 MCP 服务器改名为 `research`（#5925）；0.10 把 compose 项目改名为 `atelier`，去掉 `-1`，卷有固定名字，跨线升级时接回旧卷，并删掉遗留卷；容器名为 `atelier-<service>`。所有者原话：「可以的」。

本文只管 0.10 这一半。镜像名（`ghcr.io/qoeop/trade-ide`、`trade-service`、`trade-entry` 等）、插件名和仓库名不在范围内。

## 2. 目标形态

`deploy/compose.yaml`：

- 顶层 `name: atelier`（今天是 `name: trade-ide`）；
- 每个服务写 `container_name: atelier-<service>`，比如 `atelier-ledger`、`atelier-mcp`、`atelier-market-import`、`atelier-ide-router`；
- 每个卷写 `name:`，名字与 compose 里的键相同，不再带项目前缀：`trade-dolt-data`、`trade-ledger-readers`、`trade-ledger-researchers`、`trade-paper-controller`、`trade-market-import`、`trade-live-socket`，远程覆盖文件里还有 `remote-caddy-data` 和 `remote-caddy-config`。实施时可以统一改成 `atelier-…`，那就按新名写，不加别名；
- 网络同样写固定 `name:`（`atelier-default`、`atelier-mcp`、`atelier-docker-api`、`atelier-frontend` 等），这样代码按名字连接网络时，就不再依赖项目前缀。

compose 不会把 `container_name` 的服务扩到多个副本，这个产品也没有扩副本的服务，所以没有损失。

## 3. 跨线升级（0.9 → 0.10）怎样处理旧卷

0.9 → 0.10 是跨线升级：要用户在 IDE 里确认，由 `deploy/setup.py` 和 `deploy/update.py` 的切换完成，结束当前线的账本和 Paper 运行。逐个卷看，没有一个需要接回或复制：

| 旧卷 | 内容 | 切换时 |
|---|---|---|
| `trade-ide_trade-dolt-data` | 当前线的账本 | 现有切换已先归档（`generation.archive_data`）再删除；新线从新账本开始 |
| `trade-ide_trade-ledger-readers` / `-researchers` / `trade-ide_trade-paper-controller` | `service.json` 和档案 | ledger 每次启动都会重写，新卷自然写满 |
| `trade-ide_trade-market-import` | 导入状态文件和归档缓存（用作 `/tmp`） | 可以重建；市场数据本身在 `${TRADE_DATA}/market` 绑定挂载里，不在卷里 |
| `trade-ide_trade-live-socket` | live 的 socket 目录（用作 `/tmp`） | 临时内容 |

所以设计改为：切换按旧名停下并删除旧项目的容器（`docker compose -p trade-ide down`，不加 `--volumes`），新项目建出新卷，切换成功（新线的 ledger 健康）后再删掉上表的旧卷。账本卷照旧是先归档后删除。实施前要在一台 0.9 的隔离引擎上实测这张表；如果某个卷里有无法重建的内容，那一个卷就由切换复制过去（一个以两个卷为挂载、跑一次 `cp -a` 的 `docker run --rm`），不搞通用的迁移机制。

切换代码在 0.10 的镜像里，只在这一处认旧名（`trade-ide` 项目、`trade-ide-*-1` 容器、`trade-ide_*` 卷）；1.0 之前不兼容旧版本，其他代码一律只认新名。

### 遗留卷 `trade-ide_trade-ide-agent`

已确认是遗留：IDE 的聊天 agent 由 `628778ce4`（feat(ide)!: remove the chat agent，#5672，2026-12-20）删掉，同一个提交从 `deploy/compose.yaml` 里删了 `trade-ide-agent:/data/agent` 的挂载和顶层卷；产品代码没有任何地方读、挂载或删除它，只剩 CHANGELOG 的说明（当时让用户自己 `docker volume rm`）、测试夹具（`tests/replay/test_stage_command.py`、`deploy/docker-api/check_test.go`，用作"别人的卷"）和历史计划。0.10 的切换把它和上表的旧卷一起删掉。删卷是破坏性操作，它的授权来自所有者对"删掉遗留卷"的「可以的」；只删这几个固定名字，不按模式匹配。

## 4. docker-api 的按名放行规则

逐条核对了 `deploy/docker-api/check.go` 的按名规则：没有一条匹配项目名。规则匹配的都是产品自己起的名字：

- `ownedName`：`^(trade-paper|runtime)-…$`；
- `researchName`：`^(replay|runtime)-…$`；
- `liveName`：`^trade-live-…$`；
- `egress`：`^trade-paper-…-egress$`；
- `paperNet`：`^trade-paper-…$`；
- `inputsVolume`：`^trade-inputs-<8 hex>-<32 hex>$`，外加属主校验；
- `fillSuffix`：只认 `-fill` 结尾的名字。

所以项目改名不改任何放行规则，也就不是拒绝规则的变更。要改的只有 `check_test.go` 里当作"别人的容器、卷、网络"来拒绝的 `trade-ide…` 名字，改成对应的 `atelier-…` 新名，让测试继续覆盖真实部署里的邻居。

如果以后决定把产品自起的前缀（`trade-paper-`、`trade-live-`、`trade-inputs-`）也改成 `atelier-…`，那就是另一项变更：每条规则保持原来的形状和宽度，只换前缀（比如 `^atelier-paper-[a-z0-9][a-z0-9_.-]*-egress$`），并且要先有所有者的决定。本设计不包含它。

## 5. 要改的地方（2026-12-22 在 main `6883580e0` 上的清单）

### 5.1 项目名 `trade-ide`

- 定义：`deploy/compose.yaml:7`（`name:`）；远程覆盖文件 `deploy/remote/compose.yaml`、`cd.compose.yaml`、`paper-cd.compose.yaml` 没有 `name:`，继承它。
- 常量与派生：`deploy/update.py:41-44`（`PROJECT`，以及从它派生的 `LEDGER`、`PAPER`、`NETWORK`；`NETWORK` 在 `deploy/live_demo.py:30,106` 使用）。
- 按项目标签查找：`deploy/update.py:93-94,101-108,153`（`paper_busy`、`services()`，以及所有 `compose -p` 调用）；`deploy/setup.py:12,47,192-197,363`（检查只有一个管理者，拒绝文本里有项目名）。
- 不带 `-p`、靠 `name:` 的调用：`deploy/release_host.py:370`、`deploy/remote/install-release.sh:58-60`、`docs/operator/*` 里的 `docker compose -f deploy/compose.yaml`。
- 入口镜像：`entry/server.py:67`（`NETWORK = "trade-ide_mcp"`）；`entry/docker_api.py:80` 读 `environment_file` 标签。
- CI 脚本：`.github/scripts/fresh-setup.sh:17-18,38,84`；`.github/scripts/fresh-install.sh:18,31,33-34`。
- 拒绝和下一步文本：`shared/refusals.py:41,301,360,363,367`；`ledger/publish.py:307`；`ledger/server.py:323,331,380`。这些都是 `docker compose -p trade-ide …`，改成 `docker compose -p atelier …`，或者直接用 `docker restart atelier-ledger` 这类按容器名的写法。
- 文档：`deploy/README.md:36,37,169,193,222,303,374`；技能（`.agents/skills`、插件技能）里没有出现。

### 5.2 带 `-1` 的容器名

- `deploy/release_host.py:20-27`：`LEDGER`、`MARKET_IMPORT`、`ROUTER`、`PAPER_ROUTER`、`DOCKER_API`、`EXEC`、`OAUTH2`、`EDGE`。它们由 `release_host.py`、`services.py`、`generation.py`、`notices.py` 和 `paper_host.py` 使用。
- `deploy/update.py:42-43`：`LEDGER`、`PAPER`，在 update 和 setup 里使用。
- `entry/docker_api.py:25-28`：`trade-ide-mcp-1`、`trade-ide-ledger-1`、`trade-ide-ide-1`。
- `deploy/remote/install-release.sh:51`。
- `.github/scripts/fresh-setup.sh:80,85,88,92,97`。
- 文档：`deploy/README.md:383,400`；`deploy/remote/README.md:468`。journald 的 tag 就是容器名（`deploy/remote/compose.yaml:8`），所以会变成 `atelier-market-import`。

改成单一来源：在 `deploy/` 下放一个名字表（项目名，以及 `container(service)` 返回 `atelier-<service>`），其他模块都从这里取，不再各写一份字面量。入口镜像不能 import `deploy/`，就在 `entry/` 里各自写同样的字面量，由测试核对两边一致。

### 5.3 卷名和网络名

- 带项目前缀的卷名：`deploy/generation.py:58`（`trade-ide_trade-dolt-data`）；`deploy/release_host.py:31-32`（readers、market-import）；`deploy/paper_host.py:54`（paper-controller）；文档 `deploy/README.md:120`、`docs/operator/README.md:83`。
- 带项目前缀的网络名：`entry/server.py:67`（`trade-ide_mcp`）；`deploy/release_host.py:28-30`（`trade-ide_docker-api`、`trade-ide_default`、`trade-ide_frontend`），它们在 `paper_host.py`、`live_host.py` 和 `release_host.py` 使用；`deploy/update.py:44`。
- 有了固定的 `name:`，这些字面量都改成新名，也从 5.2 的名字表里取。

### 5.4 入口镜像与跨线升级的顺序

用户先更新插件，然后由 0.10 的入口驱动跨线升级。这时 0.9 的部署还在跑：入口要找到 `trade-ide-mcp-1`，加入 `trade-ide_mcp` 网络，才能转发请求、发起 setup。所以入口找服务时不按名字，而是按 compose 的服务标签（`com.docker.compose.service=mcp`）加产品自己的标签。这样它在切换前后都找得到，入口里也不用写旧名。

0.9 的入口自己也会在用户确认后发起这次升级，升级完它就再也找不到服务。所以 0.10 的 setup 在动手前先看是谁启动它的：0.10 的入口带环境变量 `TRADE_ENTRY_FOLLOWS`，没有它就拒绝（`PLUGIN_UPDATE`），什么都不改，并让用户先更新插件、重启 Agent；用户的确认仍然有效，之后升级自己接着做。

实施时要在隔离引擎上实测这一条：0.9.x 的部署 → 更新插件 → 在 IDE 里确认 → 0.10。

### 5.5 不受影响的名字

产品在 compose 之外按名字创建的容器、卷和网络都不带项目名：回放阶段 `replay-<db>-trial-<id>-<stage>` 及其 `-fill`、`replay-analysis-*`、`runtime-*` 探针、`trade-inputs-*` 卷、`trade-paper-*`、`trade-live-*`、`trade-release-*`、`trade-setup`。按产品标签查找的代码（`trade.runtime.contract`、`trade.paper.ledger`、Live 的 run 标签、`container.OWNER`）也不受影响。

### 5.6 测试

字面写了项目名或派生名的测试文件有：`tests/deploy` 下 6 个（`_fakes.py`、`test_release.py`、`test_setup.py`、`test_telegram.py`、`test_update.py`、`test_paper_release.py`）；`tests/entry/test_server.py`；`tests/paper/test_runs.py`；`tests/replay/test_stage_command.py`；`deploy/docker-api/check_test.go`。它们跟着名字表改，不保留旧名的用例。唯一的例外是切换的测试：它要覆盖"认出 0.9 的旧名并删掉旧卷"。

## 6. 验收

- 全部测试，以及 `deploy/docker-api` 的 Go 测试。
- 在隔离的 Docker-in-Docker 引擎上（不碰所有者的引擎）跑两条路径：
  - 全新安装：`docker ps` 只显示 `atelier-<service>`，`docker volume ls` 和 `docker network ls` 只显示固定名字；
  - 0.9.x → 0.10 的跨线升级：旧账本归档后，`trade-ide_*` 卷和 `trade-ide_trade-ide-agent` 都被删掉，新线 ledger 健康，Paper 和回放能启动，docker-api 拒绝的仍是原来那些名字。
- 这项改动不改变回放输出，不需要成对的原生回放。
- changelog 条目说明这次升级丢掉了什么：旧名的容器、卷和网络（旧账本有归档），以及文档里 `-p trade-ide` 的写法。

## 7. 实施时定下的事（2026-12-22）

- **名字**：卷统一写成 `atelier-…`（`atelier-dolt-data`、`atelier-market-import` 等），网络写成 `atelier-<键>`。名字表是 `deploy/names.py`；`tests/deploy/test_names.py` 用 `docker compose config` 的结果逐个核对，远程覆盖文件也在内。归档里的文件名 `trade-dolt-data.tgz` 不变。
- **切换的顺序**：归档时旧项目只停不删（只删旧 ledger 容器，它占着账本卷）。旧容器、旧网络和其余旧卷在新 ledger 健康之后一次删掉，可以重跑。这样中断后再启动时，仍能从旧容器读出部署信息。不用 `docker compose -p trade-ide down`：0.10 的定义里没有旧项目的网络名。
- **还在用的不强删**：别的容器（比如 Demo）还在用的旧卷或旧网络留下并点名。只有各 Agent 会话的入口容器会从旧 `mcp` 网络断开，入口下次调用时加入新网络。
- **同一条线的版本遇到旧名就拒绝**（setup 的拒绝码 `EARLIER_NAMES`），否则它会在旧账本旁边起一个空账本。
- **入口**：不写名字，按 compose 的项目、服务和网络标签找服务，项目只认 `atelier` 和 `trade-ide`；不看镜像来源标签，本机自建的镜像没有它。切换途中两个项目的容器都在，取正在运行的，没有就取最新的。
- **发布主机（设计里漏掉的）**：本设计只写了工作站的切换。0.9 装的发布主机把控制权交给 0.10 的控制代码后，新代码按新名字找不到旧账本。现在新控制代码每次 tick 都先拒绝、什么都不改，由操作者另装一台（`deploy/remote/README.md`）。所有者 2026-12-22 决定「重装一台」，不做原地切换。

## 8. 工作站先到 0.10、真实 Live 还在 0.9 主机上跑（2026-12-30，#6728 第 3 步）

结论：工作站可以先升。看和停都不丢；会丢的是主机自己的看护，由 0.9.11 里的一处小改补上，或者在发布 0.10.0 之前停掉主机的发布定时器。

| 能做的事 | 结果 | 依据 |
|---|---|---|
| 看（列表、委托、持仓、盈亏） | 能。远程机器的登记和密钥是 `$TRADE_DATA/remote/` 下的文件，切换不动它们；请求不比较版本 | 实测 |
| 停 | 能，平仓后 `clean_stopped`；前提是主机设了只执行（`TRADE_LIVE_EXECUTION_ONLY`），否则工作站的任何操作都被拒绝，0.9 也一样 | 实测；前提读代码 |
| 通知 | 照旧：由主机发，不经过工作站 | 读代码 |
| 和回放比较 | 新代码读得懂旧运行的目录，但页面上没有远程 Live 的比较，0.9 也没有；要手工复制运行目录再跑 `live compare`。只要 0.10 不改 `replay-contract@v8`；改了就只能用 0.9 的代码比 | 比较命令实测到行情覆盖检查为止；其余读代码 |
| 准备新的 Live、启动切换前准备好的 Live | 不能：候选在归档的账本里，页面答 `LIVE_SOURCE_MISSING` | 准备已实测；启动读代码 |

实测用的是隔离引擎：已发布的 0.9.10 镜像跑 Live 控制、运行容器和 SSH 接口，交易所换成回环假交易所；工作站是从 0.9.10 迁移到本分支的部署，经真实 sshd 访问。没有碰所有者的主机、真实账户和币安的账户接口。

**主机自己的定时器**（实测）：0.10.0 一发布，0.9 的控制代码先把控制权交给 0.10 的，不等 Live 空闲；0.10 的随后每次都拒绝，什么都不改，正在跑的 Live 和 Live 控制容器没有被碰。代价是停掉的 Live 控制不再被它拉起来（只剩 Docker 自己的重启策略），容器的健康、内存、重启通知也停了，而且控制权不会再交回去。

**怎样补上**：在 0.9.11 里让 0.9 的控制代码遇到更晚的线时不交出控制权、也不发布它，其余照做。这样主机一直有完整看护，直到重装。原型约 7 行，已验证它会继续拉起 Live 控制。0.10 自己不带这处改动。不做的话，发布 0.10.0 之前在主机上停掉 `trade-release.timer`，代价是这段时间没有任何看护和主机通知。

两种办法都改变不了一点：0.10 进了 `main` 以后，这台主机再也收不到 0.9 的修复。所以合并要等真实 Live 走过头两次调仓。
