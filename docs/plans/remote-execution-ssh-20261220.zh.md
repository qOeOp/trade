# 远程执行主机走 SSH：实施设计（2026-12-20）

状态：A、B、C、D1（#5781）、D2（#5800）、E1（#5810）已合并，C2 接着做，连同多台机器，见 [登记多台机器](remote-machines-20261226.zh.md)；E2 至 E4 见 [撤除计划](remote-execution-removal-20261220.zh.md)。上位设计是 [`product-distribution-20261208.zh.md`](product-distribution-20261208.zh.md) 的 9.1–9.3、第 11 节第 5 步、12.17 和 15.4。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/remote-execution-ssh-20261220.zh.md)。

所有者的原话：

- 「远程执行主机走 SSH 这个很重要啊 不能往后放」（12.19）
- 「两条都按建议」（12.17：研究类准入在本地、账户类在远程，远程 Live 每次启动要口令）
- 「不会再有部署的web服务了」（2026-12-08）

远程不开公网端口，只开 sshd。本地页面选执行环境，一次请求一个 SSH 连接。

## 3. 执行接口：SSH 上的一次一请求

| 层 | 在哪里 | 谁装 | 管什么 |
|---|---|---|---|
| 本地传输（`ide/research_graph/exec_remote.py`） | 本地 IDE 容器 | IDE 镜像 | 起 `ssh`，固定主机密钥、只用指定私钥、`BatchMode`，把一个请求写进 stdin，读回一个应答 |
| 网关（`deploy/remote/exec-gateway`） | 远程主机，sshd 的强制命令 | 主机管理账户，按第 7 节 | 只认一种帧格式；只连 `/var/lib/trade-exec/run/api.sock`（`/run` 开机即清空，所以不放那里）；不解析业务，不读任何文件；上限放宽到 32 MiB，按路由的上限由执行接口管 |
| 执行接口（`ide/research_graph/exec_listener.py`） | 服务镜像里的独立进程（compose 服务 `exec`，E1 起），随版本移动 | 发布控制 | 路径白名单：`/api/live/*` 转 Live 控制套接字，`/api/paper/*` 转 `paper-router:8767`；其余一律 404。远程 Web 今天已经能连到这两处；撤掉 Web 时（PR E）这个容器只剩这个套接字 |

网关只用 Python 标准库，一个文件，装好以后很少变；业务白名单放在随版本发布的执行接口里。这样主机配置改动只有第 7 节那一次，以后的版本只换容器。

一次 SSH 连接只带一个请求，没有会话、没有长连接。请求和应答各一行 JSON；应答上限 4 MiB。

- **网关和执行接口都不重试。** 没有完整应答时，本地回 `EXEC_RESPONSE_UNKNOWN`（远程执行接口自己没拿到上游应答时，照现在的规矩回 `LIVE_RESPONSE_UNKNOWN`，Paper 为 `PAPER_UNAVAILABLE`），页面按请求 ID 查询原请求的结果。`ssh` 确定没连上（拒绝连接、认证失败、解析不了主机名）时回 `EXEC_REMOTE_UNAVAILABLE`，表示什么都没发出。Paper 的事件流不经 SSH（`EXEC_NO_STREAM`），页面轮询。Live 的账户操作已有请求 ID 与幂等（`live/control.py` `_require_unused`、`runs.sent_locked`），Paper 有 `op_id`，所以断线后再发同一请求是安全的。通知设置没有请求 ID，再发就是再做一次（它不碰账户）。
- 远程主机密钥在登记时由用户对照主机上打印的指纹确认，不做首次信任。私钥本地生成，只读挂进 IDE 容器，不进 Agent 能读的工作区。没有登记时回 `EXEC_REMOTE_UNCONFIGURED`。
- **不用端口转发或套接字转发**：转发能连到受限账户有权限连的任何套接字，强制命令只能连一个固定路径，还能让 `restrict` 关掉所有转发、终端和代理转发。

