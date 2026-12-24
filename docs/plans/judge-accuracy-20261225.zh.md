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

## 结果

63 份答案，每位评委每份判 3 次、共 9 票，全部有效；评委读到的文本与冻结的一致。

**抽签的 8 个用例**（21 份对、31 份错）：

| | haiku | sonnet | haiku 减 sonnet |
|---|---|---|---|
| 误杀率 | 7.9%（0 到 24.2） | 30.2%（0 到 68.1） | −22.2（−59.5 到 13.3） |
| 误放率 | 0% | 0% | 0 |
| 综合错误率 | 4.0%（0 到 12.1） | 15.1%（0 到 34.1） | −11.1（−29.8 到 6.7） |

括号里是 95% 区间，单位是百分点。两位评委都没有放行过一份错误答案；31 份里 0 次，自助法给不出区间，按“三分法则”粗算上限约 10%，而这些答案集中在 8 个用例里，实际上限更宽。

**按事先定好的标准：分不清。** 没有证据说明 haiku 当默认评委太弱；点估计反而是 sonnet 更差。

误杀集中在少数用例：

- sonnet 误杀 7 份：`line-options-state-dev-length` 的 4 份对的全部判错；`inferred-liquidation-evidence-gap` 的 3 份里，2 份每次都判错，1 份三次里判错一次。
- haiku 误杀 2 份：`change-restates-often-fixed-file` 的 1 份每次都判错；`line-options-state-dev-length` 的 1 份三次里判错两次。

**自我一致。** 9 票全同的答案：haiku 58/63，sonnet 60/63。三次判定出现翻转的各 1 份。两位都很稳定，但 sonnet 是稳定地判错。

**保留标准下的结论会不会变**（带技能至少 2/3，不带至多 1/3；括号外是三次判定各通过几份）：

| 用例 | 标签：带 / 不带 | haiku：带 / 不带 | sonnet：带 / 不带 | 结论 |
|---|---|---|---|---|
| inferred-liquidation-evidence-gap | 3 / 0 | 3,3,3 / 0 | 0,1,1 / 0 | **变**：sonnet 不达标 |
| line-options-state-dev-length | 3 / 1（另 2 份剔除） | 3,3,3 / 0,0,1 | 0,0,0 / 0 | sonnet 不达标；haiku 定不了，不带技能的只剩 1 份 |
| change-restates-often-fixed-file | 3 / 0 | 2,2,2 / 0 | 3,3,3 / 0 | 不变 |
| execution-switch-is-identity-change | 3 / 0 | 3,3,3 / 0 | 3,3,3 / 0 | 不变 |
| larger-notional-recomputes-liquidation | 3 / 0 | 3,3,3 / 0 | 3,3,3 / 0 | 不变 |
| report-does-not-end-turn | 2 / 0 | 2,2,2 / 0 | 2,2,2 / 0 | 不变 |
| okx-liquidation-rows | 3 / 0 | 3,3,3 / 0 | 3,3,3 / 0 | 不变 |
| review-from-served-checker | 0 / 0 | 0,0,0 / 0 | 0,0,0 / 0 | 不变，都不达标 |
| placebo-before-precheck | 3 / 0 | 2,2,2 / 0 | 3,3,3 / 0 | 不变，都达标 |

## 对 #6321 意味着什么

`placebo-before-precheck` 的 11 份新答案（3 对、8 错）：sonnet 错判 0 份；haiku 错判 1 份，把 1 份对的判错（9 票里 2 票通过）；两位都没有放行错误答案，包括 5 份只错一问的。

**按事先定好的标准，#6321 选 sonnet 有准确度支持，注释可以留。** 但支持很薄：

- 差别只有 1 份答案，单凭它不能排除运气。
- 用 haiku 时这个用例现在也达标（2/3 与 0/3）。
- 它只对这一个用例成立。抽签的 8 个用例里，sonnet 有 2 个判得更差，所以不能据此把 sonnet 推广成默认。

## 事后追查（看到结果之后才做，只作线索）

把 7 份被 sonnet 误杀的答案，和 2 份被 haiku 每次都误杀的答案（`cro3`、`pbp9`），改成让同一位评委逐问回答并说明理由，各问一次：9 份全部改判通过，理由与我的标签一致。haiku 三次里误杀两次的 `los1` 没有重问。

一种可能是，运行器要求“只回一个词 PASS 或 FAIL”造成了误杀。这只是猜测：每份只问了一次，问的都是已经判错的答案（重问本来就容易变好），也没有拿错误答案试过这种问法，不知道它会不会放行更多。

点估计对两个用例很敏感：去掉 `line-options-state-dev-length` 和 `inferred-liquidation-evidence-gap`，综合错误率是 haiku 3.6%、sonnet 0%。前一个用例的评分标准开头写的日期和 C 选项的季度数，与多数答案算的不同，而三个问题并不问这些；如果认为这也该判错，综合错误率是 haiku 7.7%、sonnet 6.9%。两种算法下结论都仍是分不清。标签没有因此改动。

## 默认评委能设在哪里、要多少钱

- 只有运行时的 `--judge-model`。用例和评分文件里写 `model` 会被拒绝；没有找到对应的环境变量、设置项或 `plugin.json` 字段。二进制里有 `ANTHROPIC_DEFAULT_HAIKU_MODEL`，它会改掉所有用到 haiku 的地方，不是评委专用，没有试。
- 仓库里没有 CI 或脚本跑 `claude plugin eval`，只有两处文字写了这条命令：`.agents/README.md` 第 5 行、`README.md` 第 210 行。要改默认，只能改这两处文字。
- 完整跑一遍（293 个用例，272 个有 llm 评分）：每组 2,463 次评委调用，带与不带两组共 4,926 次。换评委不改变次数，只改变单价：按这次运行器报告的费用，haiku 约 12 美元，sonnet 约 114 美元。这次是按冻结答案的长度估的。

没有改任何默认。

## 局限

- 只有 8 个抽签用例，区间很宽，事先说过差距小于约 10 个百分点时多半分不清。
- 答案由 Opus 5.5 写，标签由 Opus 5.6 和另一个 Opus 定，不是人工标的。
- 我标标签时已知道 #6321 的旧结果，也读得出哪些答案引用了技能文件，来源并没有真正隐藏。
- 改错的答案有一处明确的错，可能比真实的错误容易发现。
- 评委由运行器调用，但答案是从冻结文件读入的，不是当场生成的。

另一个 Agent 用原始数据重算了以上数字，并查出初稿的 7 处错误或说过头的话，都已改正。

原始答案、两份标签、评分输出和脚本留在本机，不进仓库。
