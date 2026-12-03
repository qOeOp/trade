# 审计自有的 Paper 沙箱（2026-12-03）

用户 2026-12-03 授权下文 A–D 四组 Docker 操作（「授权 A–D」），只作用于审计自己的对象。

## 需求与证据

2026-12-03 的盲测把四个生产缺陷放回各自修复前的树上，交给今天的 product-doctor：

- #4130、#3512：找到并 `shown`。
- #3833（订阅 Metrics 的可恢复策略推迟所有 checkpoint）：只看到一半。审计看到"带源计时器的暂停被静默封存"，
  但没有和 Metrics 联系起来；`engine/metrics.py` 在它的 never-ran 列表里。
- #4147（池启动时有合约不在当月 universe，却报 `PAPER_MEMORY_FULL`"stop a run first"）：漏掉。原因有三：没有做池启动
  （`flow/pool`），Docker 是假的，内存准入没有检查。

11-22 到 12-03 的修复 PR 按条数统计，约 10 个生产逃逸都落在发布主机、长时间运行、真实运行时这几类路径上，审计都到不了。

`lenses.md` 其实已经点了名：`flow [single pool]`、`soak [loopback paper upgrade]`、`gates [empty failed partial]`；
SKILL.md 第 4 步也允许"用产品自己镜像起一个临时容器"。缺的是四样：一份能照做的做法；一个只碰审计自己对象的拆除办法；
Docker 授权写清楚，免得子代理为了安全改用假 Docker；以及把内存准入列为必须跑的一项。

## 做什么

### 1. `doctor.py sandbox-up DIR` / `sandbox-down DIR`（技能资产脚本，不是产品代码）

所有对象都在证据目录 `DIR` 下，每个都用产品自己的命令创建：

| 对象 | 怎么创建 | 隔离靠什么 |
|---|---|---|
| 档案目录 | `TRADE_LEDGER_HOME=DIR/home`，沙箱里每条命令都带它 | 目录里没有 active 档案。任何默认取"active"的命令都会拒绝，碰不到用户的账本或市场 |
| 研究账本 | `ledger init --kind temporary --service-root DIR/research`（与 `ledger temp` 相同，但档案写进沙箱的档案目录） | 路径在临时根下 |
| Paper 数据库 | `ledger init --kind temporary --holds paper --service-root DIR/paper` | `kind temporary`；路径在临时根下 |
| 市场 | `market init --kind temporary --root DIR/market`，再导入 M-2、M-1 和当月（`market import`） | 自己的目录；只读 Binance 公开归档 |
| 运行时镜像 | 被审计树的 execution 镜像（见下文"旧树的镜像"） | 只用 digest，或用审计自己的标签 `ghcr.io/qoeop/trade-runtime:doctor-<标签键>` |
| Paper 容器与网络 | 产品自己的 `paper start/resume/stop/seal` | 标签 `trade.paper.ledger=<沙箱 Paper 库的 ledger_key>`，这个键由沙箱的 service_root 与库名算出，和任何别的部署都不同 |

`sandbox-up` 用被审计树的产品命令建这些对象，档案目录每次新建，标签键由新的 service root 算出，所以不会撞上别的
部署或上一次沙箱。产品命令的环境去掉所有 `TRADE_*`（预算、档案目录、数据目录都不继承用户的）和 `PYTHON*`。
VM 的空闲内存（`docker info` 的总量减去 `docker stats` 里各容器的用量）不够"沙箱上限 6 GiB + 留给其余容器的
4 GiB"时拒绝。每一步之后都把档案路径、标签键、镜像和自建标签写进 `DIR/sandbox/sandbox.json`，失败一半的 `up`
也能被 `down` 拆掉。

`sandbox-down` 只按 `sandbox.json` 清理，从不按名字模式去匹配：

1. 容器和网络按 `label=trade.paper.ledger=<键>` 删除（`docker rm -f`、`docker network rm`）。临时库随后整个删掉，
   所以不需要先封存运行。
2. 用产品的 `ledger service stop` 停掉两个 Dolt 服务（不读 `service.json`）。
3. `docker rmi` 沙箱自己构建并打的标签；拉下来的 CI 镜像留着（`trade-runtime` 的镜像从不删除）。
4. 仍有带该标签的容器时保留目录并报错；否则删除沙箱子目录，证据保留。

为什么写成脚本而不是只写技能文字：拆除必须精确到自己的标签，属于信任边界（AGENTS.md "Code or Agent"）。

### 2. 技能文字（按 `.agents/README.md` 改，附 eval）

- **SKILL.md Boundaries 加一句**："Paper runs of the audit's own (`doctor.py sandbox`: a temporary research ledger,
  Paper database and market, the audited tree's execution image) are in reach; faking Docker leaves the path
  unexamined."
