# 发布服务与原生运行时配对

状态：现行规范（`deploy/runtime_inputs.py`、`.github/scripts/release-ready.cjs`）。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/runtime-release-pairing.zh.md)。

**起因**：`53f7dfd26b15` 的发布把含新 Live 检查的服务与旧运行时配对。提交祖先关系不能证明运行时包含服务所要求的代码。

**授权**：用户 2026-11-07 明确授权收紧配对检查：完整构建输入相同，保留原有全部 CI 资格条件，没有合格镜像时不发布。历史记录不改写。2026-12-15 起部署端那一份复核按所有者批准的检查审查 A3 去掉，配对只在 CI 发布器核对一次。

## 输入包括什么

投影读取完整 Git tree，不用可能截断的提交差异；CI 拒绝 truncated tree。包括：

- `engine/runtime/Dockerfile`，其中基础镜像必须引用 digest；
- 每个本地 `COPY` 的全部受跟踪文件、模式和 blob，包括新增、删除和目录的所有后代；
- `.dockerignore`、runtime workflow、路径判定、原生验证入口、manifest 发布脚本和投影实现自身。

只支持现有 Dockerfile 用到的有限语法，其他输入形式（续行、动态 COPY、ADD、外部 context、symlink 等）会拒绝，须先扩展并测试。它不追踪验证入口的任意 Python 依赖闭包。`.dockerignore` 不用于删减投影：可能引起多余的重新构建，但不会漏掉变化。

## 发布与使用

- 候选 runtime 必须是该服务提交的祖先，来自本仓库 main push，仍是该源码最新的 run，且该源码原有的全部 workflow 和 checks 都成功。某个 runtime workflow 成功不能覆盖同一源码上 cancelled 的 IDE workflow。
- 没有合格匹配就追加 image/service/runtime 均为空的 withheld 记录。较早的 runtime 完成事件可以重新评估较新的服务提交，但不能回退 source。
- Dockerfile blob 不同的候选直接跳过，不解释它的旧语法：真实发布曾因扫描到旧续行 Dockerfile 而中断。

**保留的 artifact 会过期。** 保存期 30 天，过期后不能沿用旧 runtime，需要新的成功构建或可验证的成功重跑，不能据 mutable tag 猜测旧资格。例外：频道已准入的同一提交在检查仍全绿时沿用记录里的摘要；版本提交在 `main-ready` 上最后一次决定是准入时，`deploy-ready` 同样沿用，不论构建距打标签多久。

部署端按记录的 digest 拉取，核对来源、平台和 revision 标签，构建提交须在 `main` 上。已经运行的策略仍使用原固定镜像。

## 已安装的控制代码怎样更新

原来要求已有主机“在下一 tick 前替换文件”，这个时机不存在：标签推送后不到两分钟旧控制代码就开始发布（doctor 20261114-16）。现在每个准入版本由自己服务镜像里的控制代码发布；不重建 Paper/Live 策略或修改交易账户。
