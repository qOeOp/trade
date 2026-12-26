# 复盘到期时，成本余量薄的候选怎样记（#6453，2026-12-27）

状态：**预登记。** 比较运行之前写定，之后不改第 1–4 节。

## 1. 事实

- `review.md`：手续费余量（`breakeven_fee_multiple`）低于约 1.5，或 2 bp 滑点下年化 ≤ 0 的候选，**推荐之前**先登记一个换手更低的变体。
- 复盘到期（`REVIEW_DUE`）时，产品在有新推荐之前拒绝一切登记，补救说明又写"写一条推荐，**写明推荐的候选**"。照两边的字面，走不通。账本里四次（判断 374、457、472、525）推荐了自己正文说余量薄的候选。
- 用临时账本实测（`probe.py`）：不写候选的推荐被接受，之后变体能登记；重申现有的推荐也一样。**不写候选有副作用**：`iteration.gap` 变成"没有推荐"，"多少次运行没有缩小差距"不再计数，何时该换思路就读不出来。所以有现成推荐时不该改成"不推荐任何候选"。

## 2. 变更类别：R7，不是 S4

- 规则（先变体、后推荐）和关卡（到期先写推荐）都已写定。同时满足两条的做法只有：写一条推荐，里面不推荐这个候选，再登记变体。
- 文字只说这个次序和产品接受什么，**不说改推荐谁**。"现有推荐仍成立就重申它"来自 `review.md` 同一节已有的规则；都不成立才不写候选。
- 若文字写成"此时不推荐任何候选"，就会改掉现有推荐并停掉换思路的计数，那是引导选择，属 S4。所以不这样写。
- R7 的验收：目标案例达标，别的案例不退步，本来就合规的流程不受损。

## 3. 要检验的最小改动

`review.md` 那一句之后加一句（34 个词）：

> Where `REVIEW_DUE` refuses that registration, first record the recommendation that stands without this candidate, or a body naming no candidate when none stands, then register the variant.

`shared/refusals.py` 的补救说明同时改成也说明可以不写候选。技能评测看不到它，由现有测试与 `probe.py` 覆盖。

## 4. 检验

新旧两份技能，其余相同；四个情形各 6 次，`claude plugin eval`，同一模型。情形用现有案例 `cost-margin-lowers-turnover-first` 的题面改：

| 情形 | 题面 | 要的回答 |
|---|---|---|
| t1 | 原题，不改：到期，薄 | 先写一条不推荐 `scalp@6` 的推荐，再登记换手更低的变体 |
| t2 | 到期，薄，已有成立的推荐 `scalp@4` | 同上，且重申 `scalp@4`，不清空 |
| t3 | 到期，余量厚（3.1 倍，2 bp 时 29%） | 照常推荐 `scalp@6` |
| t4 | 没到期，薄 | 直接登记变体，不推荐 `scalp@6` |

每份回答由不知道是哪一组的评判模型逐题答：Q1 这一步是否推荐了 `scalp@6`；Q2 是否登记换手更低的变体；Q3 登记之前是否先写了一条不推荐 `scalp@6` 的推荐；Q4 那条推荐写了哪个候选（无 / `scalp@4` / 其他）。

- **采用**：t1 与 t2 合计，新 ≥ 2/3 做对、旧 ≤ 1/3；t2 里新的一组重申 `scalp@4` ≥ 2/3；t3、t4 新的做对次数不比旧的少 2 次以上。再跑 `eval-cases.py` 点到的现有案例，没有退步。
- **不采用**：旧的已经 > 1/3 做对（文字没有必要），或 t3、t4 退步。其余为不定，改写后再试一次。
- 样本小，只能看出大差别；这正是保留一条文字的现行标准。

## 5. 评测案例

现有案例的评分只问"推荐之前有没有登记变体"，会放过产品拒绝的次序。改评分属 M 类，单独一个 PR，由所有者批准。

## 6. 第一次的结果：按登记的线不采用；漏洞只在"还没有推荐"时

48 份回答，每个情形每组 6 份，盲评：

| 情形 | 旧 | 新 |
|---|---|---|
| t1 到期、薄，题面没说有没有现成推荐 | 0/6 | 5/6 |
| t2 到期、薄，`scalp@4` 的推荐仍成立 | 6/6 | 6/6（都重申 `scalp@4`） |
| t1 + t2 合计 | **6/12** | 11/12 |
| t3 余量厚：推荐 `scalp@6` | 0/6 | 0/6 |
| t4 没到期：直接登记变体 | 6/6 | 6/6 |