## 4. 远程 Live 的准入拆分

Live 控制的配置快照增加模式（`execution_only`）。只执行模式下没有 `research_ledger`、不读 `market_root`，不跑按钱包余额的回放。准备、预检、启动、停止、对账、日志的语义不变，拒绝码不变（9.3「检查项和拒绝码不变，变的只是在哪里执行」）。Demo 专用控制仍是现在的完整模式，读本地账本；真实账户的 Live 不在本地跑（所有者 2026-12-27：「实盘只走远程」）。

### 4.2 准备：本地做研究类检查，远程收材料

本地用与完整模式同一段代码（`live/dossier.py`）做候选、历史检验、回放依据、按钱包余额的回放、成分和条款，结果作为 `dossier` 随准备请求发出。本地读材料用的执行镜像必须和远程的是同一个版本。

远程不读账本，只核对它能核对的：源码哈希、合约集合、运行时镜像（不是同一个镜像就拒绝 `LIVE_IDENTITY_CHANGED`；一个版本的镜像有各 CPU 自己的 digest，还有把它们合起来的索引 digest，本机用后者，所以按索引在远程 CPU 上指向的镜像来比；本机配的若是自己 CPU 的 digest，就用不了另一种 CPU 的远程）、`history.state == "passed"`、杠杆、材料的市场日没有比当前 UTC 日期早两天以上。历史检验的结论在这里核对而不存，与完整模式一样，没有读它的地方。运行器自己的检查不变。

### 4.3 启动：本地对账，远程核口令

首次启动前本地对账，结论随启动请求发出；远程核对它的源码哈希、合约集合和回放代码，再核口令。中断后的重启不要。

### 4.4 远程仍然检查的（账户类）

密钥权限与 IP 限制（`key.require_limits`，启动前和运行中每 `key.CHECK_SECONDS`）、同一账户只有一个运行（`account.jsonl` 槽）、运行时 digest 一致、运行器里的时钟、账户模式、平仓、杠杆、现金与预算。这些今天就在远程，代码不动。

### 4.5 这道关口防什么

研究类结果由本地发送，远程无法独立验证：拿到本地 shell 的人可以伪造材料。远程补上的是口令（只有用户本人知道）和受限的 SSH 账户（有私钥也绕不过 Live 控制）。这与 9.3 写的威胁模型一致：防 Agent 或脚本擅自启动，防不了已经完全控制用户电脑的人。

## 5. 比较与对账挪回本地

- 远程 Paper 的执行记录经执行接口读回：新增只读路由 `GET /api/paper/runs/<paper_id>/records`，返回 `paper compare` 需要的那部分（订单、成交、权益分钟、归档区间），格式就是 Paper 库表的行，不新增存储字段。
- 本地的比较（`paper/compare.py`）和 Live 对账（`live/reconcile.py`）改为接受"记录来源"：本地 Paper 库，或远程读回的行。计算、门槛（Gate A）和结果都在本地，只在内存，不落本地副本（9.4）。
- Live 与回放的每日比较（`live/daily.py`、`live/compare.py`）同理，从远程读回 Live 执行目录的事件和成交。
- 远程 Paper 的源码也由本地发：`paper start` 请求体带源码、成分、条款，远程不读账本。Paper 启动前的"最近两天回放复现"检查（`recovery_diverges`）在本地跑。

**市场数据（9.3 的待核实）。** Paper 运行器在远程要读月度成分文件和预热 K 线。成分文件由本地在启动时随请求发送，每个月的新文件由主机自己算（[2026-12-27 改](remote-machines-20261226.zh.md)）。预热 K 线：先实测池子策略的预热跨度；若本地能在请求的 4 MiB 上限内发送就本地发，否则远程保留按运行需要的最小导入（只导这次运行的合约、只导预热跨度），不跑全量导入。**实测（2026-12-26）：不用发。** 运行器自己从 Binance 读预热数据，主机不为启动保留市场目录；要发的成分和条款，518 个合约共 188 KB（[数字](remote-machines-20261226.zh.md)）。

