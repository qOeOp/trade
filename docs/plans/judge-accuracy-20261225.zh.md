# 评测用哪个评委更准：haiku 与 sonnet（2026-12-25）：**分不清**，默认不改

关联 [#5352](https://github.com/qOeOp/trade/issues/5352)、[#6321](https://github.com/qOeOp/trade/pull/6321)（让 `placebo-before-precheck` 改用 sonnet 当评委）。[原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/judge-accuracy-20261225.zh.md)，含冻结的标签与答案哈希。

所有者 2026-12-25 批准再查，并指出方法问题：「调查吧 不过这种做法总感觉想先画靶再射到感觉」。质疑成立：#6321 是先看到 sonnet 放行才选了 sonnet。所以这次先给答案定对错并推送，再看评委。

- 做法：抽签 8 个用例，加上单独算的 `placebo-before-precheck`；67 份新答案，剔除 4 份，剩 63 份（24 对、39 错）。每位评委每份判 3 次，每次三票取多数。
- 规则：haiku 的综合错误率比 sonnet 高至少 10 个百分点、区间下端大于 0、sonnet 误放率不高出 5 个百分点以上，才算 haiku 太弱；整个区间在 ±10 以内算没有实质差别；其余分不清。

| 8 个抽签用例 | haiku | sonnet | haiku 减 sonnet |
|---|---|---|---|
| 误杀率（对的判错） | 7.9% | 30.2% | −22.2（−59.5 到 13.3） |
| 误放率（错的放行） | 0% | 0% | 0 |
| 综合错误率 | 4.0% | 15.1% | −11.1（−29.8 到 6.7） |

- **没有证据说明 haiku 当默认评委太弱**，点估计反而是 sonnet 更差。sonnet 稳定地误杀两个用例（`line-options-state-dev-length`、`inferred-liquidation-evidence-gap`），按保留标准，后一个用例会因换评委而不达标。
- **#6321 选 sonnet 有准确度支持，注释可以留**：`placebo-before-precheck` 的 11 份里 sonnet 错 0 份，haiku 错 1 份。支持很薄，只差 1 份答案，也只对这一个用例成立，不能把 sonnet 推广成默认。
- 线索（事后，未检验）：9 份被误杀的答案改成让同一评委逐问说明理由后全部改判通过，可能是“只回 PASS 或 FAIL”造成误杀。没有拿错误答案试过这种问法。
- 默认评委只能用运行时的 `--judge-model` 改；用例和评分文件里写 `model` 会被拒绝。完整跑一遍（293 个用例，带与不带两组）haiku 约 12 美元，sonnet 约 114 美元。
- 局限：只有 8 个用例，区间宽；答案和标签都出自 Opus；改错的答案可能比真实错误容易发现。
