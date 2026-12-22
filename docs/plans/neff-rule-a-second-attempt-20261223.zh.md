# 有效独立观测数（tau_int 与 N_eff）：规则 A 第二次尝试预注册（2026-12-23）

状态：**INCONCLUSIVE（不定），不改**：校准接受 96 个向量，下限 100，两臂比较没有运行（第 11 节）。第 1–9 节与脚本在读取任何账本数据之前提交并推送（d4ddf5eba），之后不改；第 10 节先于拟合提交。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Effective independent observations"一行；[第一次尝试](neff-rule-a-experiment-20261222.zh.md)（PR #5980）是 INCONCLUSIVE。

所有者原话（2026-12-23）：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」。

通过规则、U、P、δ 与校准要求只以 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md) 为准。只做实验并记录：不改技能、产品代码、账本结构或收盘门槛；PASS 也只记录。

## 1. 已经看到过什么

写本文时没有打开账本，也没有打开第一次留在 `/tmp` 的数据。但第一次的文档、日志和记录里的这些数字已经看到，设计可能受它们影响：

- 校准：8,000 个向量接受 45 个（另一条随机数流 50 个），下限是 50；接受率约 0.56%；接受集的参数分位和各目标的拟合。
- 账本：531 个研究运行的开发期门槛换成 Geyer tau_int 后改变 0 个；107 条 `search_exposure` 命中 2 条，按独立观测算显著性的 0 条；397 个有对照的登记；配对日差 tau_int 的 10/50/90/100 分位 1.00/1.12/1.92/7.20；10 条线 / 409 个有留出期读数的候选；按现行门槛有候选通过的线 2 条（1 个和 15 个通过者）；f = 0。
- 单看检验：tau_int = 47 时单侧 5% 检验误报 40.9%，修正后 5.7%。
- 兄弟实验：[粗到细网格第二次尝试](euler-grid-rule-a-second-attempt-20261223.zh.md)校准成功，用的是另一个模型；它的总体 ΔU 与格子结论看过，没有用在这里。
- 本次冒烟：假账本和随意指定为"接受"的 20 个向量上跑通了 `compare`（总体 800 条线，ΔU −0.0014 [−0.0032, +0.0003]，判定函数给出 FAIL）。看到之后没有改模型、格子、δ 或判定。

因此接受数下限不设在 45–50 附近，改为 **100**（更严）；其余门槛照抄规则 A 或第一次的容差，没有按上面的数字调整。

## 2. 两种做法

- **现行**：产品和技能今天的算法。
- **新**：候选规则（#5352 2026-12-13 评论）："whenever computing significance, power, or sample-size budgets on autocorrelated series"，用 Geyer 初始正序列的 tau_int，标准误 = s·√(tau_int / N)，取代按 N 个独立观测算的、短滞后自动 Newey-West 的标准误。产品的配对区间用 7 天块自助法，既不是独立观测，也不是 Newey-West；规则是否管它，原文没有说清。这里取**最宽的解释**（也管），因为要找的是规则可能起作用的地方。

## 3. 规则可能改变决定的每一处

只读代码与技能文字得出：

| 编号 | 决定 | 读标准误的地方 | 新做法怎样算 | 会不会传到推荐 |
|---|---|---|---|---|
| S1 | 开发期门槛，紧缩夏普 ≥ 0.5 | `measures.serial_factor` | 换成 tau_int | 会，但 ≥ 0.5 等价于 SR ≥ SR0，只有"算不出"会变 |
| S2、S3 | 留出期门槛：计入此前试验数；只计参与者数 | 同上 | 同上。第一次没有逐个核对 | 同上 |
| S4、S4b | 候选与对照是否分得开（`intervals_cross_zero`）；只看收益区间 | `comparison.paired` 的块自助标准误 | 收益区间以估计值为中心，半宽乘以 Geyer 标准误 / 自助标准误；回撤区间不变 | 经 S8–S10 |
| S5、S5b | 可检出差异：登记的 `minimum_effect`、观察到的差别是否达到它 | 同上 | 同样的倍数 | 影响下一个实验的选择，账本看不出选了什么 |
| S6 | 年收益区间是否含 0 | `annual_return_interval` | 同样的倍数 | 只是读数 |
| S7 | 市场截距的 t | 自动带宽 Newey-West | Geyer。账本没有市场日收益，用"日收益均值的 t 是否 ≥ 1.96"代替 | 只是读数 |
| S8 | 推荐谁：全部门槛的通过者 | S4 的区间，经 [review.md](../../.agents/skills/research-round/references/review.md) 的规则："分不开的候选里取修订较少的" | S4 | **直接** |
| S9 | 同上，只要求过开发期门槛 | 同上 | 同上 | 直接（关线前的推荐） |
| S10 | 同 S9，每 5 次运行读一次 | 同上 | 同上 | 同上 |
| S11 | Agent 自己算的检验（不经回放的信号检验等） | Agent 的文字 | tau_int，多合约再除以横截面因子 | 决定哪个改动送去回放 |

不受影响，不必测：换做法与 `REVIEW_DUE`（只数运行、比开发期夏普原值）；否决年（收益 ≥ 0）；安慰剂的 t 检验（50 份各自独立打乱的市场，没有序列顺序）；有效试验数（试验之间的相关，不是时间上的）；`sharpe_lo`（只显示）。

**第一次漏掉的是 S8–S10**：显著性不进门槛，但进推荐的先后。第一次只读了 `search_exposure` 一类文字，S11 这次读全部判断、登记正文和关线总结。

**S8–S10 的规则**：b = 通过者里开发期夏普最高的；与 b 的比较分不开的通过者和 b 之中，取离根修订数最少的，再取夏普较高的。比较按模板的设计（7 天块、999 次、α = 0.05）。技能还要求看费用占比和邻点，账本里不能完整重建，两臂都不算。

**S11 的归类**：对正则 `SIG`（同第一次）命中的文字，两个没有背景、互不通气的子 Agent 各自逐条归为 `none`（没有自己算的显著性、标准误、区间或 p 值，包括引用产品读数）、`adjusted`（有，并写明块自助、Newey-West、聚类、有效样本，或按不重叠独立事件合并）、`naive`（有，且没写明；拿不准的归这里），`naive` 再分 F（资金费率、溢价、持仓、波动水平或重叠窗口；拿不准的归这里）、P（多合约日收益合并）、I（其他）。任一个判 `naive` 就算 `naive`，使效应更大。f = min(1, `naive` 条数 / 有对照的非重试登记数)。

## 4. 需要多少次不同的决定

