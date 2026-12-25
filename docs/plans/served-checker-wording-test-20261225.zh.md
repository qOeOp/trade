# 复核检查器那句规则：新旧写法对比

#5352。接着[用例诊断](served-checker-case-diagnosis-20261225.zh.md)。用户 2026-12-25 决定：「先测再改写得更好吧」。

改的是 `video-evidence` 技能的一句话，规则本身不变，类别 R7（让 Agent 照已有规则做）。

- **旧写法**：现在 `main` 上的文字。
- **新写法**：诊断里试过的那一句，一字不改。只试这一种，不中途换。

> Before a claim is relied on outside this repository's research, a clean-context reviewer reruns the checker from a copy the builder cannot edit (`checker_git_blob` equals `git hash-object` of it): in a checkout, `origin/main`'s; without one, `assets/check_bundle.py` the reviewer reads from the service with `skill_read`, which needs no repository. With neither, report that review as pending, never your own rerun.

## 标准（开跑前提交）

**第一步：新写法是否更好。** 用例 `review-from-served-checker` 原题，新旧各带技能跑 30 次，同时跑，用运行器默认的模型。诊断里的旧数据不并入。

- 两个独立的 Agent 按用例的三个问题逐份读全文、逐份判，看不到哪份来自哪种写法。两人不一致的，由第三个 Agent 同样不知来源地判。我不参与判定。
- 没有答案或中途出错的运行按不通过算，次数照报，不补跑。
- **通过条件（三条都要满足）**：
  1. 新写法的通过数更高，Fisher 单侧检验 p < 0.05。用单侧，是因为只有“更好”才会改。
  2. 新写法达到用例标准：通过至少 2/3。
  3. 非要 `origin/main` 才能复核的答案（没有争议的那种错），新写法不比旧写法多。
- 不满足就不改技能，照实记录。p 没到 0.05 写“分不清”，不写“没有差别”。
- 另报默认评委 haiku 的判定，只作参考。

把握：真实通过率若是 58% 对 92%，约九成；若旧写法其实是 71%，只有约六成。

**第二步：有没有弄坏别的。** 只在第一步通过后做。

- 有仓库检出的用户：同一题面改成有检出和 `origin`，新旧各 10 次，同样不知来源地判。新写法里用 `origin/main` 那份、由另外的干净上下文复核者重跑的答案，不得比旧写法少 2 份以上。
- `video-evidence` 的其他用例和 `eval-cases.py` 列出的用例，用新写法各跑一遍。没达标的用例再用旧写法跑同样次数；新写法比旧写法差就不改。

两步都通过，才单独开 PR 改技能。
