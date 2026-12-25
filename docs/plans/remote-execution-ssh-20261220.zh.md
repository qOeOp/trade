# 远程执行主机走 SSH：实施设计（2026-12-20）

状态：实施中。A、B、C、D1（#5781）、D2（#5800）已合并，C2 未实施；E 的计划见 [`remote-execution-removal-20261220.zh.md`](remote-execution-removal-20261220.zh.md)。实施分为第 8 节的几个 PR，每个 PR 都基于 `main`。

上位设计是 [`product-distribution-20261208.zh.md`](product-distribution-20261208.zh.md) 的 9.1–9.3、第 11 节第 5 步、12.17 和 15.4。本文只写怎么做，不改那里已经定的事。所有者的相关原话：

- 「远程执行主机走 SSH 这个很重要啊 不能往后放」（12.19）
- 「两条都按建议」（12.17：研究类准入在本地、账户类在远程，远程 Live 每次启动要口令）
- 「不会再有部署的web服务了」（2026-12-08）

## 1. 现在的样子

远程主机上，浏览器经 OAuth2 Proxy 进远程 Web。远程 Web 再把 `/api/live/*` 转给 Live 控制的私有 Unix 套接字（`ide/research_graph/live_proxy.py`），把 `/api/paper/*` 转给 `paper-router:8767`。两个控制都直接读远程的研究账本副本：

- Live 准备（`live/control.py` `_stage` → `live/runs.py` `stage`）在研究副本的最新提交上读候选源码，检查历史检验（`live/admission.py` `unfalsified`），找回放依据（`runs._evidence`），按钱包余额的回放也在远程的子容器里跑（`live/wallet_replay.py`）。
- 首次启动时，Live 问自己的服务进程 Paper 是否对得上（`live/reconcile.py`），对账读 Paper 库和市场目录，比较在 Live 控制的子容器里跑。
- 预检前 Live 也在研究副本上核对这次运行的候选（`control._operation` 调 `runs.review`）；运行中的 Live 每月初从市场目录补写成分文件（`runs.write_months_locked`）。
- Paper 启动（`paper/runs.py` `start`）也从研究副本拷源码。

工作站上的 IDE 没有 Live（`LIVE_NOT_CONFIGURED`），只有 Demo 专用控制（`deploy.live_demo`）。

## 2. 目标形态

```
本地（用户电脑，服务镜像）                         远程执行主机
┌───────────────────────────┐   ssh trade-exec@host   ┌──────────────────────────────┐
│ IDE Paper/Live 页面        │ ─────────────────────► │ sshd: 强制命令 exec-gateway   │
│  选择执行环境：本地 / 远程   │   一次请求一个连接       │   └► …/trade-exec/run/api.sock│
│ 研究类准入（产品代码）       │                        │        exec-api（服务镜像）    │
│ 比较与对账（本地计算）       │ ◄───────────────────── │          ├► Live 控制套接字    │
│ 账本、市场目录、Paper 记录   │   执行记录、日志、状态    │          └► paper-router      │
└───────────────────────────┘                        └──────────────────────────────┘
```

远程不开公网端口，只开 sshd。

## 3. 执行接口：SSH 上的一次一请求

### 3.1 三层，各管一件事

| 层 | 在哪里 | 谁装 | 管什么 |
|---|---|---|---|
| 本地传输（`ide/research_graph/exec_remote.py`） | 本地 IDE 容器 | IDE 镜像 | 起 `ssh`，固定主机密钥、只用指定私钥、`BatchMode`，把一个请求写进 stdin，读回一个应答 |
| 网关（`deploy/remote/exec-gateway`） | 远程主机，sshd 的强制命令 | 主机管理账户，按第 7 节 | 只认一种帧格式；只连 `/var/lib/trade-exec/run/api.sock`（`/run` 开机即清空，所以不放那里）；不解析业务，不读任何文件；上限放宽到 32 MiB，按路由的上限由执行接口管 |
| 执行接口（`ide/research_graph/exec_listener.py`） | 服务镜像里的独立进程（compose 服务 `exec`，E1 起），随版本移动 | 发布控制 | 路径白名单：`/api/live/*` 转 Live 控制套接字，`/api/paper/*` 转 `paper-router:8767`；其余一律 404。远程 Web 今天已经能连到这两处；撤掉 Web 时（PR E）这个容器只剩这个套接字 |

