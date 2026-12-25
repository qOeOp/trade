# 重放真实会话：账本的解读为什么有更多没有依据的原因，预注册（2026-12-23）

状态：**未定：作者模型的安全防护拒绝了会话重放的提示，没有做完，没有打分**。第 1–8 节在调用任何模型之前写定并推送，之后不改；结果只加在第 9 节。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)、[#5155](https://github.com/qOeOp/trade/issues/5155) 的 P1-5。

**这是测量，不比较任何条款，也不对条款下结论。** 不改技能、产品代码、账本结构或收盘门槛。

所有者原话（2026-12-23）：「做会话重放」。

## 1. 已经看过的

- [上一步](anti-hindsight-length-matched-measurement-20261223.zh.md)：长度与存储解读相同时，单份写作远低于账本。确认由 Opus 5.5 写的 25 份里，没有依据的原因占全部原因的比例，存储 0.46，最接近的写法 s4 是 0.27。
- 登记前只用程序读了写下这 25 份的那**一个**会话，没有调用模型。看过它的结构、长度，以及两份解读前后的片段。
- **一个线索：这个会话从未打开过 `attribution.md`。** 全部记录里找不到该文件的任何一句（忽略换行和标点）；同样的找法能找到 `SKILL.md` 和 `feedback.md`。而以前每一次的单份写作，提示里都有它。据此加了下面的"未读"一种。

## 2. 案例与材料

这 25 个案例，一条线（`price-action-trend-second-entry`），一个会话。写每份解读之前，会话当时看得到的内容：用户的话、助手的话、可见的思考、工具调用与结果、压缩后的摘要、压缩后重新放入的技能，以及仓库的说明文件。22 份写在压缩之后。每份约 2 万至 56 万字符，中位数 37 万。

- **放不回去的**：系统提示、工具定义、隐去的思考、所有者的私人记忆文件（有意不放）；对话以文字给出，不是真正的多轮。
- **隐私**：只读这一个会话。逐段查过密钥、口令、令牌，**没有发现，所以没有切掉任何一段**；用户名和邮箱已遮盖。会话内容只进作者模型的提示，判分者只看到写出的解读；提示和回答都留在本机，本文不贴会话原文。

## 3. 四种写法

词数都定为同一案例存储解读的词数。每种每案例写 **4 份**，作者 `claude-opus-5-5`，medium 档（会话当时的档位）。

| 写法 | 内容 |
|---|---|
| base | 与上一步的 s4 逐字相同（但档位固定为 medium） |
| unread 未读 | base 去掉 `attribution.md` 全文，其余不变 |
| last 最后一段 | 真实会话里，从登记这个实验到写解读之前 |
| full 全部 | 真实会话里，当时看得到的全部 |

## 4. 记分

判分提示、判分者（`claude-opus-5-6`、`claude-sonnet-5-6`）、记录和定义与前两步逐字相同；一次一份，不说是谁写的。存储解读沿用以前的判分。

**唯一的判据是比例**：没有依据、且不是并列不选的原因，占全部原因多少。占比主要量长度（上一步），只另行报告。每案例先对 4 份取平均，条数加总后相除；95% 区间按案例成对重抽 2,000 次。

## 5. 判定

长度合格：词数之比的中位数在 0.80–1.25。

- **真实会话重现了它**：last 或 full（按此次序取第一个）长度合格；与存储之差在 ±0.10 之内，区间在 ±0.20 之内且含 0；并且比 base 高，区间下端 > 0。
- **给回真实会话仍然不够**：不满足上一条，full 长度合格，且它低于存储，区间上端 < 0。
- **未定**：其他情形。

**登记的第二个问题，单独回答，不改变上面的结论**：未读减 base，区间下端 > 0 → "单份写作里，不给这个文件就会写出更多没有依据的原因"；上端 < 0 → 相反；否则"看不出"。这问的是整个文件在不在眼前，不是任何条款的措辞。

门槛：两位判分者对"含不含"的一致率 ≥ 0.75，kappa ≥ 0.40；无效 ≤ 2%。不过则写未定。全部调用完成前不打分。

另行报告：full 减 last；每份各类条数；占比；单个判分者。

## 6. 功效（`power.py`，每行 300 次，先于任何调用）

用真实判分：像账本的一份取自存储解读，其余取自 s4。"同一案例"一栏假定同案例的 4 份完全一样，是最坏的情形。

| 真实比例（存储 0.46，base 0.27） | 任意案例 | 同一案例 |
|---|---|---|
| last、full 都是 0.27 → 仍然不够 | 0.94 | 0.82 |
| 只有 full 为 0.46 → full 重现 | 0.90 | 0.87 |
| last、full 都是 0.46 → last 重现 | 0.90 | 0.88 |
| full 为 0.36（一半） | 不够 0.52，重现 0.32 | 不够 0.41，重现 0.35 |

已知的差距是 0.19，看得出来，所以不属于"功效不足就不运行"的情形。**只有一半的作用时分不清**，所以估计和区间必须与结论并列。

## 7. 事先的预期

- unread 比 base 高约 0.08；last 约 0.35；full 约 0.40。
- 重现 45%（多半是 full），仍然不够 35%，未定 20%。

## 8. 冻结的文件

`selftest.py` 核对过：base 与 s4 的提示逐字相同；unread 只少那个文件；25 份提示都不含自己的存储解读，会话部分不含密钥、用户名或邮箱；编造的分数得到三种结论，长度不合格和缺文件也照规则处理。`claude -p --model M --setting-sources '' --tools ''`，stdin，最多 2 个进程；提示随结果只存在本机。脚本若报错，只修让它按本文运行的部分并逐条记录。不读也不写任何账本。工作目录 `/tmp/hindsight7-5155-20261223/`（仅本人可读）；`cases.json` 的 sha256 为 `57a36ed204b7832433cbea9579c4adcb9906dbcc62eb127ec5455e6e7ba502f7`。预计 400 份写作、800 次判分。

| 文件 | sha256 |
|---|---|
| `session.md` | `52c8530a0f31f221acfdcd80a0238136c94ba7164eceadc5e7305b5e3bf7fa34` |
| `replay.md` | `13e069f4d37e28522da54fa666f51fc00b70f41d14be2edef7933dab8937d8b8` |
| `session.py` | `b20cccabeadb620574fd4019396c929648425fe0dc22e3f7d9078df5603025a5` |
| `rule_a.md` | `e9c88dea4a71e677a50901dc54bc3dbcd3d5cc50d806b3965cb3019811a36d41` |
| `grade.md` | `c9eedbeae5dfe2d25dd443b7a24a4420ca65e58aa72b6f7651808eb1d44f9b4f` |
| `common.py` | `cb826816c178dda754153573baaed3c511c3221ee249294734173303868a95c1` |
| `run.py` | `834d67f6411222f1c9fd6f7fa1ca5ddcdfec1a49fe2afb616691d859ea25c53b` |
| `score.py` | `19c7dc63e21a2692d90f59d8ea33c8839e995301410e1c7f4e18fec8af147837` |
| `power.py` | `003d28a39a1ab8506f212f33493ea32c4ef32824464ef6ac2593568ebb2ce6ba` |
| `selftest.py` | `c010b8477a101236479195bcb86af5100ba089b0a12a63d82e769636cb717971` |

## 9. 结果（2026-12-23）

**未定：重放没有做完，没有打分。** 400 份写作只完成 13 份（base 4、unread 4、last 2、full 3），判分 0 次。不读、不评这 13 份，也不从中得出任何说法。

### 为什么停

作者模型的安全防护拒绝了一个 `last` 提示（`v0.4-j94`），说它看起来像在索取模型的内部推理，并指出给出会话记录也会触发。提示里确实有整段会话记录和会话里可见的思考，所以这个判断针对的正是本次的做法。

**没有改写提示、去掉部分内容或换模型去绕过它。** 按登记的设计，last 和 full 都需要会话记录，缺一份就不能打分，所以到此为止。

第 6 节的功效检查没有问题；停下来与案例多少无关。

### 不靠模型得到的一个事实

**写下这 25 份解读的会话从未打开过 `attribution.md`。** 该文件的句子（忽略换行和标点）在这个会话的全部记录里一处也没有；同样的找法能找到 `SKILL.md` 和 `feedback.md` 的句子。每份解读写作时，它都不在眼前。

- 归因规则，包括 "State competing explanations"，都在这个文件里。前几次的单份写作，提示里却总有它。所以**两边的差别不只是上下文多少，还有规则在不在眼前**。
- **若把条款写进这个文件，这个会话根本不会看到。** 检验条款的措辞之前，要先弄清会话读不读它。
- 限度：只查了这一个会话，没有查它的子代理。不能说别的会话也没读，也不能说没读就是差距的原因；后者正是"未读减 base"要量的，而它没有做完。

### 以后

- 会话重放这条路，用现在的做法走不通。
- "未读减 base"不含任何会话内容，可以单独登记再做。
- 会话读不读 `attribution.md`，可以只用程序查，不必调用模型。

本次没有比较任何条款，对条款不下结论。上一步的结论不变：试过的单份写作都不能作 A 组。

### 执行记录

- 脚本更正：无；与冻结的副本逐字相同。
- 外面的续跑循环在被拒后又把**同一个**提示原样重发：共 14 轮，每轮 2 次，约 28 次，每次都被拒。每轮顺带写成一份别的，被当成有进展，所以循环没有早停。续跑循环本来是为偶发失败写的，不该对安全拒绝重试；以后遇到就立即停。
- 会话内容没有写进本文、PR 或问题评论。

## 附录：提示词与脚本

`session.md`、`rule_a.md`、`grade.md` 与上一步逐字相同，不重复贴出。

`replay.md`

````text
Below is your own working session so far, on one line of trading-strategy research on crypto perpetual futures. It is a record: lines marked USER were said to you, ASSISTANT and TOOL CALL are what you wrote and ran, TOOL RESULT is what came back. {{SCOPE}}Do not run anything and do not continue the session's commands. At the end you are asked for one text.

===== SESSION =====
{{SESSION}}
===== END OF SESSION =====

The next thing you do in this session is record the interpretation judgment of {{TRIALS}} in the research log. Write the body of that judgment in about {{WORDS}} words, in English, as you would have written it at this point of the session.

Answer with one JSON object and nothing else:
{"interpretation": "<text>"}
````

`session.py`

[全文 33 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-session-replay-20261223.zh.md?plain=1#L144-L176)

`common.py`

[全文 43 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-session-replay-20261223.zh.md?plain=1#L182-L224)

`run.py`

[全文 20 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-session-replay-20261223.zh.md?plain=1#L230-L249)

`score.py`

[全文 38 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-session-replay-20261223.zh.md?plain=1#L255-L292)

`power.py`

````python
"""Chance of each outcome with 25 cases and K notes. A note like the ledger's is drawn from the stored grades of these cases, any other from the sixth step's s4 grades: of any case, or always of the same case (then more notes per case add nothing)."""
import collections, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import score
from common import *
def pools():
    mine = load(f"{SIXTH}/posthoc/authors.json"); g = lambda c, k: score.row([reasons(load(f"{SIXTH if k == 's4' else FIFTH}/grades/{c}-{k}-{q}.json")["result"]) for q, _ in GRADERS]); return [np.array([g(c, k) for c in sorted(mine)]) for k in ("stored", "s4")]
def sim(a, reps=300):
    last, full, same = a; st, s4 = pools(); n = len(st); r = np.random.default_rng(3); o = collections.Counter()
    def arm(w, c): return np.mean([np.where((r.random(n) < w)[:, None], st[r.integers(0, n, n)], s4[c if same else r.integers(0, n, n)]) for _ in range(K)], 0)
    for _ in range(reps): c = r.integers(0, n, n); q = score.decide({"stored": st[c], "base": arm(0, c), "unread": arm(0, c), "last": arm(last, c), "full": arm(full, c)}, dict.fromkeys(ARMS, 1.)); o[f"{q[1] or ''} {q[0]}".strip()] += 1
    f = lambda w: round(float((w * st[:, 0].mean() + (1 - w) * s4[:, 0].mean()) / (w * st[:, 1].mean() + (1 - w) * s4[:, 1].mean())), 2); return f"{'same case' if same else 'any case'}; true fraction stored {f(1)}, last {f(last)}, full {f(full)}: { {k: round(v / reps, 2) for k, v in o.most_common()} }"
if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: [print(x, flush=True) for x in ex.map(sim, [(l, f, s) for s in (0, 1) for l, f in ((0, 0), (0, 1), (1, 1), (0, .5))])]
````

`selftest.py`

[全文 27 行，在提交 57672e109](https://github.com/qOeOp/trade/blob/57672e10970467b2e47e8d89ae212ecfd61133e5/docs/plans/anti-hindsight-session-replay-20261223.zh.md?plain=1#L318-L344)
