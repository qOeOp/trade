# 新起点排除未关闭路线的机制族：两次实验，不改（2026-12-19、2026-12-22）

关联 [#5583](https://github.com/qOeOp/trade/issues/5583)（已按 FAIL 关闭）。起因：`cs-funding-carry` 未关闭时又开了同族的 `cs-funding-carry-v08`。候选规则，加在 research-start `SKILL.md` “… or is not offered.” 之后：

> A start in the mechanism family of a line in `open_lines` is not offered either: that line already researches it.

## 第一次（2026-12-19）：**不定，不改**，没有跑评审

[原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/new-starts-exclude-open-line-families-20261219.zh.md)，预注册提交 e963df27c。

- 计划：43 个由账本状态构造的案例，U 用“提出的起点里不同族的比例”作代理，δ = 0.20。
- 先校准代理：同族两条线的日收益相关系数要 ≥ 0.5，且高于每一个不同族的对。不满足就不跑评审，记为不定。
- 读数：同族对 +0.406；不同族的 `liq-funding-dislocation` / `cs-vol-managed-momentum` 是 +0.465。账本里唯一一对同族路线并不冗余，代理代表不了价值。
- 下一次要做的：取更多同族路线对，或换成直接取路线结果的 U。

## 第二次（2026-12-22，规则 A 校准模拟）：**FAIL，不改**

[原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/new-starts-exclude-open-line-families-sim-20261222.zh.md)，预注册提交 8b4385206，脚本 `sim.py` sha256 `86712e67cb4814ecb9a83ec02b0f47592adfdab1ec8b2cf98092cdb0d1753bfb`，[全文](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/new-starts-exclude-open-line-families-sim-20261222.zh.md?plain=1#L88-L197)。

- 做法：不用代理，直接模拟推荐的样本外价值。现行组取 Agent 排第一的族，新规则取第二的族；参数按 v0.8 五条线的留出期读数校准，4,000 个向量接受 2,226 个。
- 规则（δ = 0.02）：总体 ΔU 区间高于 0，ΔP 不为负；18 格的下端都 ≥ −δ。
- 读数：总体 ΔU −0.0138 [−0.0145, −0.0129]，ΔP −0.0081 [−0.0085, −0.0077]。0.02 的改进已被排除，另有 6 格证实损失超过 δ。
- 只有未关闭的那条线已读到差结果、而且族之间差别大时，排除它的族才有好处；账本里唯一一次重复不属于这种情况。
- 限制：U 只计每条线自己推荐的价值，不计重复研究的成本。若要以“不重复研究”为目标，得改 U，那是 M 类，由所有者决定。