网关只用 Python 标准库，一个文件，装好以后很少变；业务白名单放在随版本发布的执行接口里。这样主机配置改动只有第 7 节那一次，以后的版本只换容器。

### 3.2 帧格式

一次 SSH 连接只带一个请求，连接结束即请求结束，没有会话、没有长连接：

- 请求（stdin）：一行 JSON `{"method": "GET"|"POST", "path": "/api/...", "body": <JSON 或 null>}`，总长不超过 64 KiB（和现在 `live_proxy.MAX_BODY` 一样）。
- 应答（stdout）：一行 JSON `{"status": <HTTP 状态>, "body": <JSON>}`，不超过 4 MiB（`shared.exec_ssh.MAX_ANSWER`）。
- 网关和执行接口都不重试。没有完整应答时，本地回 `EXEC_RESPONSE_UNKNOWN`（远程执行接口自己没拿到上游应答时，照现在的规矩回 `LIVE_RESPONSE_UNKNOWN`，Paper 为 `PAPER_UNAVAILABLE`），页面按请求 ID 查询原请求的结果。`ssh` 确定没连上（拒绝连接、认证失败、解析不了主机名）时回 `EXEC_REMOTE_UNAVAILABLE`，表示什么都没发出。Paper 的事件流不经 SSH（`EXEC_NO_STREAM`），页面轮询。Live 的账户操作已有请求 ID 与幂等（`live/control.py` `_require_unused`、`runs.sent_locked`），Paper 有 `op_id`，所以断线后再发同一请求是安全的。通知设置没有请求 ID，再发就是再做一次（它不碰账户）。

日志尾巴这类读操作也是一次一请求，页面按现在的节奏轮询（9.4「不做本地副本」）。

### 3.3 本地这一侧

- 本地登记：`python3 -m deploy.exec_register --data <TRADE_DATA> --host <主机>`（见下一条的文件）。
- IDE 新增路由前缀 `/api/exec/remote/live/*` 与 `/api/exec/remote/paper/*`：去掉 `/api/exec/remote` 前缀后经 `deploy/exec_ssh.py` 发到远程；`/api/live/*`、`/api/paper/*` 保持指本地。页面按所选执行环境选前缀。浏览器侧的同源与令牌检查和本地写操作完全一样（`live_proxy.forward` 的检查原样复用，只换掉最后一跳）。
- 远程登记：`<TRADE_DATA>/remote/` 下 `host.json`（`host`、`port`、`user`）、`known_hosts`（主机密钥，登记时由用户对照主机上打印的指纹确认，不做首次信任）。私钥 `remote/id_ed25519` 由登记时本地生成，公钥交给用户装到远程（第 7 节）。私钥只挂进 IDE 容器，只读，不进 Agent 能读的工作区。
- 没有登记远程时，远程选项不可选，接口回 `EXEC_REMOTE_UNCONFIGURED`。

### 3.4 为什么不用端口转发或 Unix 套接字转发

`ssh -L` 转 TCP 或 `StreamLocal` 转套接字都要打开 sshd 的转发；转发能连到受限账户有权限连的任何套接字（例如全局可写的 D-Bus），而强制命令只能连一个固定路径。强制命令也让 `restrict` 关掉所有转发、终端、代理转发和 `~/.ssh/rc`。

## 4. 远程 Live 的准入拆分

### 4.1 远程 Live 控制的新模式：只执行

Live 控制的配置快照增加模式（`execution_only`）。只执行模式下没有 `research_ledger`、不读 `market_root`，不跑按钱包余额的回放。准备、预检、启动、停止、对账、日志的语义不变，拒绝码不变（9.3「检查项和拒绝码不变，变的只是在哪里执行」）。本地 Live 和 Demo 专用控制仍是现在的完整模式，读本地账本。

### 4.2 准备：本地做研究类检查，远程收材料

本地 IDE 的 Live 页面对远程准备时，先在本地服务镜像里跑研究类检查，再把结果发给远程。检查就是今天 `runs.stage` 里研究的那部分，抽成一个函数 `live.admission.dossier(...)`，本地完整模式的 `stage` 也改为调它，保证两处是同一段代码：