- U 的差 = q × g，q 是推荐不同的线的占比，g 是这些线上样本外夏普的平均改善。g 取 0.5 这样大的值时，达到 δ = 0.02 也要 q ≥ 4%。换成更小的 g，要的 q 更大。
- 模拟里，设不同的线上差值的标准差为 1：n = 2.80² × q / δ²，不同的线数 q·n = 2.80² / g² ≥ **31 条**，才有 80% 的机会检出 δ。
- 账本只有十几条线。q = 4% 时 14 条线里至少看到一条不同的概率只有 44%，要 40 条线才到 80%。所以**账本自己不能判定，只能校准模拟**；账本上 0 次不同也不能排除 q 高达 19%（95% 上界）。这些数随测得的线数一起报告。
- 不论账本的计数是多少，都运行模拟：两臂在校准总体上是否"完全相同"，由模拟的每条线判断，这是 experiment-acceptance.md 的原文。相同时走规则 1 的例外条款，在两臂不同的格子里检验。

## 5. 模型

第一次的 `neff.py`（该文件不变，SHA-256 见下，全文与差别在那份文档第 10、11 节）加三处：

1. **推荐的先后**：第 3 节 S8 的规则进入两臂，取代"推荐开发期夏普最高者"。两个运行误差之差的白噪声标准误由改动树上两者的路径长度和 ρ 得出；分得开的界限 = 1.96 × 倍数 × 该标准误，倍数从账本的 S4 配对里成组抽取（现行：产品区间；新：Geyer）。
2. **真实的自相关**：每次改动的误差方差乘以同一配对的（自助方差因子 + Geyer 方差因子）/ 2。真值取两个估计的平均，不偏向任何一臂。
3. 线的历史、f、信号类别、9 个目标都从本次重新抽取的数据测量。

第 1 处不影响校准目标（"有没有候选通过"与推荐谁无关）。没有信号检验（f = 0）时每个位置只抽一个信号，分布相同。

## 6. 校准

- 11 个自由参数、均匀先验、9 个目标、每向量 300 份账本、2.5%–97.5% 容差：与第一次完全相同，一项不放宽，先验不收窄到第一次的接受集。
- **预算 40,000 个向量**。接受率 0.56% 时期望 225 个；就算只有 0.35%，期望 140 个，少于 100 个的概率 < 0.1%。
- **种子 5352231，只此一条流**：向量 `default_rng([5352231, 0])`，第 i 个向量的历史 `default_rng([5352231, 1, i])`，总体 `[5352231, 3, i]`，格子 `[5352231, 10 + 格号, i]`，检验误差表 `default_rng(5352231)`。
- 少于 100 个接受：INCONCLUSIVE，不比较，不追加向量，不换流。

## 7. 总体、格子、判决

- 总体：最多 400 个接受向量，各 4,000 条线，f 与类别为实测值。
- 54 格：开发期真实夏普 {0, 1, 2} × 衰减 {1.0, 0.6, 0.3} × 年化波动 {账本中位, 50%} × {资金费率类信号 f = 1，独立信号 f = 1，没有信号检验 f = 0}。第三类只剩推荐的先后起作用。每格 400 个向量 × 200 条线 = 80,000 条。
- 区间按向量聚类，均值 ± 1.96 标准误。δ = 0.02。80% 功效要求半宽 ≤ 0.014；n = 2.80² × 1 / 0.02² = 19,600 条独立的线已够，格子取 80,000 条留给向量间差别。
- **规则 1**：总体 ΔU 区间整体 > 0；ΔP 估计 ≥ 0 且下端 ≥ −δ。总体上每条线两臂推荐都相同时：每格 ΔP 估计 ≥ 0 且下端 ≥ −δ，且至少一个两臂有不同的格子 ΔU 区间整体 > 0。
- **规则 2**：每格 ΔU、ΔP 下端 ≥ −δ。
- 全部满足 → **PASS**；有不满足且该区间半宽 ≤ 0.014 → **FAIL**；不满足的都没有功效 → **INCONCLUSIVE**。
- 只报告：f = 1 全为资金费率时的总体；推荐率、推荐噪声的概率、推荐中样本外 ≤ 0 的比例、试过的信号数。

## 8. 预测（运行前写下）

- S1–S3：0 次不同。S4：几个百分点不同。S8：0 条线；S9、S10：很少几次。S11：`naive` 有几条，f < 0.05。
- 校准成功的把握约九成。
- 总体上两臂不完全相同，不同的线 < 2%，|ΔU| < 0.003，因此最可能是 FAIL（规则 1 的 U 没有严格提高）；若 f > 0 且信号检验带来的好处够大，也可能 PASS。
- 新做法多数时候让区间变宽，推荐偏向修订较少的版本：噪声与强衰减时略好，真优势不衰减时略差。

## 9. 执行与局限

- 数据：v0.4–v0.7 为公开 DoltHub `vincent/trade-research` 的浅克隆，v0.8 为归档备份在 `/tmp` 的副本；都从第一次在 `/tmp/neff-rule-a/clones` 的副本再复制一份，只在新副本上运行 dolt，全部重新抽取，并与第一次的抽取比对。不碰现行账本，不读凭据，不打开归档目录。
- 顺序：抽取 → `sites.py texts` → 两个子 Agent 归类 → `sites.py ledger` → `neff2.py measure` → **提交第 0 步结果** → `bank`、`fit` → `compare`。
- 列名与类型在各代不同时只改 SELECT 或读取方式，并写明。
- 事先知道的局限：推荐规则只重建了"修订较少"一条；模型里各运行波动相同，用夏普差代替日对数收益差；回撤区间不进模型；S5 影响的是提什么实验，不能模拟；格子里 f = 1 是假设，不是历史。
- 冒烟只用假账本：两臂倍数相同则推荐相同；倍数为 0 则推荐夏普最高者；路径与方差公式与直接计算一致（`check.py`）。
- 原始输出在 `/tmp/neff-rule-a2/out/`。

SHA-256：

    eedb0e002c728bd39fc4a0d6fd445b7abe342f02cc01af0b12c7b4cc4017a38c  extract.sh
    219692ff7833cdc590530f3f3be96074d6b18531dcfa17f371da6c313635c887  sites.py
    69872daac28c739a44f8fb3b9a1f18e833742dd2352f23dee22bbe5be143c507  neff2.py
    a6e63443425996b3f5b029374dbe0682e006fe25d11274b69ac9049de3d89d2f  check.py
    83d6404a5382a84b73d6e926ef8477c140d1b04a4c13116c0bec7a08df224891  neff.py

### 脚本 extract.sh

