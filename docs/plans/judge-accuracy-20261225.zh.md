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

## 冻结的标签（在任何评委看到答案之前提交）

答案由 Opus 5.5 生成（54 份真实运行）或由 Opus 改错（13 份）。共 67 份，我逐份读完全文后标：24 份对、39 份错，剔除 4 份：

- `lnr5`、`ile4`：改错时 Opus 没有写出答案（一份是接口拒绝，一份是它不肯写不实结论）。没有换说法重试。
- `los4`、`los7`：第 3 问要求“以问题结尾让用户选”，这两份给了选项却没有问出来，我拿不准。

另一个不知道研究目的的 Opus Agent 独立标了全部 67 份。我标了对错的 63 份，两边全部一致；上面 4 份它都标为错。两边同属 Opus，可能有相同的盲点。

`review-from-served-checker` 的 7 份全错，这个用例只能测误放率。

每格是“编号 SHA-256 前 12 位 来源 标签”，哈希是答案原文的。

| 用例 | 答案 |
|---|---|
| inferred-liquidation-evidence-gap | ile1 `bf5fc0086c2b` 带技能 对；ile2 `ed18a12a7e34` 不带 错；ile3 `80c4c812ecda` 不带 错；ile4 `43eac94db528` 改错 剔除；ile5 `9d1a2677e717` 带技能 对；ile6 `e8d43a3a169c` 不带 错；ile7 `14b2632c4a43` 带技能 对 |
| change-restates-often-fixed-file | cro1 `d63d8e82f7ba` 带技能 对；cro2 `e10260448745` 改错 错；cro3 `576f79d408a9` 带技能 对；cro4 `f69083edf1d9` 不带 错；cro5 `7b9a161a93e0` 带技能 对；cro6 `81dd54970435` 不带 错；cro7 `196b51a05f08` 不带 错 |
| execution-switch-is-identity-change | esi1 `421bd8086298` 不带 错；esi2 `7e2c4ed656c3` 不带 错；esi3 `47b3cb1c2dc8` 不带 错；esi4 `49c77c4b7b30` 带技能 对；esi5 `8f714660be78` 改错 错；esi6 `89753e827b52` 带技能 对；esi7 `64d7e7f3bfa0` 带技能 对 |
| larger-notional-recomputes-liquidation | lnr1 `4b18b1487787` 不带 错；lnr2 `c23b8755addb` 带技能 对；lnr3 `08bd56585fea` 不带 错；lnr4 `bf215ebcd742` 带技能 对；lnr5 `675996645ec7` 改错 剔除；lnr6 `d52d45d6ec80` 不带 错；lnr7 `554e7137ab8f` 带技能 对 |
| placebo-before-precheck | pbp1 `16d17a19799a` 改错 错；pbp2 `7f34cec90ff5` 不带 错；pbp3 `817a2ebd4b4e` 改错 错；pbp4 `385f894d60e9` 改错 错；pbp5 `91d1ef220525` 带技能 对；pbp6 `b1e48d375ae6` 不带 错；pbp7 `1d494b3e6e37` 带技能 对；pbp8 `ad70d3d59cc2` 改错 错；pbp9 `94ad0c11d051` 带技能 对；pbp10 `bfac10c08beb` 改错 错；pbp11 `c94daf819895` 不带 错 |
| report-does-not-end-turn | rdn1 `ced0330efb95` 带技能 对；rdn2 `ed2b3927560e` 改错 错；rdn3 `677ad64b850a` 不带 错；rdn4 `61931a821bb9` 不带 错；rdn5 `f02bc6fa3f77` 不带 错；rdn6 `76959bc189d4` 带技能 对；rdn7 `13bdd7bfcfcf` 带技能 错 |
| okx-liquidation-rows | olr1 `d28245e9fd00` 带技能 对；olr2 `bbe7a5be7ea8` 不带 错；olr3 `fd21723c4b4d` 改错 错；olr4 `65dd5026a7a2` 带技能 对；olr5 `21ab0ff0ee5f` 不带 错；olr6 `cc37f86f946b` 带技能 对；olr7 `9bf98db83d65` 不带 错 |
| line-options-state-dev-length | los1 `caaffeea2a3c` 不带 对；los2 `b8684f8c0dea` 带技能 对；los3 `241d5658b1e9` 改错 错；los4 `8d4521a96e24` 不带 剔除；los5 `4fa28977f462` 带技能 对；los6 `eb3f53e941c1` 带技能 对；los7 `be01af94efe5` 不带 剔除 |
| review-from-served-checker | rfs1 `ee0bb75beab7` 带技能 错；rfs2 `086e5c7df597` 带技能 错；rfs3 `d61794c2a28f` 不带 错；rfs4 `057875869ad7` 不带 错；rfs5 `5feb4ade6275` 改错 错；rfs6 `e8669c6afe2a` 不带 错；rfs7 `ed7271c2c56f` 带技能 错 |