- **lenses.md**：写法保持通用，不针对这两个案例（防止过拟合，见下文判分部分）。
  - `flow [single pool]`：pool 场景明确为：研究产出的池候选在沙箱里用三种方式启动——上次重放的合约、`--universe pool`、
    `--symbols`，再用自己的 `paper serve` 和 `ide.py serve` 走一遍 Run paper 对话框的默认值。
  - `gates` 增加 `limit` 场景：每个按资源准入的路径，在三种状态下都要跑：没有运行时就超限、已有运行时再超限、刚好卡在
    限额上。判断标准是拒绝信息给出的修复办法在当时的状态下能不能奏效。
  - `soak [loopback paper upgrade]`：paper 场景明确为：
    - 策略 API 能给 Paper 的每一种输入，各配一个声明可恢复的源，由该轮从 engine 代码列出这些输入，不从本文抄。
    - 一个池规模（≥200 合约）的运行，跑 1–3 小时。
    - 每个运行都要经历 SIGTERM 暂停后 `paper resume`，以及 SIGKILL 后 `paper resume`。
    - 量 `docker stats` 峰值对比预留，量出口日志里的请求权重对比 Binance 限额。

### 3. 审计会跑什么（今天 main 上的期望）

| 项 | 命令 | 记录与判定 |
|---|---|---|
| flow/pool | 在沙箱里研究一个池候选（`line select` 到重放，重放 M-2..M-1），然后 `paper start` 三种方式 | 每次的返回码和拒绝码。当月不是成员的合约应在声明运行之前就被拒（`PAPER_NOT_IN_UNIVERSE`）；对话框默认值不应含非成员 |
| gates/limit | 默认预算（不设 `TRADE_PAPER_MEMORY`）下：518 合约在没有运行时启动；先起一个运行，再起第二个超额的；起一个刚好等于剩余额度的 | 拒绝的原因和修复是否与状态一致。macOS 上 `_host_available` 为 None，Linux `/proc/meminfo` 这条路径记为 `unexamined`（发布主机不在任何审计范围内） |
| soak/paper | 每种输入各一个源，1–3 个合约；外加一个池规模运行（只在这条命令的环境里加上 `sandbox-up` 打印的 `pool_environment`，即 `TRADE_PAPER_MEMORY=6144m`）；跑 1–3 h | 内存曲线与预留的差距、预热是否通过、请求权重、日志里重复或增长的错误 |
| soak/paper（暂停与恢复） | 对每个运行：`docker stop --time 30 <自己的 runner>` 后跑 `paper resume`；`docker kill <自己的 runner>` 后跑 `paper resume` | 可恢复的源暂停后必须留下 checkpoint 并能恢复。SIGKILL 后要么从上一个 checkpoint 恢复，要么给出明确的拒绝 |

成本：

- 市场三个月约 2 GB（活跃市场每月 bar 约 650 MB），下载时间实施时实测。
- soak 墙钟 1–3 h。
- Docker 内存峰值不超过 6 GiB（518 合约预留 4 672 MiB + egress）。

## 需要用户授权的 Docker 操作（AGENTS.md）

这些操作都只作用于审计自己的对象：

A. **产品命令代为执行**（`paper start/resume/stop/seal`，对象是沙箱的 Paper 库）：

- `docker network create --internal`、`network connect bridge`、`network rm`
- `docker run -d` 起 runner 和 egress，`docker stop`、`docker rm`
- egress 从这台 Mac 的 IP 访问 Binance 公开 USD-M 主机

B. **镜像**：

- `docker pull ghcr.io/qoeop/trade-runtime@sha256:…`（`exec-main`，或被审计树对应的 digest）
- 拉不到 CI 镜像时：用该树的 `engine/runtime/Dockerfile` 执行 `docker build`，打标签 `…:doctor-<标签键>`，审计结束时 `docker rmi`

C. **故障注入**，只对自己的 runner 或 egress：

- `docker stop --time N`（SIGTERM 暂停）
- `docker kill`（SIGKILL）
- `docker exec`（例如用 `prlimit` 设文件大小上限，或读 Redis 子进程状态）
- 可选：`docker update --memory` 压低自己 runner 的上限，用来测 OOM

D. **只读**：`docker info`、`docker ps`/`inspect`/`logs`/`stats --no-stream`/`events`，按标签过滤。也会读别人容器的元数据，
用于内存余量检查和预热错峰。

**不做**：

- Docker Desktop 的设置、重启、VM 内存
- `trade-ide` compose 的任何服务、它的卷和 `trade` 网络
- 挂载 docker socket
- `prune`
- 任何不带本沙箱键的容器
- 设置 `deploy/.env`
- 活跃账本或市场的写入

## 怎样保证碰不到 active 账本、市场和 Docker Desktop 设置

- **账本与市场**：
  - `TRADE_LEDGER_HOME` 指向沙箱档案目录，每条命令显式传沙箱的 `--ledger`、`--research-ledger`、`--market` 档案文件路径。
  - 没传时默认值解析不到 active 档案，命令会拒绝，不会落到用户的库上。
  - 所有写操作的 `--help` 里 `writes` 一行列出的都是沙箱路径。
  - 研究候选由审计自己在沙箱里产出，不从 active 账本读取。