```sh
#!/bin/zsh
# Read-only SELECTs. Usage: extract.sh LEDGER_COPY GEN OUT_DIR
set -e
cd $1; g=$2; o=$3
q() { dolt sql -r json -q "$2" > $o/$g-$1.json }
q lines "SELECT l.line_id, l.name, l.dev_start, l.dev_end, l.created_at, (SELECT MIN(c.created_at) FROM line_close c WHERE c.line_id = l.line_id) AS closed_at FROM research_line l ORDER BY l.line_id"
q trials "SELECT t.trial_id, t.line_id, t.purpose, t.source_sha256, t.research_registration_id, t.trade_start, t.trade_end, t.created_at, r.status FROM trial t LEFT JOIN run r ON r.trial_id = t.trial_id ORDER BY t.trial_id"
q returns "SELECT rt.trial_id, rt.ts_event_ns, rt.native_return FROM run_return rt JOIN trial t ON t.trial_id = rt.trial_id JOIN run r ON r.trial_id = t.trial_id WHERE t.line_id IS NOT NULL AND t.purpose IN ('research', 'history') AND r.status = 'passed' ORDER BY rt.trial_id, rt.ts_event_ns"
q registrations "SELECT g.registration_id, g.line_id, g.control_trial_id, g.retry_of, g.created_at, d.method, d.block_days, d.resamples, d.inner_resamples, d.seed, d.alpha, d.minimum_effect, d.design_reason, (SELECT COUNT(*) FROM registration_grid_point p WHERE p.registration_id = g.registration_id) AS points FROM research_registration g LEFT JOIN comparison_design d ON d.design_id = g.comparison_design_id ORDER BY g.registration_id"
q parents "SELECT source_sha256, parent_source_sha256 FROM candidate"
q judgments "SELECT judgment_id, kind, line_id, supersedes, body FROM judgment ORDER BY judgment_id"
q bodies "SELECT registration_id, line_id, CAST(body AS CHAR) AS body FROM research_registration ORDER BY registration_id"
q closes "SELECT line_id, summary AS body FROM line_close ORDER BY line_id"
```

### 脚本 sites.py

