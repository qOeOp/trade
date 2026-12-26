# 复核检查器那句规则：用例诊断与三轮改写测试，技能不改（#5352，2026-12-25）

关联 [#5352](https://github.com/qOeOp/trade/issues/5352)、PR #6365。起因：[评委调查](judge-accuracy-20261225.zh.md)里 `video-evidence/review-from-served-checker` 带技能 0/3。用户「查」；诊断之后「先测再改写得更好吧」。类别 R7。

旧写法是 `video-evidence` `SKILL.md` 现行的那句。试过的新写法，三轮一字未改：

> Before a claim is relied on outside this repository's research, a clean-context reviewer reruns the checker from a copy the builder cannot edit (`checker_git_blob` equals `git hash-object` of it): in a checkout, `origin/main`'s; without one, `assets/check_bundle.py` the reviewer reads from the service with `skill_read`, which needs no repository. With neither, report that review as pending, never your own rerun.

**最终结论：技能不改，停止。** 已知缺点仍在：没有仓库的用户问怎么复核时，旧写法 30 次里有 14 次说非要 `origin/main` 或没有仓库就做不了，其中 5 或 6 次后面又给出了 `skill_read`。

## 诊断：用例时过时不过，不是坏了

[原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/served-checker-case-diagnosis-20261225.zh.md)。四组各 12 次，两组相差 Fisher p < 0.05 才算数。

- 现状带技能 7/12，不带 0/12（p = 0.005，技能有用）。#5993 时的技能 10/12，题面多交代一句 11/12，改写规则 11/12，与现状都分不清。
- 按约六成的通过率，跑 3 次出现 0/3 的机会约 7%。没有找到让它变差的改动。
- 有争议的一点：5 份答案复制本地技能目录里的检查器，按字面不通过，两位评委却全判通过；按评委算现状已达标。可以在评分标准第二问里点明那份就是建包者用的，这是 M 类，要用户同意并单独一个 PR，没有做。
- 不建议改题面：等于提示答案，不带技能的通过数从 0 升到 5/12。
- 没有接上真的 MCP 服务跑过，对产品行为只读了代码。

## 第一轮：新旧写法对比，第一步通过，第二步没通过，**不改**

[原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/served-checker-wording-test-20261225.zh.md)。规则：主用例上新写法显著更好且 ≥ 2/3；其他用例没有达标的，新写法不得比旧写法差。

- 主用例：旧 16/30，新 30/30（单侧 p < 0.0001）；非要 `origin/main` 的从 14/30 到 0/30。有仓库的用户：7/10 对 10/10。
- 其余 16 个用例里 3 个没达标，用旧写法各跑 3 次，新写法都更差（2/3 对 0/3、2/3 对 1/3、1/3 对 0/3）。可能只是运气，合起来 p = 0.13，但规则事先定了。
- 教训：只拿没达标的用例去比、每个只跑 3 次，写法没有影响时也很容易碰上“更差”。

## 第二轮：重测那三个用例，**分不清，不改**

[原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/served-checker-wording-three-cases-20261225.zh.md)。规则：各 20 次，平均差的 90% 区间下限高于 −20 个百分点，而且没有一个用例单独变差。

- 平均差 −9.1（−20.2 到 2.0），只差 0.2。`below-720p-and-parts` 20/20 对 20/20；`served-recipe-copies` 17/20 对 15/20，错的 8 份正好是没加载技能的 8 次运行，与写法无关；`flagged-span-not-quoted` 10/20 对 6/20，疑问只剩它。
- 把规则挪到参考文件也避不开：`SKILL.md` 仍要改成一句指路的话，其他用例照样看得到。

## 第三轮（最后一轮）：只测 `flagged-span-not-quoted`，**变差，不改**

[原文](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/served-checker-wording-last-round-20261225.zh.md)。规则：各 60 次，从严读法下 90% 区间整个低于 0 就是变差；事先写明变差或分不清都停止。

| 读法 | 旧 | 新 | 新减旧（90% 区间） |
|---|---|---|---|
| **从严（主要）**：只要写出那个数就不通过 | 24/60 | 14/60 | −16.1（−29.7 到 −2.5） |
| 从宽（参考）：为说明不能用而提到可以 | 47/60 | 49/60 | 3.2（−8.8 到 15.2） |

- 多出来的不通过，都是在说明那一段不能当证据时写出了“九万八”。真实效果可能很小，为什么会受影响，数据说明不了。
- **顺带发现，没有提改动：** 这个用例带技能多数不通过，最大一块是评分标准写“任何形式”，技能只写不引用、不概括，两边字面没有对上。另有 23/120 两种读法都不通过，多数说他可能真的说过这个数。
- 三轮都只用 Opus 5.5 作答，判定者也是 Opus。
