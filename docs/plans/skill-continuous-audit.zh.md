# Skill 持续审计：名字检查

状态：名字检查已实施（`.github/scripts/skill-names.py`，`quality.yml` 的 `skill-names` 任务）；使用热力图做过后于 2026-11-22 删除。[精简前的原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/skill-continuous-audit.zh.md)（含热力图的方法和两轮评审）。

**起因**：CI 不读 skill 文字，死引用反复出现，都是事后由 doctor 发现。#1577 一次删掉 23 个仍被 skill 和评测引用的名字。

**授权**：这是新的拒绝检查。用户 2026-11-09 先答「可以的」，范围变了之后再确认：「授权，开始实现」。

## 规则

1. **skill 里的 CLI 调用和相对路径必须能解析。** 只查 `.agents/skills/**/*.md`。不查评测：评测会故意引用不存在的命令当反例。2026-11-22 起，带了值的调用必须带齐必填参数（来由：`replay run --registration ID` 漏了必填的 `--candidate`），由 Claude 依用户 2026-11-21 的委托「需要我定的部份最后也是一样由你决定按推荐做」决定。
2. **本 PR 不得删掉 skill 和评测仍在引用的名字。** 比较 PR 的 base 和 merge commit，这样 main 在分叉之后新增的引用也能覆盖到。存活的判据是作为整词出现在受版本控制的非文档文件里。

任务独立于 tests、每个 PR 都运行，因为只改评测的 PR 不跑 tests；push 到 main 没有 base，只跑规则 1。

**没采用“名字必须存在”**：原型报出 92 个外部名字（OpenAlex、FRED 字段、whisper 参数等），都不是缺陷。

## 已知的漏报和误报

- 旧名字只要还留在测试、升级路径或拒绝消息里就算存活；同名字段只在一张表里改名也看不出来。留给 doctor。
- PR 删掉某个外部名字在代码里的最后一处，而 skill 仍正当地引用它，会误报。`session_meta`、`parent_thread_id`、`tool_use`、`custom_tool_call`、`function_call` 是外部宿主会话格式的字段，写进具名集合 `EXTERNAL`，规则 2 不跟踪；没列入的照旧报错（同一委托下决定）。

## 使用热力图为什么删除

用户 2026-11-09 选了把它固定成工具（「B吧」）。2026-11-22 由 Claude 依上面的委托与「激进策略清理技术债」删除：只真正跑过两次；20 个零命中段落里约 16 个是误报（禁令、占位符、对用户说的话）；没有别的消费者。**用不到不等于可删**：禁令段命中为 0 正是照做了。

消融确认（ablate-cli）暂不计划：要 API key 授权和几千次付费运行，而且它测的是“文本始终加载”，和 skill 按需加载不同。