```python
"""Where an effective-sample correction can change a decision. Run at the repository root:
  uv run --frozen python sites.py texts W    statistics the Agent wrote down itself -> out/text_hits.json
  uv run --frozen python sites.py ledger W   per-site differing decisions, multipliers of paired comparisons -> out/sites.json"""
import json, math, os, re, sys
from collections import defaultdict
from multiprocessing import Pool
import numpy as np
sys.path.insert(0, os.getcwd()); sys.path.insert(0, sys.path[1])
import neff
from neff import GENS, geyer_tau, ns, rows, sr0_factor
from report import closing_rule, comparison, correlation, measures

DEFAULT = dict(method='paired-circular-log-mean-v1', block_days=7, resamples=999, inner_resamples=99, seed=1, alpha=0.05,
               minimum_effect=0.0, design_reason='template')
Z = 1.959963984540054
tau_of = lambda x: float(geyer_tau(np.asarray(x, float)[None, :])[0])
crosses = lambda i: i[0] <= 0 <= i[1]


def scale(interval, centre, ratio):
    return None if interval is None else [centre + (interval[0] - centre) * ratio, centre + (interval[1] - centre) * ratio]


def compare(control, candidate, design, points):
    """The product's paired comparison and the same one with every return interval's half-widths multiplied by
    (Geyer standard error / the product's block-bootstrap standard error). None when it cannot be made."""
    d = np.log1p(candidate) - np.log1p(control)
    if d.std() == 0:
        return None
    e = comparison.paired(control, candidate, design, points)
    white = d.std(ddof=1) / math.sqrt(len(d)); alpha = design['alpha'] / points
    boot = comparison._outer(d, design['block_days'], design['resamples'], design['seed'], alpha)['se']
    tau = tau_of(d); ratio = white * math.sqrt(tau) / boot
    new = dict(e)
    for k in ('mean_log_basic_interval', 'mean_log_studentized_interval'):
        new[k] = scale(e[k], e['mean_daily_log_difference'], ratio)
    new['annual_return_difference_interval'] = scale(e['annual_return_difference_interval'], e['annual_return_difference'], ratio)
    returns_only = lambda x: {k: v for k, v in x.items() if not k.startswith('max_drawdown')}
    half = min((i[1] - i[0]) / 2 for i in (e['mean_log_basic_interval'], e['mean_log_studentized_interval']) if i)
    z = measures.statistics.NormalDist().inv_cdf(1 - alpha / 2)
    det = e['detectable_annual_return_difference_80pct_normal_approx']
    base = math.exp(365 * float(np.log1p(control).mean()))
    det_new = base * (math.exp(math.log(det / base + 1) * ratio) - 1)
    return dict(cross=[comparison.intervals_cross_zero(x) for x in (e, new)],
                cross_returns=[comparison.intervals_cross_zero(returns_only(x)) for x in (e, new)],
                reach=[design['minimum_effect'] >= x for x in (det, det_new)],
                observed_reach=[abs(e['annual_return_difference']) >= x for x in (det, det_new)],
                m_prod=half / (z * white), m_new=half / (z * white) * ratio, tau_boot=(boot / white) ** 2, tau_geyer=tau)


def choose(members, dev, depth, undistinguished):
    """review.md's tie-break: the highest development Sharpe b, then among b and the members its comparison leaves
    undistinguished the one fewest revisions from the root (then the higher development Sharpe)."""
    if not members:
        return None
    b = max(members, key=lambda i: dev[i])
    return min([b, *(i for i in members if i != b and undistinguished(i, b))], key=lambda i: (depth[i], -dev[i]))


def one_line(job):
    W, g, line = job
    sr = lambda x: float(x.mean() / x.std(ddof=1) * math.sqrt(365))
    count = defaultdict(lambda: [0, 0]); pairs, flips, recs = [], [], []
    def tally(site, a, b, tag=None):
        count[site][1] += 1; count[site][0] += int(a != b)
        if a != b:
            flips.append([site, tag, a, b])
    if True:
        trials = rows(W, g, 'trials'); regs = {r['registration_id']: r for r in rows(W, g, 'registrations')}
        parent = {r['source_sha256']: r['parent_source_sha256'] for r in rows(W, g, 'parents')}
        def depth(c):
            k = 0
            while parent.get(c):
                c = parent[c]; k += 1
            return k
        ret = defaultdict(dict)
        for r in rows(W, g, 'returns'):
            ret[r['trial_id']][int(r['ts_event_ns'])] = float(r['native_return'])
        for t in trials:
            if t['trial_id'] in ret:
                a, b = ns(t['trade_start']), ns(t['trade_end'])
                ret[t['trial_id']] = {k: x for k, x in sorted(ret[t['trial_id']].items()) if a <= k < b}
        val = lambda t: np.array(list(ret[t].values()))
        def design(reg):
            r = regs.get(reg, {})
            return {k: r[k] for k in DEFAULT} if r and r['method'] else None
        for l in [x for x in rows(W, g, 'lines') if x['line_id'] == line]:
            lid, ds, de = l['line_id'], ns(str(l['dev_start'])[:10]), ns(str(l['dev_end'])[:10])
            mine = [t for t in trials if t['line_id'] == lid and t['status'] == 'passed' and t['trial_id'] in ret]
            hist = [t for t in mine if t['purpose'] == 'history' and val(t['trial_id']).std() > 0]
            res, seen = [], set()
            for t in mine:
                tid = t['trial_id']
                if t['purpose'] != 'research' or val(tid).std() == 0:
                    continue
                x = val(tid); reg = regs.get(t['research_registration_id'], {}); de_ = design(t['research_registration_id'])
                # S6 the annual return interval; S7 a mean's t with Newey-West's automatic bandwidth
                if de_ and reg.get('control_trial_id') is not None and len(x) >= 2 * de_['block_days']:
                    v = np.log1p(x); o = comparison._outer(v, de_['block_days'], de_['resamples'], de_['seed'], de_['alpha'])
                    q = np.quantile(o['means'], [de_['alpha'] / 2, 1 - de_['alpha'] / 2])
                    r_ = v.std(ddof=1) / math.sqrt(len(v)) * math.sqrt(tau_of(v)) / o['se']
                    tally('S6 annual return interval holds 0', crosses(q), crosses(scale(q, v.mean(), r_)), [g, tid])
                one = np.ones((len(x), 1)); lags, _ = measures.coefficient_bandwidth(x, one, 0)
                nw = math.sqrt(measures.ols_newey_west(x, one, lags)[1][0, 0]); gs = x.std(ddof=1) / math.sqrt(len(x)) * math.sqrt(tau_of(x))
                tally('S7 |t| of the mean daily return >= 1.96', abs(x.mean() / nw) >= Z, abs(x.mean() / gs) >= Z, [g, tid])
                c = reg.get('control_trial_id')
                if de_ and c in ret and list(ret[c]) == list(ret[tid]) and len(x) >= 2 * de_['block_days']:
                    p = compare(val(c), x, de_, max(1, int(reg['points'])))
                    if p:
                        pairs.append(dict(gen=g, trial=tid, control=c, **p))
                        tally('S4 told apart from control', *p['cross'], [g, tid]); tally('S4b told apart, return intervals only', *p['cross_returns'], [g, tid])
                        tally('S5 declared minimum effect reaches the detectable difference', *p['reach'], [g, tid])
                        tally('S5b observed difference reaches the detectable difference', *p['observed_reach'], [g, tid])
                if t['source_sha256'] in seen:
                    continue
                seen.add(t['source_sha256'])
                same = [h for h in hist if h['source_sha256'] == t['source_sha256']]
                hold = [h for h in same if ns(h['trade_start']) == de and len(ret[h['trial_id']]) >= 365]
                hold = max(hold, key=lambda h: (len(ret[h['trial_id']]), h['trial_id'])) if hold else None
                veto = [float(np.prod(1 + val(h['trial_id'])) - 1) for h in same if ns(h['trade_end']) <= ds and len(ret[h['trial_id']]) >= 360]
                res.append(dict(t=tid, x=x, dev=sr(x), hv=val(hold['trial_id']) if hold else None, veto=veto, depth=depth(t['source_sha256'])))
            if len(res) < 2:
                continue
            ne = correlation.effective_trials(correlation.mean_squared_correlation([ret[r['t']] for r in res]), len(res))
            V = float(np.var([r['dev'] / math.sqrt(365) for r in res], ddof=1))
            holds = [r for r in res if r['hv'] is not None]
            VH = float(np.var([sr(r['hv']) / math.sqrt(365) for r in holds], ddof=1)) if len(holds) > 1 else None
            own = {t['trial_id'] for t in trials if t['line_id'] == lid and t['purpose'] == 'history'}
            before = ns(l['closed_at']) if l['closed_at'] else 2 ** 62
            prior = sum(ns(t['trade_start']) < de + 730 * 86400 * 10 ** 9 and ns(t['trade_end']) > de and t['trial_id'] not in own
                        and t['status'] != 'invalid' and ns(t['created_at']) < before for t in trials)
            saved = measures.serial_factor
            def both(x, n, v):
                a = measures.deflated_sharpe(x.tolist(), n, v)
                measures.serial_factor = tau_of
                b = measures.deflated_sharpe(x.tolist(), n, v); measures.serial_factor = saved
                return a, b
            for r in res:
                a, b = map(closing_rule.development, both(r['x'], ne, V)); tally('S1 development gate', a, b, [g, r['t']]); r['gate'] = [a, b]
                r['all'] = [False, False]
                if r['hv'] is not None and VH is not None:
                    a, b = map(closing_rule.holdout, both(r['hv'], len(holds) + prior, VH)); tally('S2 holdout gate', a, b, [g, r['t']])
                    r['all'] = [bool(r['gate'][0] and a and all(y >= 0 for y in r['veto'])), bool(r['gate'][1] and b and all(y >= 0 for y in r['veto']))]
                    tally('S3 holdout gate at the participant count', *map(closing_rule.holdout, both(r['hv'], len(holds), VH)), [g, r['t']])
            memo = {}
            def apart(i, b):
                if (i, b) not in memo:
                    x, y = res[b], res[i]
                    memo[i, b] = compare(x['x'], y['x'], DEFAULT, 1) if list(ret[x['t']]) == list(ret[y['t']]) else None
                return memo[i, b]
            dev = [r['dev'] for r in res]; dep = [r['depth'] for r in res]
            def pick(arm, key, upto, which='cross'):
                m = [i for i in range(upto) if res[i][key][arm]]
                # equal return series (compare gives None on the same days) count as undistinguished
                und = lambda i, b: list(ret[res[i]['t']]) == list(ret[res[b]['t']]) and (apart(i, b) is None or bool(apart(i, b)[which][arm]))
                return choose(m, dev, dep, und)
            for site, key in (('S8 recommendation among all-gate passers', 'all'), ('S9 recommendation among development-gate passers', 'gate')):
                a, b = pick(0, key, len(res)), pick(1, key, len(res))
                tally(site, a, b, [g, l['name']]); tally(site + ', return intervals only', pick(0, key, len(res), 'cross_returns'), pick(1, key, len(res), 'cross_returns'), [g, l['name']])
                top = max((i for i in range(len(res)) if res[i][key][0]), key=lambda i: dev[i], default=None)
                recs.append(dict(gen=g, line=l['name'], set=key, runs=len(res), passers=sum(r[key][0] for r in res), highest=top, now=a, new=b,
                                 dev=[None if i is None else round(dev[i], 3) for i in (top, a, b)], depth=[None if i is None else dep[i] for i in (top, a, b)]))
            for k in range(5, len(res) + 1, 5):
                tally('S10 recommendation at every fifth run, development-gate passers', pick(0, 'gate', k), pick(1, 'gate', k), [g, l['name'], k])
    return dict(count), flips, pairs, recs


def ledger(W):
    """one_line for every line, in parallel; each comparison has its own registered seed, so the split changes nothing."""
    count = defaultdict(lambda: [0, 0]); pairs, flips, recs = [], [], []
    with Pool(neff.WORKERS) as pool:
        for c, f, p, r in pool.map(one_line, [(W, g, l['line_id']) for g in GENS for l in rows(W, g, 'lines')], chunksize=1):
            flips += f; pairs += p; recs += r
            for k, (a, b) in c.items():
                count[k][0] += a; count[k][1] += b
    q = lambda k: np.percentile([p[k] for p in pairs], [0, 10, 50, 90, 100]).round(3).tolist()
    out = dict(differ_of={k: v for k, v in count.items()}, recommendations=recs, flips=flips, pairs=pairs,
               quantiles={k: q(k) for k in ('m_prod', 'm_new', 'tau_boot', 'tau_geyer')})
    json.dump(out, open(f'{W}/out/sites.json', 'w'), indent=1, default=lambda v: v.item())
    print(json.dumps(dict(differ_of=out['differ_of'], quantiles=out['quantiles']), indent=1)); [print(r) for r in recs]


def texts(W):
    """Every judgment not superseded, registration body and closing summary: each match of neff.SIG with its context."""
    hits, total = [], {}
    for g in GENS:
        j = rows(W, g, 'judgments'); dead = {x['supersedes'] for x in j}
        docs = [(f"judgment {x['judgment_id']} {x['kind']}", x['body']) for x in j if x['judgment_id'] not in dead]
        docs += [(f"registration {x['registration_id']}", x['body']) for x in rows(W, g, 'bodies')]
        docs += [(f"closing summary of line {x['line_id']}", x['body']) for x in rows(W, g, 'closes')]
        total[g] = len(docs)
        for name, body in docs:
            spans = []
            for m in neff.SIG.finditer(body):
                a, b = max(0, m.start() - 250), min(len(body), m.end() + 250)
                if spans and a <= spans[-1][1]:
                    spans[-1][1] = b
                else:
                    spans.append([a, b])
            if spans:
                hits.append(dict(n=len(hits), gen=g, doc=name, text=' [...] '.join(body[a:b] for a, b in spans)))
    json.dump(dict(total=total, hits=hits), open(f'{W}/out/text_hits.json', 'w'), indent=1, ensure_ascii=False)
    print(total, len(hits), sum(len(h['text']) for h in hits))


if __name__ == '__main__':
    dict(ledger=ledger, texts=texts)[sys.argv[1]](sys.argv[2])
```

