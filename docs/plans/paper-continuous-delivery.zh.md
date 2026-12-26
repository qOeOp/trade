# Paper 控制器随版本发布

> 2026-12-26 精简；原文：[paper-continuous-delivery.zh.md](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/paper-continuous-delivery.zh.md)

状态：已实施（`deploy/paper_release.py`）。现行流程见 `deploy/remote/README.md`；2026-12-16 起一次发布只有一份日志、控制器一次切换
（[ceremony-audit-20261212](ceremony-audit-20261212.zh.md) D3）。

## 授权

- 用户 2026-11-07：Paper 执行面也自动升级，已有策略沿用原版本，新启动使用新版本，不能因发版打断已有 Paper。包括必要的主机配置、
  控制器交接和准入、健康检查；**不授权**真实账户、凭据读取、策略重启、数据迁移或删除。
- 用户 2026-11-07：控制器和 Web 的旧容器每种只留最新 3 个成功版本和最新 1 个失败版本，其余连同无人使用的镜像在发布后删除。
  runtime 镜像全部保留，因为运行固定了它们的摘要。
- 用户 2026-11-14：0.x 版本之间不保持兼容。新控制器不读取、不迁移旧格式的运行，它们留在磁盘上；发布前也不检查旧运行能否被候选读取。
- 用户 2026-11-14：「Paper 失败时 Web 也一并回滚到旧版并把该版本标为失败」。Web N 配控制器 N-1 不是受支持的组合；此前分开提交，
  v0.3.0 的 Paper 切换失败后主机停在 Web 0.3.0 配 Paper 0.2.0 约 25 分钟。

## 理由

- 控制器与策略容器分开：可以替换 HTTP 和维护进程，但从不对 runner、egress 发 start、stop、rm。每个 run 已固定自己的 `image_ref`，
  恢复沿用它，所以不需要新增 `run.controller_version`。
- start、stop、seal、resume 由已有的 Dolt advisory lock（`paper.recovery.operation`）跨进程串行；切换在持锁时停旧控制器，已确认的
  STOP 意图已持久化，由新控制器续接，未确认的请求用原 `op_id` 重试。
- runtime 的源码 revision 从 OCI 标签验证，控制器的默认 runtime 在它不可变的 Docker argv 里，都不另存副本。

## 发布状态的存储字段（独立审阅，2026-11-07）

| 状态 | 独立事实 | 为什么推不出来 |
|---|---|---|
| `release.service` | 已通过原生测试的控制器 digest | 同一源码可以多次构建，IDE digest 不是它 |
| `release.runtime` | 新 start 用的已准入 runtime digest；没重建时保留上次的 | 可变标签和源码不能说明哪个产物完成了检查 |
| 事务的候选与原控制器 | 恢复或回滚本次交接 | 当前路由分不清未提交的候选与旧备用，改变后也推不出旧目标 |
| `failed/REVISION` | 该版本的升级失败或中断，不再自动重试；Web 与 Paper 共用 | CI 成功与当前路由表达不了 |