1. 在本地账本最新提交上读候选（`runs.runnable`），得 `research_at`、源码、`source_sha256`、`entry_class`；
2. 历史检验（`admission.unfalsified`）；
3. 回放依据（`runs._evidence`），比对的执行镜像是**远程宣告的**运行时 digest（远程 `/api/live` 列表返回它，本地用同一 digest 的镜像做 `--describe`）；
4. 按钱包余额的回放在本地跑（本地有账本和运行时镜像）；钱包余额来自远程预检读到的值（预检结果在 `status` 里，今天页面已经这样拿）；
5. 成分（`market.universe.selection`）和合约条款（`runs._market_terms`）从本地市场目录取。

本地发给远程的 `prepare` 请求体多一个 `dossier`：

```
{"research_at", "candidate": {strategy_id, revision}, "source": {source_sha256, entry_class},
 "source_text", "universe", "market": {market_day, terms}, "runtime_digest", "evidence": [...],
 "history": {state, line, judged_on}}
```

远程只执行模式的 `stage` 不读账本，只核对它能核对的：`sha256(source_text) == source_sha256`；`universe` 能被 `read_universe` 读出这些合约；`runtime_digest` 等于远程配置的配对运行时（不等就拒绝 `LIVE_IDENTITY_CHANGED`）；`history.state == "passed"`（否则按原码 `LIVE_CANDIDATE_FALSIFIED` / `LIVE_HISTORY_UNDECIDED`）。然后与完整模式同样落盘：源码、成分、manifest 照旧（D1 实施时不另存整份材料：除历史检验的结论外各项都已在 manifest、`strategy.py` 与 `universe.json` 里；结论在这里核对，与完整模式一样不存，没有读它的地方）。运行器自己的检查不变：钱包在依据余额的 10% 内（`LIVE_EVIDENCE_BALANCE`）、平仓、账户模式、杠杆、现金底线。

`review` 在只执行模式下显示 manifest 里的材料，不再去账本核对（远程没有账本）。

### 4.3 启动：本地对账，远程核口令

首次启动之前，本地对账（`live.reconcile.require` 的逻辑在本地跑，读本地 Paper 记录，或第 5 节从远程读回的记录），通过后把结果一起发：

```
POST /api/live/runs/<run_id>/start
{"request_id", "confirm_real_orders": <source_sha256>, "passphrase": <口令>,
 "paper": {"paper_id", "state": "reconciled", "source_sha256"}}
```

远程只执行模式：`paper.state == "reconciled"` 且 `paper.source_sha256` 等于 manifest 的，才当作对账通过（D1 不把 `paper` 写进 `launch_requested` 行：没有读它的地方，完整模式也不存对账结论）；然后核口令（第 6 节）；然后照旧检查密钥权限、账户槽、运行器。

### 4.4 远程仍然检查的（账户类）

密钥权限与 IP 限制（`key.require_limits`，启动前和运行中每 `key.CHECK_SECONDS`）、同一账户只有一个运行（`account.jsonl` 槽）、运行时 digest 一致、运行器里的时钟、账户模式、平仓、杠杆、现金与预算。这些今天就在远程，代码不动。

### 4.5 这道关口防什么

研究类结果由本地发送，远程无法独立验证：拿到本地 shell 的人可以伪造材料。远程补上的是口令（只有用户本人知道）和受限的 SSH 账户（有私钥也绕不过 Live 控制）。这与 9.3 写的威胁模型一致：防 Agent 或脚本擅自启动，防不了已经完全控制用户电脑的人。

## 5. 比较与对账挪回本地

- 远程 Paper 的执行记录经执行接口读回：新增只读路由 `GET /api/paper/runs/<paper_id>/records`，返回 `paper compare` 需要的那部分（订单、成交、权益分钟、归档区间），格式就是 Paper 库表的行，不新增存储字段。
- 本地的比较（`paper/compare.py`）和 Live 对账（`live/reconcile.py`）改为接受"记录来源"：本地 Paper 库，或远程读回的行。计算、门槛（Gate A）和结果都在本地，只在内存，不落本地副本（9.4）。
- Live 与回放的每日比较（`live/daily.py`、`live/compare.py`）同理，从远程读回 Live 执行目录的事件和成交。
- 远程 Paper 的源码也由本地发：`paper start` 请求体带源码、成分、条款，远程不读账本。Paper 启动前的"最近两天回放复现"检查（`recovery_diverges`）在本地跑。