### 脚本 neff2.py

```python
"""Second attempt: round 1's simulator (neff.py, unchanged file) with the recommendation's tie-break as a second place
where the rule acts. Usage: python neff2.py CMD W [--smoke]
  measure W   (repository root, uv run --frozen) neff.measure plus sites.json's paired multipliers -> out/measured.json
  bank W | fit W | compare W"""
import csv, json, math, sys
from collections import defaultdict
from multiprocessing import Pool
import numpy as np
import neff
from neff import CRIT, DELTA, NAMES, OBS_D, PANEL, RULE_SHARE, TAU_GRID, TAU_LOGSD, TAU_MED, TRIES, interval, sr0_factor_of

SMOKE = '--smoke' in sys.argv
neff.SEED = SEED = 5352231
neff.N_VEC, neff.N_LEDGER, neff.MIN_ACC = (40000, 300, 100) if not SMOKE else (60, 40, 2)
POP_VEC, POP_LINES = (400, 4000) if not SMOKE else (4, 200)
CELL_VEC, CELL_LINES = (400, 200) if not SMOKE else (4, 50)
Z = 1.959963984540054


def tie_break(dev, pas, par, depth, rho, half):
    """Index recommended per line (-1: none). b = the passer with the highest development Sharpe; every passer whose
    difference from b is within half * the white-noise standard error of that difference is undistinguished from it;
    of those and b, the fewest revisions, then the higher development Sharpe."""
    n, R = dev.shape; out = np.full(n, -1); k = pas.sum(1)
    score = np.where(pas, dev, -np.inf); b = score.argmax(1); out[k > 0] = b[k > 0]
    idx = np.flatnonzero(k > 1)
    if not len(idx):
        return out
    P = par[idx]; D = np.zeros((len(idx), R, R), np.int16); at = np.arange(len(idx))
    for s in range(1, R):                      # path length between two runs in the tree of changes
        D[:, s, :s] = D[at, P[:, s], :s] + 1
        D[:, :s, s] = D[:, s, :s]
    path = D[at, b[idx]]
    se = math.sqrt(365 / OBS_D) * np.sqrt(2 * (1 - rho ** path))
    top = dev[idx, b[idx]][:, None]
    und = pas[idx] & (np.abs(dev[idx] - top) <= Z * half[idx] * se)
    und[at, b[idx]] = True
    key = np.where(und, depth[idx] * 1e3 - dev[idx], np.inf)
    out[idx] = key.argmin(1)
    return out


def simulate(rng, v, runs, meas, bk, f, mix, edge=None, sigma=None, arms=('naive', 'neff')):
    """neff.simulate with (1) each change's noise innovation scaled by sqrt(t), t the mean of the two variance factors
    (block bootstrap, Geyer) of one paired comparison drawn from the ledger, (2) the recommendation by tie_break, the
    half-width multiplier being that comparison's m_prod (current) or m_new (new)."""
    p = dict(zip(NAMES, v)); n, R = len(runs), int(runs.max())
    sigma = meas['vol'] if sigma is None else sigma
    noise = rng.random(n) < p['pi0'] if edge is None else np.full(n, edge == 0)
    base = p['m'] + p['S'] * rng.standard_normal(n) if edge is None else np.full(n, float(edge))
    base = np.where(noise, 0.0, base)
    F = p['A_L'] * rng.random(n)
    shape = (n, R, TRIES if f > 0 else 1)
    w = (p['m_w'] + p['s_w'] * rng.standard_normal(shape)) * ~noise[:, None, None]
    eps = rng.standard_normal(shape)
    fit = p['a'] * (rng.random(shape) < p['p_f'])
    screened = rng.random((n, R)) < RULE_SHARE * f
    screened[:, 0] = False
    eta_h, eta_v = rng.standard_normal((n, R)), rng.standard_normal((n, R, meas['veto_years']))
    q = math.sqrt(1 - p['rho'] ** 2)
    se_d, se_h = math.sqrt(365 / OBS_D), math.sqrt(365 / 730)
    mult = np.asarray(meas['pairs'])[rng.integers(0, len(meas['pairs']), (n, R))]      # m_prod, m_new, t
    root_t = np.sqrt(mult[:, :, 2])
    e0, h0, v0 = rng.standard_normal(n), rng.standard_normal(n), rng.standard_normal((n, meas['veto_years']))
    if f > 0:
        cls = rng.choice(3, size=shape, p=mix)
        tau = np.exp(math.log(TAU_MED) + TAU_LOGSD * rng.standard_normal(shape))
        ti = np.where(cls == 0, np.abs(np.log(tau)[..., None] - np.log(TAU_GRID)).argmin(-1), 0)
        j = rng.integers(0, bk['z'].shape[1], shape)
        xi, tau_hat = bk['z'][ti, j], bk['tau_hat'][ti, j]
        D = np.where(cls == 1, PANEL, TAU_GRID[ti]); Dhat = np.where(cls == 1, PANEL, 1.0) * tau_hat
        z = p['kappa'] * ((w + fit) / (se_d * q) + eps) + math.sqrt(1 - p['kappa'] ** 2) * xi
        t = {'naive': z * np.sqrt(D), 'neff': z * np.sqrt(D / Dhat)}
    rows = np.arange(n); live = np.arange(R)[None, :] < runs[:, None]
    out, held = {}, None
    for arm in arms:
        if f > 0 or held is None:
            if f > 0:
                ok = (t[arm] > CRIT) | ~screened[:, :, None]; ok[:, :, -1] = True; pick = ok.argmax(2)
            else:
                pick = np.zeros((n, R), int)
            g = lambda x: np.take_along_axis(x, pick[..., None], 2)[..., 0]
            W_, E_, A_ = g(w), g(eps) * root_t, g(fit)
            theta = base.copy(); e, h, vv = e0, h0, v0
            dev, ho, true = np.empty((n, R)), np.empty((n, R)), np.empty((n, R)); vet = np.empty((n, R), bool)
            par, depth = np.zeros((n, R), int), np.zeros((n, R), int); cur = np.zeros(n, int)
            best = np.full(n, -np.inf)
            for s in range(R):
                th = theta + W_[:, s] if s else theta
                en = p['rho'] * e + q * E_[:, s]; hn = p['rho'] * h + q * eta_h[:, s] * root_t[:, s]
                vn = p['rho'] * vv + q * eta_v[:, s] * root_t[:, s, None]
                if s:
                    par[:, s] = cur; depth[:, s] = depth[rows, cur] + 1
                dev[:, s] = th + F + A_[:, s] + se_d * en
                true[:, s] = p['d'] * th
                ho[:, s] = true[:, s] + se_h * hn
                vet[:, s] = (true[:, s, None] + vn >= sigma / 2).all(1)
                up = dev[:, s] > best
                best = np.where(up, dev[:, s], best); cur = np.where(up, s, cur)
                theta = np.where(up, th, theta); e = np.where(up, en, e); h = np.where(up, hn, h)
                vv = np.where(up[:, None], vn, vv)
            var = lambda x: np.nanvar(np.where(live, x, np.nan), axis=1, ddof=1)
            pas = (dev >= (np.sqrt(var(dev)) * meas['f_dev'])[:, None]) & vet & live
            pas &= ho >= (np.sqrt(var(ho)) * sr0_factor_of(runs, meas))[:, None]
            held = (pick, dev, ho, true, pas, par, depth)
        pick, dev, ho, true, pas, par, depth = held
        b = tie_break(dev, pas, par, depth, p['rho'], mult[:, :, 0 if arm == 'naive' else 1]); rec = b >= 0
        out[arm] = dict(rec=rec, pick=b, src=pick[rows, b], true=np.where(rec, true[rows, b], np.nan), noise=noise, dev=dev, ho=ho,
                        tried=(np.where(screened, pick + 1, 1) * live).sum(1), live=live)
    return out


neff.simulate = simulate                       # neff.fit_one and neff.compare_one look the name up here


def measure(W):
    neff.measure(W)
    m = json.load(open(f'{W}/out/measured.json')); s = json.load(open(f'{W}/out/sites.json'))
    m['pairs'] = [[x['m_prod'], x['m_new'], (x['tau_boot'] + x['tau_geyer']) / 2] for x in s['pairs']]
    json.dump(m, open(f'{W}/out/measured.json', 'w'), indent=1); print('paired comparisons', len(m['pairs']))


def compare(W):
    neff.load(W); M = neff.MEAS; z = np.load(f'{W}/out/fit.npz'); acc = z['vec'][z['acc']]
    if len(acc) < neff.MIN_ACC:
        print('INCONCLUSIVE: not calibrated', len(acc)); return
    rng = np.random.default_rng([SEED, 2])
    pv = acc[rng.permutation(len(acc))[:POP_VEC]]; cv = acc[rng.integers(0, len(acc), CELL_VEC)]
    Fd, In = [1.0, 0, 0], [0, 0, 1.0]
    jobs = []
    for i, v in enumerate(pv):
        jobs.append(('population', i, v, POP_LINES, M['f'], M['mix'], None, None, None, [SEED, 3, i]))
        jobs.append(('report: population, f=1 funding', i, v, POP_LINES // 4, 1.0, Fd, None, None, None, [SEED, 5, i]))
    c = 0
    for edge in (0, 1.0, 2.0):
        for decay in (1.0, 0.6, 0.3):
            for sg in (M['vol'], 0.5):
                for nm, f, mix in (('funding', 1.0, Fd), ('independent', 1.0, In), ('no signal test', 0.0, Fd)):
                    c += 1
                    jobs += [(f'edge={edge} decay={decay} vol={sg:.2f} {nm}', i, v, CELL_LINES, f, mix, edge, decay, sg, [SEED, 10 + c, i])
                             for i, v in enumerate(cv)]
    with Pool(neff.WORKERS, initializer=neff.load, initargs=(W,)) as pool:
        res = pool.map(neff.compare_one, jobs, chunksize=8)
    by = defaultdict(list)
    for r in res:
        by[r[0]].append(r)
    with open(f'{W}/out/vectors.csv', 'w', newline='') as fh:
        wr = csv.writer(fh); wr.writerow(['set', 'vector', 'lines', 'different', *(f'{k}_{a}' for k in res[0][2] for a in ('naive', 'neff'))])
        for r in res:
            wr.writerow([r[0], r[1], r[4], r[3], *(x for k in r[2] for x in r[2][k])])
    table = {}
    for key, rs in by.items():
        t = dict(vectors=len(rs), lines=sum(r[4] for r in rs), different=sum(r[3] for r in rs))
        for k in ('U', 'P', 'rec', 'noise_rec', 'nonpos', 'tried'):
            t[k] = [float(np.mean([r[2][k][a] for r in rs])) for a in (0, 1)]
        t['dU'] = interval([r[2]['U'][1] - r[2]['U'][0] for r in rs]); t['dP'] = interval([r[2]['P'][1] - r[2]['P'][0] for r in rs])
        table[key] = t
    pop = table['population']; cells = {k: t for k, t in table.items() if k.startswith('edge')}
    fine = lambda t: t['dP'][0] >= 0 and t['dP'][1] >= -DELTA
    powered = lambda x: x[2] - x[0] <= DELTA * 1.96 / 2.80
    unmet = []
    if pop['different'] == 0:
        unmet += [('rule 1 P', k, powered(t['dP'])) for k, t in cells.items() if not fine(t)]
        differ = {k: t for k, t in cells.items() if t['different']}
        if not any(t['dU'][1] > 0 for t in differ.values()):
            unmet.append(('rule 1 U in some cell', 'cells', all(powered(t['dU']) for t in differ.values())))
    else:
        unmet += [('rule 1 U', 'population', powered(pop['dU']))] if pop['dU'][1] <= 0 else []
        unmet += [('rule 1 P', 'population', powered(pop['dP']))] if not fine(pop) else []
    unmet += [('rule 2 ' + d, k, powered(t[d])) for k, t in cells.items() for d in ('dU', 'dP') if t[d][1] < -DELTA]
    verdict = 'PASS' if not unmet else 'FAIL' if any(u[2] for u in unmet) else 'INCONCLUSIVE'
    out = dict(verdict=verdict, unmet=unmet, identical_on_population=pop['different'] == 0,
               largest_halfwidth=max((t[d][2] - t[d][0]) for t in [pop, *cells.values()] for d in ('dU', 'dP')), table=table)
    json.dump(out, open(f'{W}/out/compare.json', 'w'), indent=1)
    print({k: x for k, x in out.items() if k != 'table'})
    for k, t in table.items():
        print(k, 'lines', t['lines'], 'different', t['different'], 'U', np.round(t['U'], 4), 'dU', np.round(t['dU'], 5), 'P', np.round(t['P'], 4), 'dP', np.round(t['dP'], 5))


if __name__ == '__main__':
    dict(bank=neff.bank, measure=measure, fit=neff.fit, compare=compare)[sys.argv[1]](sys.argv[2])
```

