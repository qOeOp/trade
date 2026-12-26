# deploy/remote/README.md 没写的设计理由

2026-12-14 从 [`deploy/remote/README.md`](../../deploy/remote/README.md) 移出；用法与不变式以 README 为准，这里只留 README、代码和其他设计没有写明的理由。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/deploy-remote-readme-rationale-20261214.zh.md)（含移出的 22 段英文原文）。

- **信任根**：主机只运行 `deploy-ready` 指向的、CI 构建并按 digest 固定的服务镜像里的发布代码，而只有版本标签能移动 `deploy-ready`。决定跑哪些镜像的已经是它，所以发布代码不另立信任来源；主机从不运行取来的检出或 `main` 上的部署代码，也没有人手工安装。
- **GitHub 的 `production` 部署记录**只说明这个版本被接纳：主机不回报。
- **先交接，再准备主机或恢复**：控制自己的准备或恢复坏了，也挡不住修好它的版本。启动器只再跑一次 tick，不会有第三次。被标为失败的版本保留它的控制，由它交接给下一个版本。`deploy/control.py` 是每个后续版本都要经过的交接，要保持小而稳定（`deploy.release` 与 `deploy.control` 能用主机的 `python3` 导入，退出码 3）。
- **读不懂的日志不猜**：较新的控制只读与自己格式完全相同的日志，否则每个 tick 都停下，路由和容器不动，交给运维。
- **15 分钟一次的 CI 补查**：第三方检查完成得晚时，补上完成事件。
- **旧接纳记录**：已接纳的提交在检查仍为绿时沿用记录的 digest，过期的产物不再读；`main-ready` 最后接纳的提交打标签时，不论多久前构建都沿用那些 digest。
- **Live 控制以 root 运行，只留 `DAC_READ_SEARCH`**：发布状态是 root 专有的 0700 目录，而 Docker 不给非 root 的 `--user` 它所加的能力。
- **docker-api 跟随版本的固定值**（用户 2026-11-16）：每个版本的 Paper 控制器只用自己那版代理的 `docker-api/check.go` 放行的容器参数。
- **服务的重试不存状态**：容器的创建时间就是次数。放回旧镜像只对由变量命名镜像的服务可行，因为上一个版本的定义可能已经不在。
- **数据库共用一个 Dolt 进程**是为了让部署小；这是业务数据路径的分离，不是对被攻破控制器的隔离。
