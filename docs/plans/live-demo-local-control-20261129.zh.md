# 工作站上的 Demo 专用 Live 控制（2026-11-29）

> 2026-12-26 精简；原文：[live-demo-local-control-20261129.zh.md](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/live-demo-local-control-20261129.zh.md)

状态：已实施（`deploy/live_demo.py`；用法见 `live/README.md` "Demo on a workstation"）。

用户 2026-11-29 指出"只有用户在 Live 页面保存 Demo key"这条规则是自己给自己带脚铐，选了方案 2（「我选2」）：产品在运行时从 `.env` 读取
Binance Demo Trading 的 key，只限 `demo` 环境，Agent 在工作站上不需要用户任何一步就能跑 Demo。真实账户的 key 仍只能由用户在 Live 页面保存，
Agent 仍不启动 `live` 运行、不碰真实订单。Demo 比较永远不是 Live 与重放一致的证据。

## 为什么是工作站上的独立控制

- 不放在发布主机：那样要把 `.env` 里的秘密搬到服务器，而且所有 key 共享一个运行槽位，Demo 会挡住用户的 Live。
- 不重写一套 Demo 执行路径：同一份 `live serve`、同一 runner、同一准备与准入。
- 新增的只有一种无发布绑定、只准 Demo 的权限（这是本次被授权放宽的那条 "no standalone fallback"，仅限 Demo），和一个主机侧启动器。不加存储字段，不加页面。

## 硬性保护

- 只有启动器读 `.env`，只认两个 Demo 名字，其他行（包括注释掉的生产 key）不解析；发布主机的控制没有这条路径。
- `live` 运行永远绑定不到从 `.env` 载入的版本：版本按环境分目录，本地根只接受 `demo`，发布主机的根从不接收 `.env` 版本。
- key 值不进日志、输出、argv、Docker 环境，也不存在凭据库之外：只经 stdin 交给 `credential_save`，错误信息只带代码。
- 两种快照格式（`live-control-v2`、`live-demo-v1`）互不接受；根在 `/var/lib/trade-release` 之下的本地快照被拒；保存或删除 `live` key、
  准备或启动 manifest 不是 `demo` 的运行都被拒（`LIVE_DEMO_ONLY`）。
- venue 检查不变。

socket 目录放在命名卷上：Docker Desktop 的主机目录上 Unix socket 不能 chmod。