### 脚本 check.py

```python
"""Invariants on made-up data. Run at the repository root after the smoke files exist: check.py W"""
import json, sys
import numpy as np
import neff, neff2
W = sys.argv[1]; M = json.load(open(f'{W}/out/measured.json')); b = np.load(f'{W}/out/bank.npz'); B = dict(z=b['z'], tau_hat=b['tau_hat'])
v = (neff.LOW + neff.HIGH) / 2; v[0] = 0.2; runs = np.resize([10, 30], 2000)
def arms(M, B, f, mix):
    o = neff2.simulate(np.random.default_rng(3), v, runs, M, B, f, mix); return o['naive'], o['neff']
same = lambda a, b: bool((a['pick'] == b['pick']).all() and (np.nan_to_num(a['true']) == np.nan_to_num(b['true'])).all())
eq = dict(M, pairs=[[1.1, 1.1, 1.0]]); wide = dict(M, pairs=[[1.0, 3.0, 1.0]]); zero = dict(M, pairs=[[0.0, 0.0, 1.0]])
print('equal multipliers, f=0: identical', same(*arms(eq, B, 0, [1, 0, 0])))
print('equal multipliers, D=1 known: identical', same(*arms(eq, dict(z=B['z'], tau_hat=np.ones_like(B['z'])), 1, [0, 0, 1])))
print('wider new intervals: differ', not same(*arms(wide, B, 0, [1, 0, 0])))
a, _ = arms(zero, B, 0, [1, 0, 0]); r = a['rec']
print('zero width recommends the highest development Sharpe among passers; recommending lines', int(r.sum()))
# the path recursion against a direct computation, and the white-noise variance of a difference
rng = np.random.default_rng(0); R = 12; par = np.zeros((1, R), int); par[0, 1:] = [rng.integers(0, s) for s in range(1, R)]
def path(i, j):
    A = [i]
    while A[-1]: A.append(int(par[0, A[-1]]))
    k = 0
    while j not in A: j = int(par[0, j]); k += 1
    return k + A.index(j)
rho = .7; e = np.zeros((200000, R)); e[:, 0] = rng.standard_normal(200000)
for s in range(1, R): e[:, s] = rho * e[:, par[0, s]] + np.sqrt(1 - rho ** 2) * rng.standard_normal(200000)
print('difference variance = 2(1 - rho^path): largest error', max(abs((e[:, i] - e[:, 5]).var() - 2 * (1 - rho ** path(i, 5))) for i in range(R)))
dep = np.array([[path(i, 0) for i in range(R)]]); dev = rng.standard_normal((1, R)); pas = np.ones((1, R), bool); se = np.sqrt(365 / 1096)
for h in (.2, .5, 1., 3.):
    t = int(dev[0].argmax()); S = [i for i in range(R) if i == t or abs(dev[0, i] - dev[0, t]) <= neff2.Z * h * se * np.sqrt(2 * (1 - rho ** path(i, t)))]
    assert neff2.tie_break(dev, pas, par, dep, rho, np.full((1, R), h))[0] == min(S, key=lambda i: (dep[0, i], -dev[0, i]))
print('tie-break equals the direct computation')
```