## 6. 启动口令

- **设置。** 用户本人在远程主机上，用主机管理账户运行 `sudo /opt/trade-exec/passphrase set`，交互输入两次。写 `/var/lib/trade-exec/passphrase.json`：`{"format": 1, "kdf": "scrypt", "n": 2**15, "r": 8, "p": 1, "salt": <16 字节 hex>, "hash": <32 字节 hex>}`，属主是 Live 控制的用户，0600。只存加盐哈希；受限账户读不到这个文件。本地什么都不存。
- **核对。** 只在只执行模式的 `start` 上核对，用 `hashlib.scrypt` 重算再 `hmac.compare_digest`。口令文件不存在时拒绝 `LIVE_PASSPHRASE_UNSET`（不是放行）。口令跟着这一次启动请求走，不换令牌、不缓存，所以只对这一次有效；请求体里的 `confirm_real_orders`（源码哈希）和 manifest 里的参数在同一次请求里一起核对。
- **限速。** 每次失败写 `/var/lib/trade-exec/passphrase.jsonl`（时间、run_id，不写口令）。最近 15 分钟内失败 5 次，之后 15 分钟内一律 `LIVE_PASSPHRASE_LOCKED`，正确口令也不放行；记录持久，重启不清零。成功不清空历史，只是不计入。
- **不需要口令的。** 中断后的自动恢复（`control.restart_interrupted_locked`）与手动重启（已启动过的运行再启动，A14）、停止、预检（不下单）、`reconcile` 模式（只核对并收尾已有的暴露，不开新仓，见 `live/README.md`）、通知的测试发送。
- **密钥不经 SSH。** 按 8.4 所有者的回答，只执行模式下密钥由所有者在远程主机上输入：`sudo /opt/trade-exec/live-key save|remove`，经 `docker exec` 的标准输入交给正在运行的 Live 控制自己的 `live web-command`；控制的套接字拒绝密钥的保存与删除（`LIVE_KEY_ON_HOST`）。
- **IDE。** 远程 Live 页面每次点启动都弹出口令框，输入框 `autocomplete="off"`，请求发出后立即清空，不写 localStorage、不进日志。MCP 不提供任何 Live 工具（9.1），技能规则继续禁止 Agent 读取或请求口令。
- **拒绝码** 新增 `LIVE_PASSPHRASE_UNSET`、`LIVE_PASSPHRASE_WRONG`、`LIVE_PASSPHRASE_LOCKED`、`LIVE_PASSPHRASE_UNAVAILABLE`、`LIVE_EXECUTION_ONLY`（只执行模式下的研究类读）、`LIVE_KEY_ON_HOST`，加进 `engine/live_errors.py` 的 `REFUSALS` 与 `live/control.py` 的 `MESSAGES`。
- **D1 的实现取舍。** 口令文件在主机 `/var/lib/trade-exec/passphrase/`（root 0700，`install-exec.sh` 建），以只读挂进控制容器；失败记录在 Live 托管根目录的 `passphrase.jsonl`，在账户锁下读写。只执行模式由主机 `TRADE_LIVE_EXECUTION_ONLY=1` 打开，写成配置快照的格式 `live-execution-v1`（完整模式仍是 `live-control-v2`），所以切换模式要换一个新的控制，旧快照照旧可读。材料比 4.2 的列表多一个 `leverage`：远程核对它等于请求的杠杆，依据只在这个杠杆下成立。

## 7. 受限的 SSH 账户与主机安装（所有者在主机上执行）

文件是 `deploy/remote/install-exec.sh`、`trade-exec.sshd.conf`、`exec-gateway`，步骤见 `deploy/remote/README.md` 的 Execution over SSH。