**市场数据（9.3 的待核实）。** Paper 运行器在远程要读月度成分文件和预热 K 线。成分文件由本地在启动时随请求发送，每个月的新文件由本地在月初补发（与 Live 的 `write_months_locked` 同样只写一次）。预热 K 线：先实测池子策略的预热跨度；若本地能在请求的 4 MiB 上限内发送就本地发，否则远程保留按运行需要的最小导入（只导这次运行的合约、只导预热跨度），不跑全量导入。这一项在第 5 节对应的 PR 里先测再定，结论写回本文。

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

两个账户：

| 账户 | 用途 | 密钥 |
|---|---|---|
| `trade-exec` | 本地 IDE 连接执行接口 | 本地登记时生成的那把，产品持有 |
| 所有者自己的管理账户 | 安装、升级、设置口令 | 所有者自己的，产品和 Agent 都不持有 |

`trade-exec` 的约束：

- `/etc/ssh/sshd_config.d/trade-exec.conf`：
  ```
  Match User trade-exec
      ForceCommand /opt/trade-exec/exec-gateway /var/lib/trade-exec/run/api.sock
      DisableForwarding yes
      PermitTTY no
      PermitUserRC no
      PermitTunnel no
      AuthenticationMethods publickey
      AuthorizedKeysFile /etc/trade-exec/authorized_keys
  ```
- `/etc/trade-exec/authorized_keys` 属主 root、0644，每行 `restrict,command="/opt/trade-exec/exec-gateway /var/lib/trade-exec/run/api.sock" ssh-ed25519 ...`（`python3 -m deploy.exec_register` 打印这一行）；账户自己的家目录里没有可写的 `.ssh`。
- 账户不进 `docker` 组，不进 `sudo`；家目录 `/var/empty/trade-exec`，属主 root，不可写；登录 shell `/bin/sh`（强制命令要靠 shell 执行，所以不能是 `nologin`；交互 shell 被 `ForceCommand` 和 `PermitTTY no` 挡住）。
- 只属于 `trade-exec-api` 组；`/var/lib/trade-exec/run/` 属主 root:trade-exec-api、2750（设置组 ID，套接字因此属于这个组），里面只有 `api.sock`（0660，由以 root 运行的远程 Web 创建）。

`deploy/remote/` 新增 `exec-gateway`、`trade-exec.sshd.conf`、`install-exec.sh`（由管理账户以 root 运行：建账户、建目录、装网关、`sshd -t` 并用 `sshd -T` 核对实际生效的设置后重载）和 README 的「Execution over SSH」一节。产品代码不执行其中任何一步；Agent 只写代码和步骤，在主机上运行要先问所有者。

验收（主机上由所有者执行或授权后执行）：用 `trade-exec` 的密钥 `ssh -tt` 拿不到终端；`ssh ... ls`、`ssh -N -L`、`ssh -W`、`scp`、`sftp` 全部失败；`ssh ... < 非法帧` 回 400；`ssh ... < '{"method":"GET","path":"/api/live"}'` 回 Live 列表。

## 8. 实施顺序

| PR | 内容 | 上线条件 |
|---|---|---|
| A | 本文 | — |
| B | 第 3 节：网关、执行接口套接字、本地传输、IDE 的 `/api/exec/remote/*`、第 7 节的主机文件与步骤。**Live 在执行接口上只读**：POST 一律 `EXEC_LIVE_READ_ONLY` | 可单独上线：Paper 与 Live 的读走 SSH；Live 的操作仍只在远程 Web（有登录）上 |
| C | 第 5 节的比较：远程已封存 Paper 运行的记录读回（`GET /api/paper/runs/<id>/records` 分页），本地 `paper compare --remote` 在本地市场上回放比较；本地 `paper serve` 的 `POST /api/paper/remote/runs/<id>/compare` | 可单独上线 |
| C2 | 第 5 节其余：Paper 启动由本地发源码与成分（先测预热数据）、Live 与回放的每日比较挪本地。Live 启动前的对账由 D 接上 C 的比较（它只为 Live 启动而做） | 可单独上线；每日比较要在 D 的只执行模式之后 |
| D1 | 第 4、6 节的远程一侧：Live 只执行模式（`live/dossier.py` 的 `build` 由完整模式与本地共用、`check` 由只执行模式核对）、口令（`live/passphrase.py`、`deploy/remote/exec-passphrase`）、主机上输入密钥（`deploy/remote/live-key`）、只执行模式下拒绝研究类读、不跑每日比较与月度成分补写。执行接口上的 Live 仍只读 | 可单独上线：主机不设 `TRADE_LIVE_EXECUTION_ONLY` 时行为不变 |
| D2 | 第 4 节的本地一侧：本地服务生成材料（含按钱包余额的回放）与远程 Paper 的对账结论（接 C 的比较）、IDE 拒绝页面自带的 `dossier`/`paper`、月度成分补发、执行接口按路由放宽准备请求到 16 MiB，并去掉执行接口上的 Live 只读限制；页面改动与 `ide-confirm-pages` 会话在 PR 描述里对齐 | 12.17 的"三样同时"：Live 操作只在 D2 里经 SSH 打开，口令和受限账户此时都已在。发版说明按顺序写主机步骤：设口令、在主机上存密钥、切只执行模式、再在本地选远程 |
| E | 撤掉远程 Web、OAuth、对外入口、研究副本、研究镜像的计划（ceremony audit D1、D2） | 写在 D 合并之后 |