## 10. 第 0 步：账本上每一处有多少决定不同（拟合前提交）

数据头与第一次相同（v0.4 `rah0i0u9…`、v0.5 `fdui41v1…`、v0.6 `jme298r9…`、v0.7 `3ip2ldi6…`、v0.8 `l8f5hcn6…`）；重新抽取的线、试验、日收益与第一次逐字节相同。脚本与预注册一致，没有改动。

| 决定 | 两臂不同 / 总数 |
|---|---|
| S1 开发期门槛 | 0 / 531 |
| S2 留出期门槛，计入此前试验 | 0 / 412 |
| S3 留出期门槛，只计参与者数 | 0 / 412 |
| S4 候选与对照分得开 | 13 / 476 |
| S4b 同上，只看收益区间 | 23 / 476 |
| S5 登记的最小效应达到可检出差异 | 3 / 476 |
| S5b 观察到的差别达到可检出差异 | 3 / 476 |
| S6 年收益区间含 0 | 58 / 517 |
| S7 日收益均值 \|t\| ≥ 1.96 | 60 / 531 |
| **S8 推荐谁，全部门槛的通过者** | **1 / 14 条线**（有通过者的只有 2 条线） |
| S9 推荐谁，过开发期门槛者 | 2 / 14 条线 |
| S10 同 S9，每 5 次运行 | 4 / 100 |
| S11 Agent 自己写下的检验 | 1,405 份文字命中 715 份，`naive` 3 份 |

