# 平台可以由哪些运行组成（#6449，2026-12-27）：关线前补跑邻点 PASS，但证据只支持这一处，待所有者决定

状态：**第三次预登记，第 4 节的建议作废，等第 6 节的结果。原状态：待所有者决定**（变更类别 S4，放宽开发期门槛的取证方式）。技能未改，草稿在单独的 PR。[两次的预登记与脚本](https://github.com/qOeOp/trade/blob/cf81de075102a1ac3a1217522583ed8bafa1228b/docs/plans/plateau-any-registration-20261227.zh.md)，都在各自运行前提交。

所有者：「你的任务是想办法处理issue并关闭 不能因为麻烦或者有其他阻塞就直接不尝试」「功效不够的也是深挖 功效不够就像rd一样继续探索」。

## 1. 问题

候选要过开发期门槛，必须有平台：**一个**登记过的网格里装着它和它的全部邻点（每个调过的常数上下各一步），全部通过。产品的网格最多 5 点，跑过的候选又不能再登记。所以调了三个以上常数的候选，或自己先跑过的候选，永远拿不出平台。v0.4 与 v0.8 的 6 条线里，14 个调过参的核心有 5 个调了三个以上常数，14 个的运行都来自两次以上的登记。

## 2. 结果（规则 A）

| | 改动 | ΔU（区间；历史范围） | ΔP | 判决 |
|---|---|---|---|---|
| 第一次 A | 每个新最好者立刻补跑一圈邻点，运行从改规则里扣，计入调参上限 | +0.0015（−0.0005 至 +0.0036；−0.048 至 +0.047） | +0.0059 | **FAIL**：一个格子 ΔU −0.0354，确认的损失 |
| 第一次 B | 在 A 上，邻点不计入上限，可以一圈接一圈走 | +0.0081（+0.0067 至 +0.0096；−0.019 至 +0.044） | +0.0104 | **INCONCLUSIVE** |
| **第二次** | **线照旧跑；结束时，只给要推荐的候选补跑邻点**，最多试 3 个，计入上限 | **+0.0280**（+0.0261 至 +0.0299；+0.004 至 +0.090） | +0.0236（范围 +0.004 至 +0.067） | **PASS**，32 个格子没有一个为负 |
| 只报告 | 同上，但不超出线原来的运行数 | +0.0151（范围 −0.0008 至 +0.056） | +0.0134 | 不定 |

- 替代总体的先验收通过：U 0.0628、P 0.0645（公布 0.0602、0.0638），`save` ΔU −0.0288（公布 −0.0262）。
- 第一次的 `judge` 漏了"格子确认损失就是 FAIL"，A 的判决按规则原文补算；第二次的脚本已补上。
- 第一次混了两件事：什么算平台，和什么时候花运行去查。第二次只改前一件。
- B 不再试：各向量真实效果的离散约 0.007，平均 0.008，要约 0.016 才能过历史范围；加抽取数没有用。缺的是更多历史（更多已关的线）。

## 3. 反驳：结果被削弱

新的子 Agent 只拿到规则、预登记、脚本和结果。它从原始数组重算，PASS 成立，没有找到程序错误。以下是它事后补跑的子样本（30 至 94 个向量），只作线索：

- **好处主要来自多跑的运行，不是来自新的平台定义。** 照现在的规则，结束时给它同样多的运行去跑一个 5 点网格，已经拿到约 84% 的好处；剩下 +0.0049，历史范围跨 0（−0.008 至 +0.030）。
- **平台检查本身几乎不起作用。** 只有 0.8% 的线试到第二个候选；同一个候选不查邻点就收，ΔU 更高（+0.035）。
- **每 5 个运行查一次、从线里扣运行：不过**（+0.0037，范围 −0.014 至 +0.037），平庸的推荐从 2.1% 升到 3.2%。
- 尖峰在样本外延续得少时，好处消失：延续 0.3 倍时 +0.0065，0 倍时 +0.0042，范围都跨 0。
- 有一条线没有调参网格，照现行字面永远是 0，它贡献了 41% 的 ΔU；去掉它仍有 +0.020。
- 漏报一个不成立的邻点，模拟里看不出害处；这只能由文字防住。

## 4. 建议给所有者

**采用，但只限关线之前。** 现在的写法让一部分候选永远不能关线，与证据好坏无关；第二次证明，关线前补查不伤害任何一格。每个新最好者都查（FAIL）和不计次数（不定）都不采用。好处的大小不要当真：对照是规则的字面，比 Agent 实际做的差。

改 `research-round/SKILL.md` 的平台一段。原有的单网格写法不动，只加：

> Before a line closes, the best gate-passing candidate without such a grid may take its own run and these neighbours registered apart instead: state the step before any of them runs, report every one, and count their registrations as retunes.

不采用时：文字不变，三个以上常数的候选只能靠换一个新的、调得少的版本。

## 5. 没有回答的

- 只模拟了三个常数、之前没有调过参的核心。两次登记最多装下 5 个常数的邻点；已经调过一次的核心，三个以上常数仍然没有名额。
- 只用了原来 14 条线里的 6 条。
- **更大的问题**：模型里平台检查没有价值，不查更好。这与 2026-12-24 的发现一致（邻点的价值在走到更好的点，不在确认平台），但取决于尖峰延续的程度（校准中位 0.94）。要不要保留平台，是另一个实验。

## 6. 第三次的预登记（运行前提交，之后不改）

**前两次的对照错了。**变更审查发现、随后在代码里确认：产品的关线历史测试对每个参与者只看它自己的开发期门槛、否决年和留出期（`report/history.py`、`report/closing_rule.py`、`ledger/lines.py` 的 `history_participants`），**从不要求平台**。平台只写在技能里，管的是 Agent 说不说"过了门槛"、提不提示可以关线。前两次的 `cur` 让没有平台的候选不能被推荐，真实的关线不会这样。第二次的 PASS 只说明"补查邻点"好过"字面上一律不收"，不能用来改规则。第 1 节"永远不能关线"也说重了。

- **`end` 对 `real`**：`real` 的线照旧跑，关线照产品判，不问平台；`end` 同第二次（补跑邻点，只推荐有平台的）。问的是：把候选规则（平台可由任何登记组成，并要求有平台）真的执行，好不好过今天的关线。一个设定，s = 1，第三次尝试 j = 3，水平 1.25%，要 400 个向量，现有 470 个。
- **只报告 `near`**：运行同 `end`，判法同 `real`，看多出来的邻点运行本身值多少。
- 总体、格子、条数、判决规则同第二次；新种子 202612273。这是同一问题在现有向量上的最后一次：j = 4 要 800 个。
- **预测**：ΔU 约 −0.005（反驳者的子样本：不查邻点 +0.035，`end` +0.030），不会 PASS。
- PASS：第 4 节的改动交所有者。FAIL 或 INCONCLUSIVE：不改平台一段，关掉草稿 PR；字面走不通的后果（Agent 说不了"过门槛"）照实写给所有者。

plat3_sim.py sha256 `ebe62ac87fefd54365c3008a438b8d9b1d821424bb38fbbc7f242507a737fcfa`，由 `mk3.py` 从第二次的脚本生成。

<details><summary>mk3.py</summary>

```python
t=open('plat2_sim.py').read()
def r(a,b,n=1):
    global t
    assert t.count(a)==n,(a,t.count(a)); t=t.replace(a,b)
r('SEED=202612272; MODES=("cur","end","endr")','SEED=202612273; MODES=("real","end","near")')
r('''usage: plat_sim.py run W''','''Third attempt (plat3_sim.py): the closing test as the product has it.
  real   the line runs as in cur; every run is judged on its own development gate, veto years and holdout, no plateau asked
  end    as in the second attempt: the line's end adds the neighbours, and only a run with a plateau can be recommended
  near   the runs of end, judged as in real; reported only
usage: plat_sim.py run W''')
r('mode!="cur")','mode!="real")')
r('''L=walk(st,p,R,key,m); k=''','''L=walk(st,p,R,key,"end" if m=="near" else m); L["nb"]=L["nb"] if m=="end" else L["dev"]; k=''')
r('s,j=1,2;','s,j=1,3;'); r('second attempt; a cell','third attempt; a cell')
r('((1,0,"end vs cur"),(2,0,"endr vs cur, reported only"))','((1,0,"end vs real"),(2,0,"near vs real, reported only"))')
open('plat3_sim.py','w').write(t)
```

</details>
