# 发布服务与原生运行时配对

状态：现行规范（`deploy/remote/README.md` 以本文为 runtime 配对契约；输入投影在 `deploy/runtime_inputs.py`，无合格镜像的 withheld 记录在 `.github/scripts/release-ready.cjs`；部署端不再复核配对，见下文“发布与使用”末段，2026-12-15 核对）。

## 问题与授权

`53f7dfd26b15` 的发布记录曾将包含新 Live 检查的服务与来自 `c0359` 的旧运行时配对。
旧发布器只在目标提交自身构建 runtime 或上一次 runtime 为空时选择镜像；非空旧值会跨过
中间的 `engine/` 修改继续沿用。提交祖先关系不能证明运行时包含服务所要求的代码。

用户于 2026-11-07 明确授权收紧发布和部署配对检查：完整构建输入相同，保留原有全部 CI
资格条件，没有合格镜像时不发布，部署端拒绝保留的错误组合。历史记录不改写。
2026-12-15 起部署端那一份复核按所有者批准的检查审查 A3 去掉，配对只在 CI 发布器核对一次。

## 独立事实与唯一比较实现

不新增存储字段。目标 source revision、已测试 artifact 中的不可变镜像 digest、实际 OCI
revision 标签、Git tree 的 path/mode/blob 已经提供事实。输入投影只在一次资格评估中按
不可变提交缓存。输入投影只由发布器使用（`deploy/runtime_inputs.py`）。
这修复发布信任边界，不接管 Nautilus 的订单、账户或执行状态。

执行运行时的配对仍不新增存储字段。回放运行时是例外：`main-ready` 记录的 `replay` 记下该版本发布时
`trade-runtime:main` 为它的回放内容所指的 index digest，由 `.github/scripts/publish-platform-image.sh`
在决定标签的同一处写下，没有构建回放镜像的提交由 `.github/scripts/replay-record.py` 按比较过的提交写下；
`deploy-ready` 暂不带这个键，直到所有主机都能读（`deploy/source.py`）。它是对可变标签的一次观察，部署端
从 Git 历史和注册表标签推不出同一 digest，审阅见 `docs/plans/stored-fields.zh.md`“发布记录”。

投影读取完整 Git tree，不使用可能截断的提交差异。CI 拒绝 truncated tree，并将读取的
Dockerfile 原始内容重新计算 Git blob identity。投影包括：

- 固定路径 `engine/runtime/Dockerfile`；其中基础镜像必须引用 digest。
- 每个本地 `COPY` 的全部 tracked 文件、文件模式和 blob identity，包括新增、删除、通配符
  匹配目录的所有后代。当前主要是 `engine/*.py`、`pyproject.toml`、`uv.lock`。
- 已存在的根和 Dockerfile 专用 `.dockerignore`，以及 runtime workflow、路径判定 action/script、
  原生验证入口、manifest 发布脚本和投影实现自身。这些是构建或资格定义，不等于镜像内的文件。

当前解释器只支持现有 Dockerfile 使用的有限输入语法；新增 parser syntax/escape directive、
续行、动态/JSON COPY、外部 build context、ADD、ONBUILD、RUN mount、symlink 或 submodule
等输入形式会拒绝，须先扩展并测试输入合同。它不是通用 Dockerfile 解释器，也不主张追踪
验证入口的任意 Python 依赖闭包。`.dockerignore` 不用于删减投影，因此保守包含被忽略的
tracked 输入可能引起重新构建，但不会漏掉变化。

## 发布与使用

每次有资格的服务候选都从分页历史重新查找 runtime。候选必须是该服务提交的祖先，来自
本仓库 main push，仍是该源码最新的 runtime run/attempt，且该源码原有的所有 workflow 和
最新非发布器 checks 都符合既有成功条件。然后比较完整输入并读取该次已测试不可变 artifact。
某个 runtime workflow 成功不能覆盖同一源码上 cancelled 的 IDE workflow。

历史扫描先从身份已核实的完整 Git tree 比较 Dockerfile blob。Dockerfile 本身必然进入
完整投影，因此 blob 不同的候选不可能匹配，可以直接继续扫描，不必解释其旧语法。
真实发布曾因扫描到旧续行 Dockerfile 而中断，未能完成匹配或 withheld 判定。
这个前置比较只排除必不匹配的候选；目标始终完整投影，blob 相同的候选仍经过原共享
helper、全部输入和 artifact 检查。身份、截断、传输或投影错误不被吞掉。缓存按不可变
source 保存 tree 与延迟计算的投影，不缓存相对某个目标的“不匹配”，故 CAS 换目标时
仍可重新比较之前跳过的候选；不扩展 Dockerfile 语法或新增存储字段。

无合格匹配时追加 image/service/runtime 均为空的 withheld 记录。较早的 runtime 完成事件可以
重新评估频道上较新的服务提交，但不能回退 source；频道 CAS 冲突后重读全部资格事实。
历史记录保留。现有 artifact 保存期是 30 天，资格 artifact 过期后不能无限沿用旧 runtime；
需要新的成功构建或可验证的成功重跑，不能据 mutable tag 猜测旧资格。频道已准入的同一提交
在检查仍全绿时沿用记录里的摘要，不再读已过期的 artifact。版本提交在 `main-ready` 上的最后一次
决定是准入时，`deploy-ready` 同样沿用那条记录的摘要，不论构建距打标签多久。

`deploy.images`、Paper 控制器和 Live 控制对 runtime 和对 IDE、服务镜像一样：按发布记录的 digest
拉取，核对来源、平台和 revision 标签，构建提交须在 `main` 上，不再重新比较 runtime 相对目标服务的
输入（检查审查 A3，2026-12-15）。配对由 CI 发布器核对：没有完整输入相同的 runtime 就不准入。
已经运行的策略仍使用原固定镜像。

## 安装与验证

控制代码随服务镜像到达主机（2026-12-15 前其中包括主机端配对用的共享 helper）。原文要求已有主机“在下一 tick 前完成文件替换”，但 tag 推送后
CI 移动 `deploy-ready`，下一 tick（≤2 分钟）就由旧控制代码开始发布，这个时机不存在（doctor
20261114-16）。现在每个准入版本由自己服务镜像里的控制代码发布：结算后的 tick 先把该镜像的
`deploy/*.py` 换成 `/var/lib/trade-release/control/current`，再由它发布
（`deploy/remote/README.md` 的 Release control code）；不重建 Paper/Live 策略或修改交易账户。

独立审查发现并修复了两个输入遗漏：通配符命中目录、Docker parser directive 的合法空格和
escape 变体。回归包括过时非空 runtime、增加/删除/模式变化、服务专属变更复用、取消/失败
资格、分页、晚到 callback、CAS 重试；原有的真实 Git 历史和部署前拒绝错误组合两项随 A3 于 2026-12-15 删去，
部署前改为拒绝构建提交不在 `main` 上的 runtime。
测试结果由对应 PR 记录；这份设计不把模拟或代码检查当成真实 Live 成交验收。
