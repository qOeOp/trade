# main 自动发布与 Paper 执行隔离

状态：现行规范（`.github/workflows/release-ready.yml` 写版本通道，`deploy/` 读；操作见 `deploy/remote/README.md`）。远程的 Agent 已去掉；Paper 控制器 2026-11-07 起随版本发布，见 [paper-continuous-delivery](paper-continuous-delivery.zh.md)；常驻服务见 [release-moves-ledger-mirror](release-moves-ledger-mirror-20261116.zh.md)。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/remote-continuous-delivery.zh.md)。

## 授权

- 2026-11-06，用户明确要求 main 检查和构建通过后自动上线，预热、健康检查、切流、失败回滚，更新不打断运行中的 Paper。主机控制面的安装、内部路由调整和受管网页容器的生命周期属于此授权。**不接触交易凭据、活动账本记录、市场目录身份或策略运行器。**
- 2026-11-11，用户改为「改成只部署版本」：合并不再上线。`main-ready` 收每个通过检查的 main 提交，作预发；`deploy-ready`（主机只读它）只收最高版本标签的提交，不回退。

## 决定与原因

- **主机匿名拉 Git，不读检查 API、不持有 GitHub token**：目标机的匿名 Actions API 实测返回 504，Git 拉取正常。主机只拉准入的 digest，并核验 OCI 来源、revision 和平台；任何错误都保留当前版本。
- **资格由 CI 判定，频道只前进**（force=false，revision 单调）。相同源码允许 `image=null` 撤回。切流和提交前重新核对，资格改变则回滚；之后的新检查结果不追溯已完成的发布。
- **准入工作流每十五分钟补查**，因为 GitHub 抑制 check_suite 事件；不执行 PR artifact 中的代码。
- **恢复**：事务先落盘再改路由，删除事务是提交点。未知路由停止自动操作；回滚失败保留事务和两侧容器。
- **旧网页令牌失效**：只对已确认未转发的同源拒绝重试一次，不重试上游业务拒绝或不确定的网络错误，不放宽 Host、同源或令牌条件。
- 低可用内存时不开始候选。不宣称单机可以承受任意数量的策略或灾难故障。
- 候选 Web 去掉全部 capabilities 后读不了服务 UID 的 0600 reader 文件（`LEDGER_UNKNOWN`），所以保留 `DAC_OVERRIDE`，其余继续移除，研究和市场挂载继续只读。

## 主机发布状态的字段评审

独立子代理在实现前审阅并有条件通过。这些不是研究数据，不进账本。

| 内容 | 独立事实 | 为什么不能推导 |
|---|---|---|
| `release.revision` | CI 准入或撤回所针对的提交 | `image=null` 时也需要对象；不能用镜像自述代替 CI 的决定 |
| `release.image` | 本次测试通过的精确 digest | 同 SHA 可有多个构建 |
| `transaction.candidate` | 本次未提交的 Web 目标 | OCI revision 不区分本次目标、旧备用与以前失败候选 |
| `transaction.previous` | 切流前已提交的目标 | 切流后路由已改变 |
| `failed/REVISION` | 该提交失败过，不再自动尝试 | CI 成功与当前路由都不能表达 |

不存 active SHA、阶段、时间戳或指标副本：`active.json` 本身就是持久路由配置。

生产验收见[当时的记录](https://github.com/qOeOp/trade/blob/4299e90be19afc639c81eb8cc3cd7874e800cdb3/docs/plans/remote-continuous-delivery-acceptance.zh.md)。