远程主机切到只执行模式，是所有者在主机上改配置的一步（AGENTS.md：主机配置要所有者授权），写进 D 的发版说明，不由发布自动完成。

### 8.4 所有者的回答：密钥在远程主机上输入（2026-12-20）

问题是：撤掉远程 Web 后，远程 Live 的密钥经 SSH 上的执行接口保存（会经过本地 IDE 进程的内存），还是只在远程主机上本人输入。所有者的回答：「在远程主机上输入」。所以密钥由所有者在主机上运行的命令保存（第 6 节"密钥不经 SSH"），永远不经过 Agent 所在的电脑；执行接口上没有保存密钥的路。

### 8.5 设计盲审后的修正（2026-12-20）

不看实现说明的子 Agent 审了本文，以下按它的发现改定，D 照此实施：

- **本地 IDE 自己生成材料。** 本地 `/api/exec/remote/live/*` 的准备与启动，`dossier` 和 `paper` 由本地 IDE 服务调产品代码生成；页面发来的请求体里出现这两个字段就拒绝。否则本地任何脚本都能不经检查发一份"已对账"。
- **口令也管账户设置。** 只执行模式下改通知设置要口令（它是账户设置，AGENTS.md 要用户本人授权）；密钥按 8.4 只在主机上输入，经 SSH 一律拒绝；停止、对账、预检、自动恢复照 9.3 不要口令。
- **scrypt** 用 `maxmem=64 MiB`（默认上限下 `n=2**15, r=8` 直接报错）；重算出错一律是 `LIVE_PASSPHRASE_UNAVAILABLE`，不算一次输错。设置时口令至少 12 个字符。
- **限速在账户锁下读写**，并发连接不能各猜一次。限速可能被本地脚本用来持续锁住用户：接受这个代价（锁住只挡启动，不挡停止），页面写明"连续输错已暂停 15 分钟"。
- **口令文件**以只读挂进 Live 控制容器，只有失败记录可写。
- **请求大小。** 源码最长 8 MiB：只执行模式的准备请求上限放宽到 16 MiB（执行接口按路由设），远程记录读回按页（每页不超过 4 MiB）。
- **只执行模式仍要的东西。** `paper_ledger` 改为配置里自己的字段（今天由 `research_ledger` 的路径推出）；运行中 Live 的月度成分文件由本地每月初经 SSH 补发（只写一次，与今天同）；预检前的 `runs.review` 在只执行模式下只核对 manifest 自身（材料里的源码哈希与 `strategy.py` 一致）。远程 `stage` 仍做 `image.resolve(execution=True)`、`inspect_runtime`、`require_main_build` 和密钥绑定，manifest 的 `runtime` 由它得出。
- **`paper` 字段要核的不止源码。** 还要合约集合与 manifest 相同、Paper 运行的回放代码与执行镜像相同（今天 `reconcile.py` 核这两项）；只在首次启动核（今天 `runs.launch_locked` 也只在首次启动问对账），中断后的重启不要。
- **市场新鲜度。** 远程拒绝 `market_day` 比当前 UTC 日期早两天以上的材料（`LIVE_MARKET_TERMS`），本地市场目录过旧时不会拿旧成分开仓。
- **本地谁跑子容器。** 按钱包余额的回放和 Paper 比较在本地由服务镜像的 Live 准入代码经本地 docker-api 跑，和本地 Paper 一样的权限；D 写明挂载与 docker-api 的放行。
- **主机验收**用 `sshd -T -C user=trade-exec,...` 看实际生效的设置（`install-exec.sh` 已这样查），网关用 `python3 -IS` 运行，忽略 `PYTHON*` 环境变量和用户 site。账户口令设为 `*` 而不是锁定的 `!`：不用 PAM 的 sshd 连密钥登录也会拒绝锁定账户。
- **撤 Web 之前（E）** 必须先有 8.4 的答案：已有（主机上的 `live-key`），撤掉远程 Web 后密钥在主机上保存。

