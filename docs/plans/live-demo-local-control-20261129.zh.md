# 工作站上的 Demo 专用 Live 控制（2026-11-29）

状态：已实施（`deploy/live_demo.py`、`deploy/live_configuration.py` 的 `live-demo-v1` 快照与 `LIVE_DEMO_ONLY` 拒绝码，之后 #3922、#5045 续改，2026-12-14 核对）。

## 需求

用户 2026-11-29 指出"只有用户在 Live 页面保存 Demo key"这条规则是自己给自己带脚铐，选了方案 2（「我选2」）：
产品在运行时从 `.env` 读取 Binance Demo Trading 的 key，只限 `demo` 环境。目标是 Agent 在工作站（Mac）上不需要用户
任何一步，就能准备并启动一次 Demo 运行。真实账户的 key 仍只能由用户在 Live 页面保存，Agent 仍不启动 `live` 运行、
不碰真实订单。Demo 的价格和资金费率不是归档的，Demo 比较永远不是 Live 与重放一致的证据。

已有事实：

- Live 和 Demo 运行都经过 Live 控制。它唯一的根在发布主机的 `/var/lib/trade-release/live-root`，权限来自发布状态
  （`live/authority.py`："no standalone fallback"）。工作站没有 Live 控制（`deploy/README.md`）。
- 发布主机上所有 key 共享**一个**运行/对账槽位：Demo 运行占着它时，用户的真实 Live 运行无法开始。
- 存有 Demo key 名字的 `.env` 在工作站主检出目录，发布主机上没有。
- key 按环境存在 `credentials/<environment>/` 下，只挂载进 runner，从不进入 argv 或 Docker 环境变量。

## `.env` 与 Live 控制在哪里相遇

在工作站上，开一个**只做 Demo 的本地 Live 控制**，有自己的私有根，从不碰发布主机的根：

- 不放在发布主机：那样要把 `.env` 里的秘密搬到服务器（Agent 就得经手 key 值），而且 Demo 运行会占住真实账户唯一的
  槽位，挡住用户的 Live。
- 不重写一套 Demo 执行路径：本地控制就是同一份 `live serve` / `live web-command`，同一服务镜像、同一 runner、同一
  准备与准入（收盘历史测试、重放证据、Paper 对账、账户模式、`TERMS_CHANGED`、时钟、下单规则），Demo 的 venue 检查不变
  （live key 在 `demo-fapi` 第一次签名读取被拒，`LIVE_ACCOUNT_UNAVAILABLE`）。

区别只有两处：

1. **权限来源。** 发布主机的控制凭发布绑定（`--release-state/--release-web`）和 `live-control-v2` 快照取得权限。本地
   控制没有发布绑定，凭自己目录里的 `live-demo-v1` 快照（`<state>/configuration.json`：root、socket、research_ledger、
   market_root、runtime，其中 root、socket、reader 必须是该目录自己的 `root/`、`socket/control.sock`、
   `profiles/research.json`）。两种格式互不接受；根在 `/var/lib/trade-release` 之下的本地快照被拒。本地权限只准
   `demo`：保存或删除 `live` key、准备 `live` 运行、启动/预检/对账一个 manifest 不是 `demo` 的运行，都被拒
   （`LIVE_DEMO_ONLY`）。没有发布交接，所以准入只剩已有的容器清点（`inventory.require_clear`）。
2. **key 的来源。** 主机侧启动器 `python3 -m deploy.live_demo up` 在控制起来后，从主检出 `.env` 只读
   `BINANCE_DEMO_API_KEY` 和 `BINANCE_DEMO_API_SECRET` 两个名字，把它们作为请求体经 stdin 交给控制容器里的
   `live web-command --action credential_save`（环境固定为 `demo`）——这正是 Live 页面保存 key 的路径（页面 → `serve`
   → 子进程 stdin）。之后的一切不变。所选 Demo 版本的内容已等于 `.env` 时不再保存（启动器读出比较，不输出）；有运行
   仍占用 key 时（`LIVE_CREDENTIAL_BUSY`）保留所选版本。

本地状态目录默认 `$TRADE_DATA/live-demo`（`deploy/.env` 的 `TRADE_DATA`），容器默认名 `trade-live-demo`，运行时镜像和
服务镜像取 `deploy/.env` 中工作站 compose 正在用的 `TRADE_RUNTIME_IMAGE`、`TRADE_SERVICE_IMAGE`。容器参数照搬发布主机
的 Live 控制（root 用户、只加 `DAC_READ_SEARCH`、`trade-ide_default` 网络、读者卷、市场目录只读、Docker socket）。
socket 目录放在一个命名卷上（Docker Desktop 的主机目录上 Unix socket 不能 chmod），主机从不直接连它。Agent 用 `python3 -m deploy.live_demo request METHOD PATH`（请求体走 stdin）调用页面用的同一 HTTP API；`down` 停止并
删除控制容器，根和运行保留，下次 `up` 的维护线程接着管理它们。

## 硬性保护

- 只有 `demo` 读 `.env`：读取只在启动器里，只写 `demo` 环境；发布主机的控制没有这条路径。
- 生产 key 从不从 `.env` 载入：启动器只认两个 Demo 名字，其他行（包括注释掉的生产 key）不解析。
- `live` 运行永远绑定不到从 `.env` 载入的版本：版本按环境分目录、运行只绑定本环境所选版本（已有），本地根只接受
  `demo`，发布主机的根从不接收 `.env` 版本。
- key 值不进日志、输出、argv、Docker 环境，也不存在凭据库之外：只经 stdin 交给 `credential_save`，错误信息只带代码。
- 已有 venue 检查不变。

## 为什么这个更简单的形状就够

不加存储字段：凭据版本、选择历史和运行 manifest 都是已有的。不加新的执行或保存路径：key 走页面的同一个
`credential_save`，运行走同一个控制。新增的只有：一种无发布绑定、只准 Demo 的权限（这是本次被授权放宽的那条
"no standalone fallback"，仅限 Demo），以及一个约两百行的主机侧启动器。没有页面：Agent 直接用控制的 HTTP API；
用户要看 Demo 仍可在发布主机的 Live 页面用自己的 Demo key。