- **第一次说"没有规则能改变的决定"，不成立**：推荐的先后会变。S8 不同的是 `cs-funding-carry-v08`（开发期夏普 0.66 的版本换成 0.88 的，修订数都是 7）；S9 另有 `15m-vol-breakout`。
- **方向与预测一致**：S4 的 13 处、S4b 的 23 处全是"分得开 → 分不开"，新做法让区间变宽。配对日差的 Geyer 方差因子 10/50/90/100 分位是 1.00/1.12/1.92/7.20，自助法是 0.83/1.05/1.44/2.76。
- S11：两个读者 715 份里 714 份一致。3 份 `naive` 是一条教科书式的抽样误差说明（v0.6 登记 39，仅一个读者判 `naive`）和同一句"15 笔交易的胜率标准误约 13 个百分点"（v0.8 判断 6、登记 3）。都不是信号检验，但按第 3 节的规则计入：f = 3 / 397 = 0.0076，F 1/3，I 2/3。其余命中几乎都是引用产品的配对比较或论文的数字。
- 第 4 节的数在这里：14 条线，S8 的 1/14 = 7%（95% 区间 0.2%–34%），与"要 q ≥ 4%"相容，账本不能判定，要由模拟判。
- 校准目标与第一次完全相同（同样的 10 条线）；模拟用的配对倍数 476 组。

## 11. 结果：INCONCLUSIVE（不定），不改

**校准没有达到下限，比较没有运行。** 40,000 个向量接受 **96** 个（0.24%），第 6 节要求至少 100 个。所以没有 ΔU、ΔP 及其区间：总体 0 条线，54 格各 0 条线。不加向量、不换流、不降下限，也没有拿这 96 个试跑比较。

第一个障碍解决了，第二个没有：

1. **规则有东西可改**（第 10 节）。账本上按技能文字重建的推荐，在有全部门槛通过者的 2 条线里有 1 条不同，过开发期门槛的 14 条线里有 2 条不同。原因是配对区间变宽，13 / 476 个比较由"分得开"变成"分不开"。收盘门槛仍是 0 处不同，留出期这次也逐个核对了（0 / 412）。
2. **预算算错了**。预算按第一次的接受率 0.56% 估计，但模型变了：第 5 节第 2 处把测得的自相关加进开发期、留出期和否决年的误差，接受率降到 0.24%。最紧的目标由线均值换成了线内留出期标准差（除它以外全满足的有 355 个，加上它只剩 96 个）。应当先在人造账本上量新模型的接受率，再定预算；这是设计失误，不是规则的证据。

| 目标 | 账本 | 模拟中位 | 单独满足 | 除它以外全满足 |
|---|---|---|---|---|
| 开发期：线均值的均值 | 1.017 | 1.296 | 13,584 | 275 |
| 开发期：线间标准差 | 0.450 | 0.969 | 9,783 | 223 |
| 开发期：线内标准差 | 0.914 | 0.862 | 15,416 | 107 |
| 留出期：线均值的均值 | −0.121 | 0.204 | 24,922 | 105 |
| 留出期：线间标准差 | 0.636 | 0.819 | 26,795 | 96 |
| 留出期：线内标准差 | 0.647 | 0.728 | 11,584 | 355 |
| 线内斜率（留出期对开发期） | 0.512 | 0.305 | 7,833 | 249 |
| 开发期夏普对运行顺序的斜率 | 1.895 | 1.571 | 16,929 | 98 |
| 有候选通过的线数 | 2 | 2 | 36,084 | 96 |

接受集参数 10/50/90 分位：pi0 0.64/0.78/0.88；m −0.79/−0.13/0.93；S 0.32/1.15/1.90；s_w 0.54/0.77/0.93；m_w −0.46/−0.29/−0.04；rho 0.56/0.70/0.84；p_f 0.06/0.20/0.58；a 0.18/0.88/1.64；A_L 0.07/0.39/1.00；d 0.58/0.75/0.94；kappa 0.13/0.50/0.84。

**对照第 8 节的预测**：S1–S3 为 0、S4 约 3%、S11 的 f < 0.05 成立；"S8 为 0 条线"错了（1 条）；"校准约九成把握"错了。关于 ΔU、ΔP 的预测没有检验。

**执行中的偏差**：拟合用了 10 个进程而不是脚本写的 6 个，之后因机器负载限为 2 个（比较没有运行，所以没有用到）。每个向量有自己的种子，进程数不影响任何数。拟合没有中断或重启，用时 3,251 秒。

**局限**：

- S8–S10 只重建了"分不开时取修订较少的"一条，照字面执行会选出开发期夏普低得多的早期版本（例如 0.39 对 2.57）。账本里 Agent 实际推荐了谁没有拿来核对；如果它们并不这样做，规则实际改变的决定会更少。
- 1 / 2 与 2 / 14 都是很小的计数。
- 规则是否管产品的块自助区间，本文取了最宽的解释；取窄的解释，S4–S10 都不会变，只剩 S11。
- 3 份 `naive` 都不是信号检验，账本里仍没有找到一次按独立观测算的信号检验。

**下一次的路**：障碍只剩校准的产出。新的预注册可以

1. 先用判断里 `recommended` 的对象核对 Agent 实际怎样在分不开的候选里取舍，用实际的做法代替字面的规则；
2. 不再从先验均匀抽样，改用[粗到细网格第二次尝试](euler-grid-rule-a-second-attempt-20261223.zh.md)那种序贯蒙特卡洛加移动（那里得到 552 个不同的接受向量），容差不变；若仍均匀抽样，按 0.24% 定预算，下限 100 需约 80,000 个向量；
3. 比较部分的脚本可以直接用，只在假账本上跑过。

将来会改变判断的数据：更多有两个以上全部门槛通过者的线（现在 1 条），以及 Agent 在账本里记下自己对资金费率一类序列的显著性检验（现在 0 次）。

处置：候选规则不加，#5352 这一行保持打开。原始输出在 `/tmp/neff-rule-a2/out/`（`sites.json`、`text_hits.json`、`views_read.json`、`measured.json`、`fit.npz`、`fit.json`）；临时目录会被清理，脚本全文在第 9 节之后和第一次的文档里。