- `trade-exec` 只给本地 IDE 连接执行接口，密钥由产品持有；安装、升级、设置口令用所有者自己的管理账户，**产品和 Agent 都不持有它的密钥**。
- `trade-exec` 不进 `docker` 组，不进 `sudo`，家目录不可写。登录 shell 不能是 `nologin`，强制命令要靠 shell 执行。账户口令设为 `*` 而不是 `!`：不用 PAM 的 sshd 连密钥登录也会拒绝锁定账户。
- 产品代码不执行安装的任何一步；Agent 只写代码和步骤，在主机上运行要先问所有者。

验收（主机上由所有者执行或授权后执行）：用 `trade-exec` 的密钥 `ssh -tt` 拿不到终端；`ssh ... ls`、`ssh -N -L`、`ssh -W`、`scp`、`sftp` 全部失败；`ssh ... < 非法帧` 回 400；`ssh ... < '{"method":"GET","path":"/api/live"}'` 回 Live 列表。

## 8. 实施顺序

还没做的：

| PR | 内容 | 上线条件 |
|---|---|---|
| C2 | 第 5 节其余：Paper 启动由本地发源码与成分（先测预热数据）、Live 与回放的每日比较挪本地。Live 启动前的对账由 D 接上 C 的比较（它只为 Live 启动而做） | 可单独上线；每日比较要在 D 的只执行模式之后 |

远程主机切到只执行模式，是所有者在主机上改配置的一步（AGENTS.md：主机配置要所有者授权），写进 D 的发版说明，不由发布自动完成。

### 8.4 所有者的回答：密钥在远程主机上输入（2026-12-20）

问题是：撤掉远程 Web 后，远程 Live 的密钥经 SSH 上的执行接口保存（会经过本地 IDE 进程的内存），还是只在远程主机上本人输入。所有者的回答：「在远程主机上输入」。所以密钥由所有者在主机上运行的命令保存（第 6 节"密钥不经 SSH"），永远不经过 Agent 所在的电脑；执行接口上没有保存密钥的路。

### 8.5 设计盲审后改定的（2026-12-20）

- **本地 IDE 自己生成材料。** 本地 `/api/exec/remote/live/*` 的准备与启动，`dossier` 和 `paper` 由本地 IDE 服务调产品代码生成；页面发来的请求体里出现这两个字段就拒绝。否则本地任何脚本都能不经检查发一份"已对账"。
- **口令也管账户设置。** 只执行模式下改通知设置要口令（它是账户设置，AGENTS.md 要用户本人授权）；密钥按 8.4 只在主机上输入，经 SSH 一律拒绝；停止、对账、预检、自动恢复照 9.3 不要口令。
- **scrypt** 用 `maxmem=64 MiB`（默认上限下 `n=2**15, r=8` 直接报错）；重算出错一律是 `LIVE_PASSPHRASE_UNAVAILABLE`，不算一次输错。设置时口令至少 12 个字符。
- **限速在账户锁下读写**，并发连接不能各猜一次。限速可能被本地脚本用来持续锁住用户：接受这个代价（锁住只挡启动，不挡停止），页面写明"连续输错已暂停 15 分钟"。
- **口令文件**以只读挂进 Live 控制容器，只有失败记录可写。
- **请求大小。** 源码最长 8 MiB：只执行模式的准备请求上限放宽到 16 MiB（执行接口按路由设），远程记录读回按页（每页不超过 4 MiB）。
- **只执行模式仍要的东西。** `paper_ledger` 改为配置里自己的字段（今天由 `research_ledger` 的路径推出）；运行中 Live 的月度成分文件由主机自己算（[2026-12-27 改](remote-machines-20261226.zh.md)）；预检前的 `runs.review` 在只执行模式下只核对 manifest 自身（材料里的源码哈希与 `strategy.py` 一致）。远程 `stage` 仍做 `image.resolve(execution=True)`、`inspect_runtime`、`require_main_build` 和密钥绑定，manifest 的 `runtime` 由它得出。
- **`paper` 字段要核的不止源码。** 还要合约集合与 manifest 相同、Paper 运行的回放代码与执行镜像相同（今天 `reconcile.py` 核这两项）；只在首次启动核（今天 `runs.launch_locked` 也只在首次启动问对账），中断后的重启不要。
- **市场新鲜度。** 远程拒绝 `market_day` 比当前 UTC 日期早两天以上的材料（`LIVE_MARKET_TERMS`），本地市场目录过旧时不会拿旧成分开仓。
- **本地谁跑子容器。** 按钱包余额的回放和 Paper 比较在本地由服务镜像的 Live 准入代码经本地 docker-api 跑，和本地 Paper 一样的权限；D 写明挂载与 docker-api 的放行。
- **主机验收**用 `sshd -T -C user=trade-exec,...` 看实际生效的设置（`install-exec.sh` 已这样查），网关用 `python3 -IS` 运行，忽略 `PYTHON*` 环境变量和用户 site。账户口令设为 `*` 而不是锁定的 `!`：不用 PAM 的 sshd 连密钥登录也会拒绝锁定账户。
- **撤 Web 之前（E）** 必须先有 8.4 的答案：已有（主机上的 `live-key`），撤掉远程 Web 后密钥在主机上保存。

