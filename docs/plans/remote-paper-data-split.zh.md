# 研究展示与远程 Paper 的数据路径分离

状态：研究镜像与独立 Paper 库已实施（`ledger/replica.py`、`cli/paper_commands.py` 的 `--research-ledger`）；云端只读研究展示与同步按钮由 [remote-execution-plane-only](remote-execution-plane-only-20261207.zh.md) 取代；研究镜像本身计划撤掉，见[撤除计划](remote-execution-removal-20261220.zh.md) E3。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/remote-paper-data-split.zh.md)。

2026-11-06 用户明确授权本地研究、DoltHub 发布、云端只读展示与独立 Paper 执行。亚洲 4 核 8 GB 主机当时只评估不购买。不迁移活动账本、市场目录、已有 Paper 运行或 DNS。

## 存储决定

- **一个 Dolt 服务承载两个数据库**，避免小主机再多一套数据库进程。`research` 是 DoltHub 账本的只读镜像；`paper` 从空库开始，只保存本执行端的声明、封存及固定源码输入。
- **`paper` 没有 origin，禁止发布到 DoltHub**；`isolated` 不是清理授权，执行目录与备份必须保留。
- **启动时把源码和必要父行复制进 Paper 库**，保留精确的 ID@revision、源码和原 `runtime_contract`。原因：长期执行、恢复和对账不能依赖研究同步在线。不复用 `publish_candidate`：它会改写 `runtime_contract` 并重新编号。
- **研究 sync 不替换正在运行的源码、镜像或账户。** 同步只允许快进，不 reset、不 force；失败仍展示旧 commit 和错误。
- **没有新增 SQL 表或字段。** 独立评审：现有列已表达运行输入，不需要 `source_commit`；同步状态用内存表示。将来要跨重启记录检查时间，再单独评审。

## 限制

- Paper 控制器保留服务管理员权限（封存删除、发布状态查询要用），但不挂 DoltHub key；它的 Docker 代理也是特权边界。**这不是针对被攻破控制器的隔离**，不能宣称缺少 research writer 就能挡住持有 root 的控制器。
- 云端仍要准备有效的最小市场目录，不从研究账本伪造 membership；缺数据时保留现有拒绝，不自动换池或放宽对账。

## 4 核 8 GB 的评估范围

2 GB 的 ledger 上限是评估预算，不是峰值测量。4 核 8 GB 先验证 1–4 个低频 Paper 与 24–72 小时运行；不承诺 6–20 条或 Live 容量。后来的实测与余量见 [remote-execution-plane-only](remote-execution-plane-only-20261207.zh.md)。