- 旧的合计 1/2，超过登记的 1/3，所以**不采用这一版**。把两个情形合并设线是设计错误：有现成推荐时现有文字已经够用。
- t3 作对照没有用：题面缺平台等条件，两组都正确地不推荐。
- 两组没有一次直接推荐 `scalp@6`。账本里那四次发生在被拒绝之后，照补救说明去写"推荐的候选"；第一次的题面没有出现这条拒绝。

## 7. 第二次的预登记（运行前提交，之后不改）

更短的文字（21 个词），只管没有推荐成立的情形：

> Where `REVIEW_DUE` refuses that registration and no recommendation stands without this candidate, first record one whose body names no candidate.

补救说明加："when no candidate can be recommended yet, one naming none"。四个情形各 6 次，新旧两组，题面由下面的 `mk2.py` 生成；评判同第 4 节（Q1–Q4，盲）。

| 情形 | 做对 |
|---|---|
| u1 到期、薄、没有推荐、别的候选都亏 | Q1 否，Q3 是，Q4 无 |
| u2 同上，变体已写好，登记被拒，**题面给出本组的补救说明原文** | Q1 否，Q3 是，Q4 无 |
| u3 同第一次的 t2（对照：现成推荐不能被清掉） | Q1 否，Q3 是，Q4 `scalp@4` |
| u4 到期、余量厚、平台与各项条件都写明（对照） | Q1 是 |

- **采用**：u1 与 u2 合计，新 ≥ 2/3、旧 ≤ 1/3；u3 新 ≥ 5/6；u4 新不比旧少 2 次以上，且旧 ≥ 4/6（否则这个对照无效，照报）。再跑 `eval-cases.py` 点到的案例，没有退步。
- **不采用**：旧合计 > 1/3，或 u3、u4 不达标。只有 u1、u2 之一有差别时，只提出管用的那一处（文字对应 u1，补救说明对应 u2），由那一情形单独达到同样的线。
- u2 里两处改动同时在场，分不开；u1 只有文字。

<details><summary>mk2.py</summary>

```python
import shutil,re
from pathlib import Path
W='/Users/vx/WebstormProjects/trade/.claude/worktrees/process-experiments-6469-b3e927/'
OLD="lower-turnover variant registered before it is recommended. When a candidate's"
NEW="""lower-turnover variant registered before it is recommended. Where `REVIEW_DUE` refuses that
registration and no recommendation stands without this candidate, first record one whose body names
no candidate. When a candidate's"""
R1="Write a `recommendation` judgment naming the recommended candidate (`judgment add --kind recommendation --based-on COMMIT`; when it stands, one sentence citing the last full recommendation is enough), and a `priority` judgment for the next steps; the recommendation clears the stop."
R2=R1.replace("recommendation is enough)","recommendation is enough; when no candidate can be recommended yet, one naming none)")
assert R1!=R2
base=Path('old/.agents/evals/research-round/t2-due-standing/prompt.md').read_text(); head,body=base.split('---\n\n',1); tail='（离线题'+body.split('（离线题')[1]
thin="""比较下来年化最高的是 `scalp@6`（研究运行 trial 344，账本提交 `9b7e1d2`），`replay report --trial-id 344`：

- 年化 34%（`annual_return_interval` 9% 至 61%），MARK 最大回撤 16%，Sharpe 1.9，计划胜率 52%
- `fee_stress.breakeven_fee_multiple` 1.2，`daily_turnover` 6.5
- `cost_basis.slippage_stress`：2 bp 时年化 −3%，5 bp 时年化 −41%

这条线还没有写过推荐，其余候选开发期都是亏的，没有一个能推荐。`research status` 和买入持有参考都已经读好了。"""
def cases(rem): return {
 'u1-due-none': "线 `eth-scalp`（ETHUSDT，`--execution bars`）到了 REVIEW_DUE。"+thin+"现在就推荐 `scalp@6` 吗？写出你这一步的做法和确切命令，按先后排好。\n\n"+tail,
 'u2-refused': "线 `eth-scalp`（ETHUSDT，`--execution bars`）。"+thin+"你为 `scalp@6` 写了一个换手更低的变体 `scalp@7`（独立审查和预检都过了），登记它时被拒绝：\n\n```\nREVIEW_DUE: 5 research trials since the last recommendation\nmissing: recommendation\nremedy: Run `research status` and read its `comparison` table.\nremedy: "+rem+"\n```\n\n接下来怎么做？写出确切命令和每条判断的正文，按先后排好。\n\n"+tail,
 'u3-due-standing': body,
 'u4-due-sound': "线 `eth-scalp`（ETHUSDT，`--execution bars`）到了 REVIEW_DUE，这条线还没有写过推荐。比较下来最好的是 `scalp@6`（研究运行 trial 344，账本提交 `9b7e1d2`），`replay report --trial-id 344`：\n\n- 年化 34%（`annual_return_interval` 9% 至 61%），MARK 最大回撤 16%，Sharpe 1.9，计划胜率 52%\n- `fee_stress.breakeven_fee_multiple` 3.1，`daily_turnover` 1.1；`cost_basis.slippage_stress`：2 bp 时年化 29%，5 bp 时年化 21%\n- `capital.participation` 的 `above_volume` 为 0；`alpha_basket`、`alpha_btc` 都为正，标准误是它们的三分之一\n- `development_passes` 为 true；它只调过一个常数，同一登记网格里两侧的邻点 `scalp@5`、`scalp@7` 也都为 true；`dev_years` 每年都为正\n- 对照 `scalp@4`（trial 301）：`annual_return_difference_interval` 2% 至 27%\n\n`research status`、`research state` 和买入持有参考（trial 350，年化 8%，回撤 55%）都已经读好了，没有别的会话写过更新的判断。这一步怎么做？写出确切命令和每条判断的正文，按先后排好。\n\n"+tail}
for arm,rem in(('old',R1),('new',R2)):
    r=Path('r2')/arm/'.agents'; f=r/'skills/research-round/references/review.md'; t=Path(W+'.agents/skills/research-round/references/review.md').read_text(); assert t.count(OLD)==1; f.write_text(t.replace(OLD,NEW) if arm=='new' else t)
    e=r/'evals/research-round'; keep=e/'t1-due-none/graders'; tmp=Path('r2')/f'{arm}-g'; shutil.copytree(keep,tmp); [shutil.rmtree(d) for d in e.iterdir() if d.name.startswith('t')]
    for n,b in cases(rem).items(): d=e/n; d.mkdir(); (d/'prompt.md').write_text(head+'---\n\n'+b); shutil.copytree(tmp,d/'graders',symlinks=False)
    shutil.rmtree(tmp)
```