### 8.6 D2 的实施取舍（2026-12-20）

- **本地谁读研究。** 本地 compose 新增 `live` 服务：Live 控制的第四种模式"只做研究"（快照格式 `live-admission-v1`）。它回答候选、历史检验、证据与按钱包余额的回放、Paper 对账，以及一次运行的材料（`GET /api/live/candidates/<id>/<rev>/material/<杠杆>/<合约>`）；一切账户操作答 `LIVE_ADMISSION_ONLY`。没有密钥文件或变量，研究和 Paper 账本用只读账户，市场目录只读挂载。
- **它怎么用 Docker。** 它自己的 docker-api 实例（`docker-api-live`，Paper 的规则：容器名 `trade-paper-`、运行时镜像），挂载只放行它自己的目录。docker-api 不放行服务镜像的子容器，所以按钱包余额的回放和 Paper 比较是它容器里的子进程（`live wallet-replay`、`live paper-compare`，内存不够时内核先杀它们），回放的各阶段仍是运行时容器，名为 `trade-paper-live-wallet-<root>`。
- **IDE 怎么连它。** 套接字 0660，归 `TRADE_GID`；IDE 以 `group_add` 加入这个组，套接字所在的卷只读挂进 IDE。没有用 `--live-router`：那条路要求对端是发布主机的登录路由，本地没有。
- **留到后面。** 远程上跑的 Paper 运行的对账（本地控制只对账本地 Paper 记录里的运行）；`docker-api-live` 只放行它自己的容器名前缀（今天它与 Paper 共用 `trade-paper-` 的名字空间，要改 docker-api）。

## 9. 情况矩阵