### 8.6 D2 的实施（2026-12-20）

- **本地谁读研究。** 本地 compose 新增 `live` 服务：Live 控制的第四种模式"只做研究"（快照格式 `live-admission-v1`）。它回答候选、历史检验、证据与按钱包余额的回放、Paper 对账，以及一次运行的材料（`GET /api/live/candidates/<id>/<rev>/material/<杠杆>/<合约>`）；一切账户操作答 `LIVE_ADMISSION_ONLY`。没有密钥文件或变量，研究和 Paper 账本用只读账户，市场目录只读挂载。
- **它怎么用 Docker。** 它自己的 docker-api 实例（`docker-api-live`，Paper 的规则：容器名 `trade-paper-`、运行时镜像），挂载只放行它自己的目录。docker-api 不放行服务镜像的子容器，所以按钱包余额的回放和 Paper 比较是它容器里的子进程（`live wallet-replay`、`live paper-compare`，内存不够时内核先杀它们），回放的各阶段仍是运行时容器，名为 `trade-paper-live-wallet-<root>`。
- **IDE 怎么连它。** 套接字 0660，归 `TRADE_GID`；IDE 以 `group_add` 加入这个组，套接字所在的卷只读挂进 IDE。没有用 `--live-router`：那条路要求对端是发布主机的登录路由，本地没有。
- **IDE 加什么。** 准备：向本地控制读材料，加为 `dossier`。启动：经 SSH 读远程这次运行的候选、源码哈希和合约，首次启动向本地读 Paper 对账，对上了（源码哈希相同、带回放代码）才加 `paper`，否则在本地答 `LIVE_PAPER_UNRECONCILED`，口令不发出去；重启不读本地，`paper` 为空。页面自带 `dossier` 或 `paper` 一律 `EXEC_REQUEST`。本地控制不在时答 `EXEC_ADMISSION_UNAVAILABLE`，什么都不发给远程。
- **执行接口。** 每个 Live 操作转发前先读 Live 控制的列表，它说自己是只执行模式才转发，否则 `EXEC_LIVE_READ_ONLY`。准备请求上限 16 MiB，其余 64 KiB；同时最多读两个准备请求，第三个答 `EXEC_BUSY`。
- **页面。** 远程 Live（IDE 有 `--remote` 而没有本机 Live 时，页面带 `trade-live=remote`）的读写走 `/api/exec/remote/live`。远程控制是只执行模式时，启动和改通知前弹出口令框（`type=password`、`autocomplete=off`），口令只交给这一次请求，不保存；没有回答的请求"再发一次"时不带口令。
- **留到后面。** 运行中远程 Live 的月度成分补发；远程上跑的 Paper 运行的对账（本地控制只对账本地 Paper 记录里的运行）；`docker-api-live` 只放行它自己的容器名前缀（今天它与 Paper 共用 `trade-paper-` 的名字空间，要改 docker-api）。

## 9. 情况矩阵（实施时逐项有测试或主机验收）

