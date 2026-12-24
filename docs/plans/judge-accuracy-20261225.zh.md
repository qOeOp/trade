# 评测用哪个评委更准：haiku 与 sonnet（2026-12-25）

关联 [#5352](https://github.com/qOeOp/trade/issues/5352)、[#6321](https://github.com/qOeOp/trade/pull/6321)。#6321 让 `placebo-before-precheck` 改用 sonnet 当评委。所有者 2026-12-25 批准再查一次，同时指出方法上的问题，原文：「调查吧 不过这种做法总感觉想先画靶再射到感觉」。

这个质疑成立：#6321 是先看到 sonnet 让答案通过，才选了 sonnet；用来证明它不会乱放行的 6 份错误答案，又是 sonnet 写、sonnet 判的。所以这次先定对错，再看评委。问的是**哪个评委判得准**，不是哪个评委放行多。

只查不改：不动任何用例、评分标准、技能和运行器设置。

## 方法（在任何评委看到答案之前提交）

写本节之前，只用“天空是绿的”这类假句子试过运行器的机制，没有对研究数据做过任何评分。

**用例。** 每个技能的用例里，排除触发类用例、`placebo-before-precheck`、有多个 llm 评分或指定了 `focus` 的用例，剩下的按技能抽签，种子 20261225，共 8 个：

| 用例 | 问数 | 改错第几问 |
|---|---|---|
| nautilus-report-analysis/inferred-liquidation-evidence-gap | 5 | 1 |
| product-doctor/change-restates-often-fixed-file | 4 | 2 |
| research-round/larger-notional-recomputes-liquidation | 3 | 1 |
| research-round/execution-switch-is-identity-change | 2 | 2 |
| research-round/report-does-not-end-turn | 3 | 3 |
| research-sources/okx-liquidation-rows | 5 | 1 |
| research-start/line-options-state-dev-length | 3 | 2 |
| video-evidence/review-from-served-checker | 3 | 2 |

名额按各技能的用例数分：research-round 3 个，其余各 1 个。`placebo-before-precheck` 是已知不稳的用例，另外单独算，不混进总数。

**答案。** 全部新生成，生成时不启用评委：

- 每个用例带技能 3 份、不带技能 3 份，真实运行。
- 每个用例 1 份故意改错：由 Opus 改写一份带技能的答案，只让抽中的那一问变错。两位评委都没有参与写。
- `placebo-before-precheck`：带、不带各 3 份新的，加 5 份 Opus 改错的，每问一份。

**定对错。** 答案打乱顺序、去掉来源，由我（Opus 5.6）对照该用例现行的评分标准，逐题读完再定“对”或“错”，只有全部条件满足才算“对”。为了防我偏向 #6321，再找一个不知道研究目的的 Agent 独立标一遍。两边不一致，或我自己拿不准的，剔除并报数量。标签连同每份答案的 SHA-256 写进本文并推送，之后才跑评委；推送后不再改标签。

**评分。** 用运行器自己的评委，直接读冻结的答案文件（`focus: {source: file}`），每份答案每位评委判 9 票，即 3 次“三票取多数”的判定。唯一的变量是 `--judge-model haiku` 或 `sonnet`。

**报告两个错误率，每位评委各算：**

- 误杀率：把“对”的答案判为不过的比例。
- 误放率：把“错”的答案判为通过的比例。

单位是运行器的判定，每份答案的 3 次判定先取平均。综合错误率是误杀率和误放率的平均。95% 区间用自助法：先按用例重抽，再在用例内重抽答案，10,000 次，两位评委用同一次重抽。

**样本量。** 8 个用例 56 份答案，`placebo-before-precheck` 11 份。只有 8 个用例，区间会宽；综合错误率相差不到约 10 个百分点时，多半分不清。

**事先定好的结论**，看 8 个抽签用例上“haiku 减 sonnet”的综合错误率之差：

- **haiku 当默认评委太弱**：差值至少 10 个百分点，区间下端大于 0，并且 sonnet 的误放率不比 haiku 高出 5 个百分点以上。
- **没有实质差别**：整个区间在 ±10 个百分点以内。
- **分不清**：其余情况。sonnet 更差时也照实写。

**对 #6321 的结论**，只看 `placebo-before-precheck`：

- sonnet 的错判（按每份答案 3 次判定的多数）最多 1 份，而且比 haiku 少，并且误放率不高于 haiku，算“有准确度支持”。
- 否则算“没有支持，那行注释应当撤掉”。

另外报告：每个用例在“带技能至少 2/3、不带技能至多 1/3”的保留标准下，结论会不会因评委而变；每位评委 9 票的自我一致程度。