| # | 情况 | 期望 |
|---|---|---|
| T1 | 主机密钥与登记不符 | `ssh` 失败，本地回 `EXEC_REMOTE_HOST_KEY`，不发请求 |
| T2 | 请求帧超长、非 JSON、多行、方法不是 GET/POST、路径不在白名单 | 网关或执行接口回 400/404，不连上游 |
| T3 | 上游套接字不在 | 503，不重试 |
| T4 | 应答超 4 MiB 或连接中途断开 | 本地回 `EXEC_RESPONSE_UNKNOWN`，页面按请求 ID 查询 |
| T5 | 同一写请求因断线再发 | Live 按请求 ID 不重复（现有），Paper 按 `op_id` 不重复（现有） |
| T6 | `trade-exec` 试图拿 shell、转发、scp、sftp、写文件、连 docker.sock | 全部失败（主机验收） |
| A1 | 本地材料的 `source_text` 与 `source_sha256` 不符 | `LIVE_IDENTITY_CHANGED`，不写运行 |
| A2 | 材料的运行时镜像在远程 CPU 上不是远程配对的那一个 | `LIVE_IDENTITY_CHANGED` |
| A2b | 材料的回放依据用的镜像不是本仓库按 digest 固定的运行时（#6570） | `LIVE_CONFIG`，不拉取也不运行任何镜像 |
| A3 | 材料的历史检验不是 passed | `LIVE_CANDIDATE_FALSIFIED` / `LIVE_HISTORY_UNDECIDED` |
| A4 | 材料没有回放依据 | 可准备、可预检，启动 `LIVE_EVIDENCE_MISSING`（现有） |
| A5 | 依据余额与钱包差超 10% | 运行器 `LIVE_EVIDENCE_BALANCE`（现有） |
| A6 | 启动不带 `paper` 或其源码哈希不符 | `LIVE_PAPER_UNRECONCILED` |
| A7 | 本地完整模式与远程只执行模式对同一候选得出的材料 | 字节一致（同一个 `admission.dossier`） |
| A8 | 只执行模式收到不带材料的准备 | `LIVE_CONFIG` |
| A9 | 完整模式（Demo 专用控制等）收到带材料的准备 | `LIVE_CONFIG`：本地永远自己读账本 |
| P1 | 口令文件不存在 | `LIVE_PASSPHRASE_UNSET` |
| P2 | 口令错 | `LIVE_PASSPHRASE_WRONG`，记一次失败 |
| P3 | 15 分钟内第 6 次（含正确口令） | `LIVE_PASSPHRASE_LOCKED` |
| P4 | 控制重启后 | 失败记录仍在，限速照算 |
| P5 | 自动恢复、停止、预检、对账 | 不要口令；保存密钥只在主机上（`live-key`），经 SSH 回 `LIVE_KEY_ON_HOST` |
| P6 | 同一启动请求断线再发 | 已有 `launch_requested` 时不再核口令也不再启动（`sent_locked` 先于口令） |
| P7 | 口令出现在日志、生命周期记录、错误信息、浏览器存储 | 都不出现（测试搜全部输出） |
| P8 | 本地的 Demo 专用控制（完整模式）启动 | 不要口令，行为不变。本地不启动真实账户的 Live（2026-12-27：「实盘只走远程」） |
| R1 | 远程离线 | 页面显示最后一次读取时间与错误（9.4），不显示陈旧状态为当前 |
| B1 | PR B 之后、D 之前经 SSH 发 Live 的 POST | `EXEC_LIVE_READ_ONLY`，不到 Live 控制 |
| A10 | 页面请求体自带 `dossier` 或 `paper` | 本地 IDE 拒绝，不转发 |
| A11 | 材料的 `universe` 与请求的合约不同 | `LIVE_UNIVERSE` |
| A12 | 材料的 `market_day` 过旧 | `LIVE_MARKET_TERMS` |
| A13 | 只执行模式下的历史检验、候选、依据读路由 | 明确拒绝（不是 500） |
| A14 | 中断后的自动重启与手动重启 | 不要口令、不再核 `paper` |
| A15 | 运行中跨月 | 主机自己算成分文件；没算出来时运行器照旧拒绝新开仓 |
| A16 | Paper 恢复（resume） | 不读市场目录也能恢复，或明确拒绝 |
| P9 | 只执行模式下改通知（测试发送除外） | 要口令 |
| P10 | 并发的错误口令请求 | 账户锁下逐个记数，不能并发猜 |
| P11 | scrypt 重算出错 | `LIVE_PASSPHRASE_UNAVAILABLE`，不记失败 |
| H1 | 发布交接中的请求 | `LIVE_RELEASE_UNAVAILABLE`（现有），经 SSH 原样返回；候选 Web 预热时不抢套接字，旧 Web 停了才接手 |
| H2 | 主机密钥轮换 | 本地 `EXEC_REMOTE_HOST_KEY`，用户重新登记 |
| H3 | 请求或应答超过上限 | 413 或 `EXEC_RESPONSE_UNKNOWN`，不截断转发 |
