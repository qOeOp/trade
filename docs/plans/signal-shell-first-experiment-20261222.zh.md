# 先信号壳、再仓位与离场：**FAIL，不改技能**（2026-12-22，规则 A）

关联 [#5352](https://github.com/qOeOp/trade/issues/5352)、[#5157](https://github.com/qOeOp/trade/issues/5157)、[#5206](https://github.com/qOeOp/trade/issues/5206)。[原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/signal-shell-first-experiment-20261222.zh.md)，含提示词、脚本哈希与全文链接；预注册提交 fdb5096b4。

所有者原话：「不能因为麻烦或者有其他阻塞就直接不尝试」「都现在就做吧」「A. 评审实验（现在跑）：先写信号壳」。

问题：改换做法时要求先立住裸信号（固定持有期、等仓位、不改止损），再加仓位与离场，作者会不会更少把信号失败与执行失败弄混？候选规则，加在 research-round `feedback.md` “Change approach” 里：

> Establish the bare signal first and only then add sizing and exits: before naming signal quality or anything after it, separate a signal failure from an execution failure, reading the failed runs' entries as they would do at a fixed holding period, equal size and no stop change. Unless a stored run already isolates that bare signal, the first experiment is that signal shell; sizing, exits and order handling are added one at a time after it holds, never together with a new signal.

- 做法：60 个案例、11 条线，每组 3 个 Claude Opus 5.5 评审，共 360 个答案。事实由程序算：把失败试验与对照的持仓配对，净利润之差拆成入场（ENTRY）与其余（MANAGEMENT）。U = 诊断与事实一致；P = 不放弃可能为真的信号。
- 规则（δ = 0.20）：总体 ΔU 下端大于 0，ΔP 不为负；每格下端 ≥ −δ。

| | ΔU（95% 区间） | ΔP |
|---|---|---|
| **总体** | **+0.006 [−0.033, +0.044]** | 0.000 |
| ENTRY（29 例） | +0.011 [−0.034, +0.057] | 0.000 |
| MANAGEMENT（31 例） | 0.000 [−0.065, +0.043] | 0.000 |

- 上端 +0.044 < 0.20，改进已被排除，不是功效不足。
- 混淆确实存在：现行流程错 24%（44/180），其中 34 次是把执行失败当成信号失败。规则没有减少它。
- 规则被读到并执行了：第一个实验选“只改执行部分”的从 86 次升到 137 次，诊断却没有变。

限制与再试的条件：

- **不能推到“跑一个信号壳没有用”。** 只测了文字对诊断的作用；壳真的回放之后带来的信息没有测，要检验需要成对回放。
- P 没有检验力：360 个答案里 359 个选继续研究现有信号。
- 证据包把扣费前盈亏、费用和持有期并列，可能已经提醒了对照组，真实会话的混淆率可能更高。
- 评审模型的依据与限制见[漏斗实验第 5 节](failure-funnel-review-due-experiment-20261222.zh.md)。