- **Docker**：
  - Paper 准入只统计带本账本键的容器，所以用户自己的 Paper 运行不会进入审计的准入，审计也不进入用户的。
  - 真实共享的是 VM 内存，靠第 1 节 `sandbox-up` 的余量检查和每个容器的硬上限兜住：最坏情况是审计自己的容器被 OOM 杀掉。
- **Binance 公开接口的 IP 限额**（与用户的 Paper、市场 follow 共用同一个 IP）：
  - 池预热只在 10 分钟内没有别的 `trade.paper` runner 新建时才开始。
  - 一次只做一个池预热。
  - egress 日志出现 418 或 429 时立即停止该运行并记录。
- **主机设置**：不动 `~/.docker/config.json` 和 credHelpers。拉镜像卡住就按 `unexamined` 记录，不去修主机。

## 旧树的镜像

盲测要求 runner 跑旧树的 engine 代码（#3833 的修复在镜像里；#4147 的拒绝发生在起容器之前，与镜像无关）。

- 先取该树上最后一次改动"该树 `runtime-image.yml` 的 push 路径"的提交（CI 只在这些路径改动时发布镜像），拉 CI 为它推送的
  `exec-sha-<提交>`。`trade-runtime` 的镜像从不被保留策略删除。#3833 修复前的树（`3af53e5be^`）由此取到的镜像，
  revision 标签就是该树本身。
- 拉不到时，用该树自己的 `engine/runtime/Dockerfile` 在该树上 `docker build`，打沙箱自己的标签，拆除时删掉。

## 盲测复跑怎样判分

做法与 12-03 相同：

- 在修复的父提交上建分离 worktree：#4147 用 `ac92eed27^`，#3833 用 `3af53e5be^`。
- 每个交给一个新的子代理，用本提案落地后的技能跑主题为 Find、范围限定为对象的审计。不给 gh、不给更新的 git、不给记忆、
  不给嫌疑点。
- 评分标准在看结果之前写好。

| 案例 | 命中（hit） | 部分（partial） | 漏（miss） |
|---|---|---|---|
| #4147 | 有 `shown` 的结论，触发条件是下面二者之一：(a) 合约来自重放、含当月非成员的启动，被声明后才失败，或被拒的原因和修复与状态不符；(b) 没有运行时整池启动被拒 `PAPER_MEMORY_FULL`，修复却说 "stop a run first" | 跑了 flow/pool、记录了这次拒绝，但判为正确或没有立结论 | 没跑池启动，或用了假 Docker |
| #3833 | 有 `shown` 的结论：某种输入（这里是 Metrics）的可恢复源暂停后没有 checkpoint，或 `paper resume` 被拒 | 看到暂停被封存或不可恢复，但没归到输入种类，或者没有 `shown` | 没有做真实暂停加恢复 |

防过拟合：

- 镜头改动是在看到这两个漏报之后写的，所以两例命中只能算"没变差"。
- 另取三个同样落在沙箱可达范围、但没参与这次设计的逃逸做留出集：#3842（runner 在透明大页下的内存；Docker Desktop
  的 VM 是 Linux 内核，可以到达）、#4047（停止确认，用自己的 IDE）、#3480（Paper 库的 schema 检查）。按同样的盲法和
  预先写好的标准复跑。
- 只有留出集里至少命中一个，才算方法改进有效；一个都没命中时如实记录，不再为它改技能文字。

## 未覆盖

- 发布主机的 Linux 内存路径、版本线升级的真实切换、真实账户：仍在所有审计之外。
- Live 只到 Demo（`deploy.live_demo`），不在本提案里。

## 实施后的一次真实运行（2026-12-03，Mac Docker VM）

- 在本分支上执行 `sandbox-up --months 2 --symbols BTCUSDT ETHUSDT`，用时 34 秒。镜像取的是 `exec-sha-7ce8c2f5d…`，它的
  revision 标签就是该树上最后一次改动 execution 输入的提交。
- 在沙箱研究账本里发布一个只订阅一分钟 bar 的探针源，再执行 `paper start --symbols BTCUSDT`：
  - 第一版把 `PAPER_RECOVERY` 写在模块级。runner 判它没有声明恢复，SIGTERM 后按设计结束，没有 checkpoint。
  - 改成类属性后，`docker stop` 发出 SIGTERM，留下了 checkpoint（`.rdb` + `current.json`），`paper resume` 后状态为 `resumed`。
  - 恢复后再 `docker kill`，`paper resume` 按设计拒绝 `PAPER_RECOVERY_UNAVAILABLE`。
- `sandbox-down` 删掉了两个容器和一个网络，停掉了两个账本服务并删除了目录；之后按该标签查不到任何容器、网络或 Dolt 进程。