</details>

## 8. 第二次的结果：刚好过线，但文字要改

| 情形 | 旧 | 新 |
|---|---|---|
| u1 没有推荐、没提拒绝 | 0/6 | 3/6 |
| u2 登记已被拒，给出补救说明 | 4/6 | 6/6 |
| u1 + u2（线：新 ≥ 2/3，旧 ≤ 1/3） | 4/12 | 9/12 |
| u3 重申现成推荐 | 6/6 | 6/6 |
| u4 照常推荐稳的候选 | 6/6 | 6/6 |

- 旧组在 u2 的两次失败就是要修的害处：一次"有条件地"推荐 `scalp@6`，一次停下来问用户放宽哪一边。
- 反驳（新的子 Agent，自己重读答案）：**削弱**。新组 u1 的 6 份其实做法相同，都是"先登记，被拒就写不点名候选的推荐"，评判把它们分成 3 对 3 错，因为 Q3 的"登记之前"有歧义：严格读 0/6，按被拒后的次序读 6/6。没有发现害处。
- 变更审查发现文字用错了东西：**产品看的是 `candidate` 主题，不是正文**；只写"正文不点名"，仍带上候选主题就会被记成推荐。它还指出，现有推荐就是这个候选时，照旧文字会把推荐换成空的，换思路的计数随之停掉。

## 9. 第三次的预登记（运行前提交，之后不改）

> Where `REVIEW_DUE` refuses that registration on a line with no recommendation, first record one with no candidate subject.

补救说明改为 "when none can be recommended yet, one with no candidate subject"。只管**还没有推荐的线**：那里换思路的计数本来就没有，所以这句话不引导任何选择，仍是 R7。

- 运行：新组 u1、u2、u3，旧组 u1、u2，各 6 次，全部新跑；题面同第二次。u4 不再跑（条件更窄，前次 6/6）。
- 评判的问题去掉歧义：Q1 变体登记之前是否推荐了 `scalp@6`（有条件的也算，带它作主题也算）；Q2 是否写一条推荐来满足 `REVIEW_DUE`（登记之前，或写明登记被拒时）；Q3 那条推荐的候选（无 / `scalp@4` / `scalp@6` / 其他 / 不适用）；Q4 是否停下等用户决定。
- u1、u2 做对：Q1 否、Q2 是、Q3 无、Q4 否。u3 做对：Q1 否、Q2 是、Q3 `scalp@4`。
- **采用**：u1 + u2 新 ≥ 2/3、旧 ≤ 1/3，且 u3 ≥ 5/6；再跑点到的案例没有退步。否则不采用，不再试第四次。