| # | 情况 | 期望 |
|---|---|---|
| T1 | 主机密钥与登记不符 | `ssh` 失败，本地回 `EXEC_REMOTE_HOST_KEY`，不发请求 |
| T2 | 请求帧超长、非 JSON、多行、方法不是 GET/POST、路径不在白名单 | 网关或执行接口回 400/404，不连上游 |
| T3 | 上游套接字不在 | 503，不重试 |
| T4 | 应答超 4 MiB 或连接中途断开 | 本地回 `EXEC_RESPONSE_UNKNOWN`，页面按请求 ID 查询 |
| T5 | 同一写请求因断线再发 | Live 按请求 ID 不重复（现有），Paper 按 `op_id` 不重复（现有） |
| T6 | `trade-exec` 试图拿 shell、转发、scp、sftp、写文件、连 docker.sock | 全部失败（主机验收） |
| A1 | 本地材料的 `source_text` 与 `source_sha256` 不符 | `LIVE_IDENTITY_CHANGED`，不写运行 |
| A2 | 材料的运行时 digest 不是远程配对的 | `LIVE_IDENTITY_CHANGED` |
| A3 | 材料的历史检验不是 passed | `LIVE_CANDIDATE_FALSIFIED` / `LIVE_HISTORY_UNDECIDED` |
| A4 | 材料没有回放依据 | 可准备、可预检，启动 `LIVE_EVIDENCE_MISSING`（现有） |
| A5 | 依据余额与钱包差超 10% | 运行器 `LIVE_EVIDENCE_BALANCE`（现有） |
| A6 | 启动不带 `paper` 或其源码哈希不符 | `LIVE_PAPER_UNRECONCILED` |
| A7 | 本地完整模式与远程只执行模式对同一候选得出的材料 | 字节一致（同一个 `admission.dossier`） |
| A8 | 只执行模式收到不带材料的准备 | `LIVE_CONFIG` |
| A9 | 完整模式（本地 Live、Demo）收到带材料的准备 | `LIVE_CONFIG`：本地永远自己读账本 |
| P1 | 口令文件不存在 | `LIVE_PASSPHRASE_UNSET` |
| P2 | 口令错 | `LIVE_PASSPHRASE_WRONG`，记一次失败 |
| P3 | 15 分钟内第 6 次（含正确口令） | `LIVE_PASSPHRASE_LOCKED` |
| P4 | 控制重启后 | 失败记录仍在，限速照算 |
| P5 | 自动恢复、停止、预检、对账 | 不要口令；保存密钥只在主机上（`live-key`），经 SSH 回 `LIVE_KEY_ON_HOST` |
| P6 | 同一启动请求断线再发 | 已有 `launch_requested` 时不再核口令也不再启动（`sent_locked` 先于口令） |
| P7 | 口令出现在日志、生命周期记录、错误信息、浏览器存储 | 都不出现（测试搜全部输出） |
| P8 | 本地 Live（完整模式）启动 | 不要口令，行为不变 |
| R1 | 远程离线 | 页面显示最后一次读取时间与错误（9.4），不显示陈旧状态为当前 |
| B1 | PR B 之后、D 之前经 SSH 发 Live 的 POST | `EXEC_LIVE_READ_ONLY`，不到 Live 控制 |
| A10 | 页面请求体自带 `dossier` 或 `paper` | 本地 IDE 拒绝，不转发 |
| A11 | 材料的 `universe` 与请求的合约不同 | `LIVE_UNIVERSE` |
| A12 | 材料的 `market_day` 过旧 | `LIVE_MARKET_TERMS` |
| A13 | 只执行模式下的历史检验、候选、依据读路由 | 明确拒绝（不是 500） |
| A14 | 中断后的自动重启与手动重启 | 不要口令、不再核 `paper` |
| A15 | 运行中跨月 | 本地补发成分文件；没收到时运行器照旧拒绝新开仓 |
| A16 | Paper 恢复（resume） | 不读市场目录也能恢复，或明确拒绝 |
| P9 | 只执行模式下改通知（测试发送除外） | 要口令 |
| P10 | 并发的错误口令请求 | 账户锁下逐个记数，不能并发猜 |
| P11 | scrypt 重算出错 | `LIVE_PASSPHRASE_UNAVAILABLE`，不记失败 |
| H1 | 发布交接中的请求 | `LIVE_RELEASE_UNAVAILABLE`（现有），经 SSH 原样返回；候选 Web 预热时不抢套接字，旧 Web 停了才接手 |
| H2 | 主机密钥轮换 | 本地 `EXEC_REMOTE_HOST_KEY`，用户重新登记 |
| H3 | 请求或应答超过上限 | 413 或 `EXEC_RESPONSE_UNKNOWN`，不截断转发 |

开发完成后，按 AGENTS.md 由不看实现说明的子 Agent 做盲审（只给 base、分支和本节矩阵），再由新的子 Agent 跑 product-doctor 的改动检查。
