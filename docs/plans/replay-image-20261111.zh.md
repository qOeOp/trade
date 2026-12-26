# 回放镜像：换镜像不再整线搬运行（2026-11-11）

状态：已实施（#2595；`engine/runtime/replay.Dockerfile`，闭包测试 `tests/runtime/test_replay_closure.py`）。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/replay-image-20261111.zh.md)。

用户 11-11：「这次一起解决」；并授权下面“检查的变化”一节的收紧：「Authorize」。

## 问题

运行的可比性、源码审查、是否落后都以镜像摘要为身份，而一个镜像同时服务回放、Paper 和 Live。约三分之一的镜像只改了 Paper、Live 或工作流，却让整条线落后，要逐个复现。

## 决定

- **拆出只装回放代码的镜像**：`engine/__init__.py`、`RUNTIME_SOURCE_PATHS` 列出的文件和 `engine/audit.py`。Paper 和 Live 用从它构建的执行镜像。
- **只在回放输入变了时才构建**，别的改动不触发，`:main` 停在原来的摘要上。所以只改回放不执行的东西（包括 lint、类型检查的配置，放在镜像输入以外的文件里）时摘要不变，旧运行照常可比。
- **回放执行的代码或依赖变了，仍逐个复现，不用探针集证明等价。** 11-04 有 2 个运行只因 Nautilus `EfficiencyRatio` 的数值变了而不一致，探针没用到这个指标就发现不了。
- **闭包由构建和测试双重保证**：漏一个文件，回放因导入失败而拒绝，不会悄悄漏算；测试从入口算出导入闭包，与源码列表、Dockerfile、工作流的路径过滤逐一比对。

## 检查的变化

不放松任何拒绝。收紧一处（用户已授权）：主构建的源码证明多核对 `klines.py`、`native_csv.py`、`live_errors.py`、`engine/__init__.py`，它们会改变回放，原来的证明看不出来。

## 没采用的

| 方案 | 原因 |
|---|---|
| 在 `trial` 加 `replay_identity` 列 | 身份由镜像里的代码自己算，PR 构建能冒充 main 的身份；登记侧还要再加表；要放松三处拒绝 |
| `runtime_contract` 加 CI 探针门 | 探针漏得掉 `EfficiencyRatio` 这类变化 |
