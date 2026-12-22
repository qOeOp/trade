# 有效独立观测数（tau_int 与 N_eff）：规则 A 第四次尝试预注册，两部分分开（2026-12-23）

状态：**已完成。（甲）信号检验 INCONCLUSIVE，（乙）配对区间 FAIL，都不采用（第 11 节）**。第 1–8 节与脚本在读取任何新的账本输入、以及任何正式模拟之前提交并推送，之后不改。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Effective independent observations"一行。[第一次](neff-rule-a-experiment-20261222.zh.md)（PR #5980）、[第二次](neff-rule-a-second-attempt-20261223.zh.md)（PR #6045）INCONCLUSIVE；[第三次](neff-rule-a-third-attempt-20261223.zh.md)（PR #6051）按规则 PASS 但输入站不住，未采用，另行独立审计。

所有者原话（2026-12-23）：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」。

通过规则、U、P、δ = 0.02 只以 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md) 为准。只做实验并记录，任何判决都不采用。

- **（甲）** Agent 自己做的信号检验里，标准误用 s·√(tau_int / N)。
- **（乙）** 产品的配对区间用同一标准误。

## 1. 已经看到过什么

- **接受率**：45 / 8,000；96 / 40,000；257 / 100,000。接受集的参数分位都看过。
- **两臂不同的决定**：开发期门槛 0 / 531，留出期门槛 0 / 412；与对照分得开 13 / 476；最小效应达到可检出差异 3 / 476。
- **第三次的判决**（两部分合在一起，f = 3/397）：总体 ΔU +0.00052 [+0.00025, +0.00078]，ΔP +0.00011 [+0.00005, +0.00016]，1,028,000 条线里 13,687 条不同；54 格都过规则 2，ΔU 下端最低 −0.0188。
- **第三次看到判决后加的只报告检查**（同样的向量与种子）：

| f | ΔU |
|---|---|
| 0 | −0.00087 [−0.00098, −0.00076] |
| 0.0019 | −0.00052 [−0.00066, −0.00038] |
| 0.0038 | −0.00006 [−0.00023, +0.00012] |
| 0.0076 | +0.00052 [+0.00025, +0.00078] |
| 0.0151 | +0.00184 [+0.00143, +0.00225] |

- f = 0 那一行就是（乙）单独的效果，但那时 O 类是随机取的。O 类也取最高者的只报告总体（近似（甲）单独，每位置免费试 20 个信号）：+0.00143 [+0.00117, +0.00169]。没有信号检验的 18 格里 12 格 ΔU 整体 < 0，6 格为 0。资金费率类 f = 1 的格子 ΔU 大多为正，最高约 +2.9；独立类 f = 1 约 0 到 +0.04。
- **推荐记录** 51 条：H 19、T 0、O 20、D 6、看不出 6。O 的夏普差中位 0.024，最大 0.398；D 的 6 个为 0.002–0.096。
- `review.md` 里可变动的推荐规则、`judgment_add` 的 `variants` 字段的含义。
- 本次模拟器只在假输入上跑过（第 6 节）；冒烟里（甲）的 f = 1 格子在 kappa 低时有明显为负的。看到后没有因此改格子、δ 或判定；为省时间把 kappa 与成本的设定各由 3 个减为 2 个端点。

**没看过**：`search_exposure` 记录的变体数、它们的时间、登记改动的信号类别的计数。

## 2. 输入从哪里来

原则：每个行为输入都来自事先写定的规则所量的记录；没有"拿不准的归到效应更大的一边"；记录里看不到的，在事先写定的范围内变动，判决须在整个范围内成立。

| 输入 | 来源 | 进入方式 |
|---|---|---|
| f，登记中 Agent 自己做朴素信号检验的占比 | 0 / 397 | 每个向量、每次抽样取自后验 Beta(0.5, 397.5)（Jeffreys 先验），均值 0.0013，95% 区间 0.000001–0.0063。它是每条登记的占比，所以不再乘"改规则的登记占 0.58" |
| 每个位置最多试几个信号 K | 未被取代的 `search_exposure` 正文里的 `Evaluated variants: K`，K ≥ 1，上限 60 | 按线做贝叶斯自助 |
| 每试一个信号的成本 | 记录到本线上一个事件的小时数 / K / 本线相邻登记的间隔中位；取按线重抽 2,000 次的中位数的 95% 区间 | **两个端点各为一个设定**；可用记录少于 20 条时取 0 与 1 |
| 都没通过时怎么办 | 记录里没有 | **三个设定**：回放最后一个；回放最好的一个；不回放，这一轮作废 |
| kappa，信号检验对真实开发期效应的忠实度 | 记录里没有（没有过信号检验）；校准也不约束它 | **两个设定** 0.1 与 0.9，即先验的 10% 与 90% 分位 |
| 信号的序列类别 F / P / I | 397 条登记中随机 100 条，两个没有背景、互不通气的子 Agent 各自归类；分歧各算一半；没有新信号的不计 | Dirichlet(计数 + 0.5) |
| 与最高者分不开时取哪个（O 类） | 第三次的 20 个场合的夏普差 | 按线做贝叶斯自助取一个差值，推荐分不开的集合里差值最接近它的（最高者的差值为 0）。**两个设定**：按绝对夏普差；按夏普差占该区间半宽的比例 |
| D 类取哪个 | 第三次的 6 个场合的夏普差 | 同上，在全部通过者里取；两臂相同 |
| 四类的概率 | 第三次按线加权的权重 | Dirichlet(权重 + 0.25)。T 类一次也没出现过，所以它的先验 0.25 与 0 **各为一个设定**（只用于乙） |

K 是 Agent 在回放之外比较过的变体数，不是信号检验次数；这是记录里最接近的东西。成本里含读上一轮结果的时间，会偏高。

## 3. 模型

第三次的模型不变，只改第 2 节的输入：试过的信号按成本扣掉本线的回放次数，用完即止；两臂从同一随机数出发。总体用第三次接受的 257 个向量，不重新拟合：校准只读"有没有候选通过"，在 f = 0.0076、每位置 20 次下得到，f 这样小，改动可忽略。

- （甲）两臂都用产品现在的区间；（乙）没有信号检验，两臂只有区间不同。
- 设定：（甲）kappa 2 × 都没通过 3 × 成本 2 = 12 个；（乙）差值口径 2 × T 先验 2 = 4 个。
- 总体：257 个向量 × 4 次输入抽样 × 4,000 条线 = 4,112,000 条。同一向量的 4 次是一个聚类。
- 格子：真实夏普 {0, 1, 2} × 衰减 {1.0, 0.6, 0.3} × 波动 {账本中位, 50%} = 18 格，每格 400 个向量 × 200 条线。（甲）的格子与前几次一样按"每次改规则都先做信号检验"的压力情形（占位置的 0.58）；这不是历史，是问"若 Agent 真这样做，规则会不会有害"。信号类别不再分格，用量出的混合。
- **种子 5352241**：总体 `[5352241, 3, i, k]`，格子 `[5352241, 10 + 格号, i]`，各设定共用。只此一条流，不追加。

## 4. 判决

两部分**各自**判，互不影响：

1. 每个设定按规则 A 判，规则与第三次第 6 节相同：总体 ΔU 区间整体 > 0，ΔP 估计 ≥ 0 且下端 ≥ −δ；每格 ΔU、ΔP 下端 ≥ −δ；总体上没有一条线不同时走例外条款；1–30 条不同判 INCONCLUSIVE；有不满足且该区间半宽 ≤ 0.014 为 FAIL，否则 INCONCLUSIVE。
2. **若在两个设定下总体 ΔU 的区间一个整体 > 0、一个整体 < 0：这一部分是 INCONCLUSIVE，不是 PASS。**
3. 否则，所有设定同为 PASS → **PASS**；同为 FAIL → **FAIL**；不一致 → **INCONCLUSIVE**。

## 5. 功效，事先回答

- 按第三次的数字推算，（甲）的总体 ΔU 至多约 +0.0004（f 的均值是第三次有效占比的约 3/10），（乙）在 O 类改按记录取之后远小于 0.0009。总体区间半宽预计约 0.0001，远小于 δ，对"差一个 δ"有充分功效。
- 直接用账本仍不够：第三次文档第 2 节，要 350–1,400 条线，有 14 条。
- （甲）的弱点不是样本量，是 0 / 397：账本里没有一次信号检验，所以 kappa 与"都没通过时怎么办"只能变动，不能量。只要它们的范围跨过零，更多模拟也解决不了；要的是记录下来的信号检验。

## 6. 检查（只用假输入）

- 每位置 20 次、无成本、总回放最后一个、H 类时与第三次的模型同分布：60 个均值差最大 |z| = 2.32。
- 没有信号检验时（甲）0 条不同；两臂区间相等时（乙）0 条不同；只许试 1 次且总回放时（甲）0 条不同。
- 新区间宽三倍时 H、D 类不变；T 类两种口径都变；O 类按比例口径变，按绝对口径 0 条不同。
- 回放数加成本不超过预算。

## 7. 预测（运行前写下）

- 变体数 K 的中位数在 3–12。成本每个信号 0.01–0.2 次回放。
- （甲）：kappa = 0.9 时总体 ΔU 为正；kappa = 0.1 且成本取上端、或"不回放"时约为零或负。最可能 INCONCLUSIVE（设定不一致或变号）。
- （乙）：总体 ΔU 为零或略负，没有设定为正。最可能 FAIL。

## 8. 执行与局限

- 顺序：推送本文 → 抽取时间（`extract4.sh`，在副本上只读）、两位读者归类 → `recorded4.py inputs` → 提交输入 → `neff4.py run`，至多 2 个工作进程，约 40 分钟处理器时间，机器忙时更久。不碰现行账本、归档目录、凭据。
- 0 / 397 只说明没有**写下来**的信号检验；没写的看不见。
- （乙）假设 Agent 选谁受区间影响。记录不能区分"看了区间再选"与"本来就选接近最高的"；若是后者，（乙）没有作用。
- （乙）只模拟推荐时的先后；与对照"分得开"的 13 / 476 影响的是写下的解释，不进模型。
- 收紧信号检验后变体计入 `trials_with_sweeps` 的变化不进模型。
- 其余同第三次第 9 节。

原始输出在 `/tmp/neff-rule-a4/out/`。`neff.py`、`neff2.py`、`sites.py`、`neff3.py` 全文在前三次的文档。

### 给两位读者的说明

```
每份文字是一次研究登记的正文（量化交易策略的一次改动）。假设写它的人想在回放之前，先离线检验这次改动所用的新信号对未来收益有没有预测力。只按正文判断这个信号的序列属于哪一类：
F：信号或它要预测的收益序列在时间上持续——资金费率、溢价、持仓量、波动水平、趋势或动量这类慢变量，或预测窗口互相重叠。
P：很多合约的日收益（或截面排名）合并在一起检验。
I：其他，各次观测大体独立（例如单次事件、开平仓细节的结果）。
X：这次改动没有新信号（只改仓位大小、参数常数、费用、执行、风控、合约名单，或只是诊断）。
F 与 P 都符合时，看检验的观测主要沿时间（F）还是沿合约（P）展开。拿不准时选正文最支持的一类，不要偏向任何一类。
```

SHA-256：

    e4baa079c370769c0237427d5d8cf88184beeae938f1f5cc6f6a439cec872731  extract4.sh
    49c269aac8cdf88e422cf1c9a0cb5895419cc5b3691dbafe0f882f80c1207a3d  recorded4.py
    d9df4cfa22a7f4fbb056d6dd760a29da0e79394e1cc94602835ccf6cd2c18fa6  neff4.py
    0a8213223c90c91d66212961cd08ab8ddb2f01a8271ad0b4f6b0a53d510a5e54  check4.py
    83d6404a5382a84b73d6e926ef8477c140d1b04a4c13116c0bec7a08df224891  neff.py
    69872daac28c739a44f8fb3b9a1f18e833742dd2352f23dee22bbe5be143c507  neff2.py
    219692ff7833cdc590530f3f3be96074d6b18531dcfa17f371da6c313635c887  sites.py
    55b73b41f9d3c0b28a101364787351a8000cfd9d2678edf063d35c93b3786812  neff3.py

### 脚本 extract4.sh

```sh
#!/bin/zsh
# Read-only SELECT. Usage: extract4.sh LEDGER_COPY GEN OUT_DIR
set -e
cd $1
dolt sql -r json -q "SELECT judgment_id, line_id, kind, created_at FROM judgment ORDER BY judgment_id" > $3/$2-judgment_times.json
```

### 脚本 recorded4.py

```python
"""Measured inputs of attempt 4. Run at the repository root:
  uv run --frozen python recorded4.py sample W   100 registrations for the two readers -> out/readers.json
  uv run --frozen python recorded4.py inputs W   (needs out/reader1.json, reader2.json: {"<n>": "F|P|I|X"}) -> out/inputs.json
variants: K of the first `Evaluated variants: K` in each search_exposure not superseded, K >= 1, at most 60, by line.
cost: for each of those, hours since the line's previous ledger event (judgment, registration, trial) / K / the line's
  median hours between consecutive registrations (not retries). Median over exposures; the ends of its 95% interval over
  2,000 resamples of lines, clipped to [0, 1], are the two settings. Fewer than 20 usable exposures: 0 and 1.
gaps: attempt 3's O and D occasions, by line; relative = gap / half width of the product's interval of the difference.
mix: readers' F, P, I counts; a disagreement counts half to each; X (no signal changed) is left out."""
import json, math, os, re, sys
from collections import defaultdict
import numpy as np
sys.path.insert(0, os.getcwd())
import neff, sites
from neff import GENS, ns, rows
VAR = re.compile(r'Evaluated variants:\W*(\d+)', re.I); Z = 1.959963984540054


def sample(W):
    pool = []
    for g in GENS:
        body = {b['registration_id']: b['body'] for b in rows(W, g, 'bodies')}
        pool += [(g, r['registration_id'], body[r['registration_id']]) for r in rows(W, g, 'registrations') if r['control_trial_id'] is not None and r['retry_of'] is None]
    at = np.random.default_rng([5352241, 9]).permutation(len(pool))[:100]
    json.dump({str(k): pool[i][2] for k, i in enumerate(at)}, open(f'{W}/out/readers.json', 'w'), indent=1, ensure_ascii=False)
    print(len(pool), 'registrations; sampled', [(k, *pool[i][:2]) for k, i in enumerate(at)][:3], '...')


def exposures(W):
    out, missing = [], 0
    for g in GENS:
        at = {j['judgment_id']: (j['line_id'], ns(j['created_at'])) for j in rows(W, g, 'judgment_times')}
        regs = [r for r in rows(W, g, 'registrations')]; ev = defaultdict(list); gaps = defaultdict(list)
        [ev[l].append(t) for l, t in at.values()]; [ev[r['line_id']].append(ns(r['created_at'])) for r in regs]; [ev[t['line_id']].append(ns(t['created_at'])) for t in rows(W, g, 'trials')]
        for l in {r['line_id'] for r in regs}:
            t = sorted(ns(r['created_at']) for r in regs if r['line_id'] == l and r['retry_of'] is None); gaps[l] = np.diff(t) / 3.6e12
        js = rows(W, g, 'judgments'); dead = {j['supersedes'] for j in js}
        for j in js:
            if j['kind'] != 'search_exposure' or j['judgment_id'] in dead:
                continue
            k = VAR.search(j['body'])
            if not k:
                missing += 1; continue
            l, t = at[j['judgment_id']]; before = [x for x in ev[l] if x < t]
            unit = float(np.median(gaps[l])) if len(gaps[l]) >= 2 else None
            K = int(k.group(1)); out.append(dict(line=f'{g}-{l}', K=K, hours=(t - max(before)) / 3.6e12 if before else None, unit=unit))
    return out, missing


def gaps(W):
    o_abs, o_rel, d_abs = defaultdict(list), defaultdict(list), defaultdict(list)
    occ = [x for x in json.load(open('/tmp/neff-rule-a3/out/recorded.json'))['occasions'] if x['kind'] in 'OD']
    for x in occ:
        (o_abs if x['kind'] == 'O' else d_abs)[f"{x['gen']}-{x['line']}"].append(x['sharpe_highest'] - x['sharpe_recommended'])
    for x in (y for y in occ if y['kind'] == 'O'):
        g, l = x['gen'], x['line']; rec = {r['judgment_id']: r for r in rows(W, g, 'recommendations')}[x['judgment']]
        ts = [t for t in rows(W, g, 'trials') if t['line_id'] == l and t['purpose'] == 'research' and t['status'] == 'passed' and ns(t['created_at']) < ns(rec['created_at'])]
        ids = {t['trial_id'] for t in ts}; ret = defaultdict(dict)
        for r in rows(W, g, 'returns'):
            if r['trial_id'] in ids:
                ret[r['trial_id']][int(r['ts_event_ns'])] = float(r['native_return'])
        run = {}
        for t in ts:
            a, b = ns(t['trade_start']), ns(t['trade_end']); d = {k: v for k, v in sorted(ret[t['trial_id']].items()) if a <= k < b}
            y = np.array(list(d.values()))
            if len(y) and y.std() > 0 and t['source_sha256'] not in run:
                run[t['source_sha256']] = (list(d), y)
        r = run[rec['recommended']]; pool = [v[1] for v in run.values() if v[0] == r[0]]
        b = max(pool, key=lambda y: y.mean() / y.std(ddof=1)); e = b / b.std(ddof=1) - r[1] / r[1].std(ddof=1)
        c = sites.compare(b, r[1], sites.DEFAULT, 1); half = Z * (c['m_prod'] if c else 1) * e.std(ddof=1) / math.sqrt(len(e))
        assert abs(e.mean() * math.sqrt(365) - (x['sharpe_highest'] - x['sharpe_recommended'])) < 2e-3
        o_rel[f'{g}-{l}'].append(float(e.mean() / half))
    return [list(map(list, z.values())) for z in (o_abs, o_rel, d_abs)]


def inputs(W):
    ex, missing = exposures(W); by = defaultdict(list); cost = defaultdict(list)
    for x in ex:
        if x['K'] >= 1:
            by[x['line']].append(min(x['K'], 60))
            if x['hours'] is not None and x['unit']:
                cost[x['line']].append(x['hours'] / x['K'] / x['unit'])
    c = list(cost.values()); rng = np.random.default_rng([5352241, 8]); n = sum(map(len, c))
    if n >= 20:
        m = [np.median(np.concatenate([c[i] for i in rng.integers(0, len(c), len(c))])) for _ in range(2000)]
        ends = np.clip(np.quantile(m, [.025, .975]), 0, 1).tolist()
    else:
        ends = [0.0, 1.0]
    a, b = (json.load(open(f'{W}/out/reader{i}.json')) for i in (1, 2)); mix = [sum((r[k] == s) / 2 for r in (a, b) for k in a) for s in 'FPI']
    o_abs, o_rel, d_abs = gaps(W)
    out = dict(signal_tests=[0, 397], variants=list(by.values()), cost=ends, mix=mix, line_weight=json.load(open(f'{W}/out/policy.json'))['line_weight'],
               gap_o_absolute=o_abs, gap_o_relative=o_rel, gap_d=d_abs)
    json.dump(out, open(f'{W}/out/inputs.json', 'w'), indent=1)
    k = np.concatenate(out['variants'])
    print('exposures', len(ex), 'without a count', missing, 'K = 0:', sum(x['K'] == 0 for x in ex), 'over 60:', sum(x['K'] > 60 for x in ex), '; K >= 1 quantiles', np.quantile(k, [0, .25, .5, .75, .9, 1]), 'lines', len(by))
    print('cost per signal in runs: usable', n, 'median', round(float(np.median(np.concatenate(c))), 4) if n else None, 'settings', ends)
    print('readers agree', sum(a[k] == b[k] for k in a), 'of', len(a), 'mix F P I', mix, 'X', sum((r[k] == 'X') / 2 for r in (a, b) for k in a))
    print('gaps O', o_abs, 'relative', [[round(v, 3) for v in z] for z in o_rel], 'D', d_abs)


if __name__ == '__main__':
    dict(sample=sample, inputs=inputs)[sys.argv[1]](sys.argv[2])
```

### 脚本 neff4.py

```python
"""Fourth attempt: the two parts of the tau_int rule apart, on attempt 3's accepted vectors with fresh seeds.
  part a: tau_int in the Agent's own signal tests; both arms keep the product's intervals
  part b: tau_int in the product's paired intervals; no signal tests
Usage: python neff4.py run W [--smoke]   (needs out/measured.json bank.npz fit.npz inputs.json) -> out/run4.json, verdicts"""
import itertools, json, math, sys, time, warnings
from collections import defaultdict
from multiprocessing import Pool
import numpy as np
import neff
from neff import CRIT, DELTA, NAMES, OBS_D, PANEL, RULE_SHARE, TAU_GRID, TAU_LOGSD, TAU_MED, interval, score, sr0_factor

SEED, WORKERS, SMOKE = 5352241, 2, '--smoke' in sys.argv
DRAWS, POP_LINES, CELL_VEC, CELL_LINES = (4, 4000, 400, 200) if not SMOKE else (1, 200, 4, 50)
Z = 1.959963984540054
H, T, O, D_ = range(4)
warnings.filterwarnings('ignore', r'Degrees of freedom|invalid value')
MID = np.sqrt(TAU_GRID[1:] * TAU_GRID[:-1])            # the nearest grid point in logs
KAPPA, FALLBACK = (0.1, 0.9), ('last', 'best', 'none')


def settings(inp):
    a = [dict(part='a', kappa=k, fallback=f, cost=c, gap='absolute', t_prior=0.25) for k, f, c in itertools.product(KAPPA, FALLBACK, inp['cost'])]
    return a + [dict(part='b', gap=g, t_prior=t) for g, t in itertools.product(('absolute', 'relative'), (0.25, 0.0))]


def boot(rng, by_line, size):
    """Draws from the lines' recorded values under one Bayesian-bootstrap weight per line (Dirichlet 1), equal within a line."""
    w = rng.dirichlet(np.ones(len(by_line))); x = np.concatenate([np.asarray(v, float) for v in by_line])
    p = np.concatenate([np.full(len(v), a / len(v)) for v, a in zip(by_line, w)])
    return rng.choice(x, size=size, p=p / p.sum())


def recommend(dev, pas, par, depth, rho, half, cls, want_o, want_d, gap):
    """Per line, by its class. H: the passer with the highest development Sharpe b. T: the fewest revisions among b and those
    undistinguished from it. O: of those, the one whose Sharpe gap to b (absolute, or as a share of its interval's half
    width) is nearest the recorded one; b counts with gap 0. D_: of all passers, the nearest to a recorded D gap."""
    n, R = dev.shape; k = pas.sum(1); b = np.where(pas, dev, -np.inf).argmax(1); out = np.where(k > 0, b, -1)
    near = lambda i, g, ok, want: np.where(ok, np.abs(g - want[i][:, None]), np.inf).argmin(1)
    i = np.flatnonzero((k > 1) & (cls == D_))
    if len(i):
        out[i] = near(i, dev[i, b[i]][:, None] - np.where(pas[i], dev[i], 0), pas[i], want_d)
    i = np.flatnonzero((k > 1) & ((cls == T) | (cls == O)))
    if not len(i):
        return out
    P = par[i]; path = np.zeros((len(i), R, R), np.int16); at = np.arange(len(i))
    for s in range(1, R):
        path[:, s, :s] = path[at, P[:, s], :s] + 1
        path[:, :s, s] = path[:, s, :s]
    limit = Z * half[i] * math.sqrt(365 / OBS_D) * np.sqrt(2 * (1 - rho ** path[at, b[i]]))
    g = dev[i, b[i]][:, None] - np.where(pas[i], dev[i], 0); und = pas[i] & (g <= limit); und[at, b[i]] = True
    if gap == 'relative':
        g = g / np.maximum(limit, 1e-9); g[at, b[i]] = 0
    tie = np.where(und, depth[i] * 1e3 - dev[i], np.inf).argmin(1)
    out[i] = np.where(cls[i] == T, tie, near(i, g, und, want_o))
    return out


_c = {}
def factor(n, prior):
    for r in np.unique(n):
        if r not in _c:
            _c[r] = float(sr0_factor(r + prior))
    return np.array([_c[r] for r in n])


def simulate(rng, v, runs, M, bk, share, arms, inp, st, edge=None, sigma=None):
    """neff3.simulate with: `share` of the slots screened by a signal test; at most K signals tried there, K a recorded
    variant count; if none passes, the last or the best one is replayed, or nothing is and the round is spent; every
    signal tried costs st['cost'] of a run out of the line's budget. arms: (test, interval column) pairs."""
    p = dict(zip(NAMES, v)); n, R = len(runs), int(runs.max()); sigma = M['vol'] if sigma is None else sigma
    if 'kappa' in st:
        p['kappa'] = st['kappa']
    noise = rng.random(n) < p['pi0'] if edge is None else np.full(n, edge == 0)
    base = p['m'] + p['S'] * rng.standard_normal(n) if edge is None else np.full(n, float(edge))
    base = np.where(noise, 0.0, base); F = p['A_L'] * rng.random(n)
    def change(shape, quiet):
        return ((p['m_w'] + p['s_w'] * rng.standard_normal(shape)) * ~quiet, rng.standard_normal(shape), p['a'] * (rng.random(shape) < p['p_f']))
    w, eps, fit = change((n, R), noise[:, None])
    screened = rng.random((n, R)) < share; screened[:, 0] = False
    eta_h, eta_v = rng.standard_normal((n, R)), rng.standard_normal((n, R, M['veto_years']))
    q = math.sqrt(1 - p['rho'] ** 2); se_d, se_h = math.sqrt(365 / OBS_D), math.sqrt(365 / 730)
    mult = M['pairs_array'][rng.integers(0, len(M['pairs_array']), (n, R))]; root_t = np.sqrt(mult[:, :, 2])
    e0, h0, v0 = rng.standard_normal(n), rng.standard_normal(n), rng.standard_normal((n, M['veto_years']))
    a = np.array(inp['line_weight']) + 0.25; a[T] = inp['line_weight'][T] + st['t_prior']; prob = np.zeros(4); prob[a > 0] = rng.dirichlet(a[a > 0])
    policy = rng.choice(4, size=n, p=prob)
    want_o, want_d = boot(rng, inp['gap_o_' + st['gap']], n), boot(rng, inp['gap_d'], n)
    slot = np.nonzero(screened); m = len(slot[0])
    if m:
        K = boot(rng, inp['variants'], m).astype(int); shape = (m, int(K.max())); ok_k = np.arange(shape[1]) < K[:, None]
        mix = rng.dirichlet(np.array(inp['mix']) + 0.5)
        ws, es, fs = change(shape, noise[slot[0]][:, None]); cl = np.searchsorted(np.cumsum(mix)[:2], rng.random(shape))
        tau = np.exp(math.log(TAU_MED) + TAU_LOGSD * rng.standard_normal(shape))
        ti = np.where(cl == 0, np.searchsorted(MID, tau), 0)
        j = rng.integers(0, bk['z'].shape[1], shape); xi, tau_hat = bk['z'][ti, j], bk['tau_hat'][ti, j]
        D = np.where(cl == 1, PANEL, TAU_GRID[ti]); Dhat = np.where(cl == 1, PANEL, 1.0) * tau_hat
        z = p['kappa'] * ((ws + fs) / (se_d * q) + es) + math.sqrt(1 - p['kappa'] ** 2) * xi
        t = {'naive': z * np.sqrt(D), 'neff': z * np.sqrt(D / Dhat)}
    rows = np.arange(n); out, held, last = [], None, None
    for test, col in arms:
        if held is None or (m and test != last):
            W_, E_, A_, pick, tries, sent = w.copy(), eps.copy(), fit.copy(), np.zeros((n, R), int), np.zeros((n, R)), np.ones((n, R), bool)
            if m:
                ok = (t[test] > CRIT) & ok_k; some = ok.any(1); r = np.arange(m)
                other = np.where(ok_k, t[test], -np.inf).argmax(1) if st['fallback'] == 'best' else K - 1
                c = np.where(some, ok.argmax(1), other)
                W_[slot], E_[slot], A_[slot], pick[slot], tries[slot] = ws[r, c], es[r, c], fs[r, c], c, np.where(some, c + 1, K)
                if st['fallback'] == 'none':
                    sent[slot] = some
            E_ *= root_t; live = np.cumsum(1 + st.get('cost', 0) * tries, axis=1) <= runs[:, None] + 1e-9; sent &= live; tries = tries * live
            theta = base.copy(); e, h, vv = e0, h0, v0; dev, ho, true = (np.empty((n, R)) for _ in range(3)); vet = np.empty((n, R), bool)
            par, depth = np.zeros((n, R), int), np.zeros((n, R), int); cur = np.zeros(n, int); best = np.full(n, -np.inf)
            for s in range(R):
                th = theta + W_[:, s] if s else theta
                en = p['rho'] * e + q * E_[:, s]; hn = p['rho'] * h + q * eta_h[:, s] * root_t[:, s]; vn = p['rho'] * vv + q * eta_v[:, s] * root_t[:, s, None]
                if s:
                    par[:, s] = cur; depth[:, s] = depth[rows, cur] + 1
                dev[:, s] = th + F + A_[:, s] + se_d * en; true[:, s] = p['d'] * th; ho[:, s] = true[:, s] + se_h * hn
                vet[:, s] = (true[:, s, None] + vn >= sigma / 2).all(1)
                up = (dev[:, s] > best) & sent[:, s]
                best = np.where(up, dev[:, s], best); cur = np.where(up, s, cur); theta = np.where(up, th, theta)
                e = np.where(up, en, e); h = np.where(up, hn, h); vv = np.where(up[:, None], vn, vv)
            var = lambda x: np.nanvar(np.where(sent, x, np.nan), axis=1, ddof=1)
            pas = (dev >= (np.sqrt(var(dev)) * M['f_dev'])[:, None]) & vet & sent
            pas &= ho >= (np.sqrt(var(ho)) * factor(sent.sum(1), M['prior']))[:, None]
            held, last = (pick, dev, ho, true, pas, par, depth, sent, tries), test
        pick, dev, ho, true, pas, par, depth, sent, tries = held
        b = recommend(dev, pas, par, depth, p['rho'], mult[:, :, col], policy, want_o, want_d, st['gap']); rec = b >= 0
        out.append(dict(rec=rec, pick=b, src=pick[rows, b], true=np.where(rec, true[rows, b], np.nan), noise=noise, dev=dev, ho=ho,
                        tried=tries.sum(1), live=sent))
    return out


def load(W):
    global INP, ST, ACC
    neff.load(W); neff.MEAS['pairs_array'] = np.asarray(neff.MEAS['pairs']); INP = json.load(open(f'{W}/out/inputs.json')); ST = settings(INP)
    z = np.load(f'{W}/out/fit.npz'); ACC = z['vec'][z['acc']]


def one(job):
    """Population: f from its posterior, Beta(0.5 + tests seen, 0.5 + registrations - tests seen), once per vector and draw."""
    si, key, vi, vec, n, edge, decay, sigma, seed = job; st = ST[si]; rng = np.random.default_rng(seed); v = ACC[vec].copy()
    if decay is not None:
        v[NAMES.index('d')] = decay
    hit, of = INP['signal_tests']; f = rng.beta(0.5 + hit, 0.5 + of - hit)
    share = 0.0 if st['part'] == 'b' else f if edge is None else RULE_SHARE
    arms = [('naive', 0), ('neff', 0)] if st['part'] == 'a' else [('naive', 0), ('naive', 1)]
    x, y = simulate(rng, v, np.resize(np.array(neff.MEAS['runs']), n), neff.MEAS, neff.BANK, share, arms, INP, st, edge, sigma)
    diff = (x['rec'] != y['rec']) | (x['rec'] & y['rec'] & ((x['pick'] != y['pick']) | (x['true'] != y['true']) | (x['src'] != y['src'])))
    a, b = score(x), score(y)
    return si, key, vi, int(diff.sum()), n, {k: (float(a[k].mean()), float(b[k].mean())) for k in a}


def judge(table):
    """Rule A for one setting, as in attempts 2 and 3."""
    pop = table['population']; cells = {k: t for k, t in table.items() if k != 'population'}; unmet = []
    fine = lambda t: t['dP'][0] >= 0 and t['dP'][1] >= -DELTA
    powered = lambda x: x[2] - x[0] <= DELTA * 1.96 / 2.80
    if pop['different'] == 0:
        unmet += [('rule 1 P', k, powered(t['dP'])) for k, t in cells.items() if not fine(t)]
        differ = [t for t in cells.values() if t['different']]
        if not any(t['dU'][1] > 0 for t in differ):
            unmet.append(('rule 1 U in some cell', 'cells', all(powered(t['dU']) for t in differ)))
    elif pop['different'] <= 30:
        unmet.append(('30 or fewer differing lines', 'population', False))
    else:
        unmet += [('rule 1 U', 'population', powered(pop['dU']))] if pop['dU'][1] <= 0 else []
        unmet += [('rule 1 P', 'population', powered(pop['dP']))] if not fine(pop) else []
    unmet += [('rule 2 ' + d, k, powered(t[d])) for k, t in cells.items() for d in ('dU', 'dP') if t[d][1] < -DELTA]
    return ('PASS' if not unmet else 'FAIL' if any(u[2] for u in unmet) else 'INCONCLUSIVE'), unmet


def part_verdict(res):
    """A sign flip of the population's dU between settings: INCONCLUSIVE. Otherwise the verdict every setting shares, or INCONCLUSIVE."""
    up = any(r['table']['population']['dU'][1] > 0 for r in res); down = any(r['table']['population']['dU'][2] < 0 for r in res)
    v = {r['verdict'] for r in res}
    return 'INCONCLUSIVE (the sign flips between settings)' if up and down else v.pop() if len(v) == 1 else 'INCONCLUSIVE (the settings disagree)'


def run(W):
    load(W); jobs, t0 = [], time.time(); pick = np.random.default_rng([SEED, 2]).integers(0, len(ACC), CELL_VEC)
    for si, st in enumerate(ST):                    # the same seeds in every setting
        jobs += [(si, 'population', i, i, POP_LINES, None, None, None, [SEED, 3, i, k]) for i in range(len(ACC) if not SMOKE else 4) for k in range(DRAWS)]
        for c, (edge, decay, sg) in enumerate(itertools.product((0, 1.0, 2.0), (1.0, 0.6, 0.3), (neff.MEAS['vol'], 0.5))):
            jobs += [(si, f'edge={edge} decay={decay} vol={sg:.2f}', i, a, CELL_LINES, edge, decay, sg, [SEED, 10 + c, i]) for i, a in enumerate(pick)]
    by = defaultdict(list)
    with Pool(WORKERS, initializer=load, initargs=(W,)) as pool:
        for k, r in enumerate(pool.imap_unordered(one, jobs, chunksize=16), 1):
            by[r[0], r[1]].append(r)
            if k % 10000 == 0:
                print(k, len(jobs), round(time.time() - t0), 's', flush=True)
    out = []
    for si, st in enumerate(ST):
        table = {}
        for (s, key), rs in sorted((x for x in by.items() if x[0][0] == si), key=lambda x: x[0][1]):
            g = defaultdict(list); [g[r[2]].append(r) for r in rs]; rs = sorted(rs, key=lambda r: r[2])      # draws of one vector are one cluster
            d = lambda x: interval([np.mean([r[5][x][1] - r[5][x][0] for r in g[i]]) for i in sorted(g)])
            table[key] = dict(vectors=len(g), lines=sum(r[4] for r in rs), different=sum(r[3] for r in rs), dU=d('U'), dP=d('P'),
                              **{x: [float(np.mean([r[5][x][a] for r in rs])) for a in (0, 1)] for x in ('U', 'P', 'rec', 'noise_rec', 'nonpos', 'tried')})
        verdict, unmet = judge(table); out.append(dict(setting=st, verdict=verdict, unmet=unmet, table=table))
    parts = {p: part_verdict([r for r in out if r['setting']['part'] == p]) for p in 'ab'}
    json.dump(dict(parts=parts, settings=out), open(f'{W}/out/run4.json', 'w'), indent=1); print(parts, round(time.time() - t0), 's')
    for r in out:
        t = r['table']['population']; c = [x for k, x in r['table'].items() if k != 'population']
        print({k: (round(x, 4) if isinstance(x, float) else x) for k, x in r['setting'].items()}, r['verdict'], 'differ', t['different'], '/', t['lines'], 'dU', np.round(t['dU'], 6), 'dP', np.round(t['dP'], 6),
              'cells: lowest dU, dP ends', round(min(x['dU'][1] for x in c), 4), round(min(x['dP'][1] for x in c), 4), 'unmet', len(r['unmet']))


if __name__ == '__main__':
    dict(run=run)[sys.argv[1]](sys.argv[2])
```

### 脚本 check4.py

```python
"""Before any new ledger input, on made-up inputs: check4.py W"""
import json, sys, numpy as np
import neff, neff3, neff4
W = sys.argv[1]; neff4.load(W); M, B, I = neff.MEAS, neff.BANK, neff4.INP; M.update(policy_acts=False, policy_fixed=[1., 0, 0, 0])
runs = np.resize([44, 37, 28, 15], 6000); worst = 0
base = dict(part='a', kappa=.5, fallback='last', cost=0., gap='absolute', t_prior=0.)
fixed = dict(I, variants=[[20]], mix=[1e9, 1, 1], line_weight=[1e9, 0, 0, 0])
for s in range(6):                                                     # 20 tries, no cost, last replayed, class H: attempt 3's model
    v = neff.LOW + (neff.HIGH - neff.LOW) * np.random.default_rng(s).random(11); v[0], v[-1] = .3, .5
    a = neff3.simulate(np.random.default_rng([1, s]), v, runs, M, B, .5, [1, 0, 0])
    b = neff4.simulate(np.random.default_rng([2, s]), v, runs, M, B, .5 * neff.RULE_SHARE, [('naive', 0), ('neff', 0)], fixed, base)
    for k, arm in enumerate(('naive', 'neff')):
        for g in (lambda o: np.where(o['live'], o['dev'], 0).sum(1) / o['live'].sum(1), lambda o: np.where(o['live'], o['ho'], 0).sum(1) / o['live'].sum(1),
                  lambda o: o['rec'] * 1.0, lambda o: np.nan_to_num(o['true']), lambda o: np.where(o['live'], o['dev'], -9).max(1)):
            x, y = g(a[arm]), g(b[k]); worst = max(worst, abs(x.mean() - y.mean()) / max(1e-9, np.sqrt(x.var() / len(x) + y.var() / len(y))))
print('60 means, neff3 against neff4: largest |z|', round(worst, 2))
v = (neff.LOW + neff.HIGH) / 2; v[0] = .2
def arms(share, ar, inp=I, pairs=None, **st):
    m = dict(M); m['pairs_array'] = np.array(pairs) if pairs else M['pairs_array']
    return neff4.simulate(np.random.default_rng(3), v, runs, m, B, share, ar, inp, dict(base, **st))
diff = lambda o: int(((o[0]['pick'] != o[1]['pick']) | (o[0]['src'] != o[1]['src'])).sum())
A, P = [('naive', 0), ('neff', 0)], [('naive', 0), ('naive', 1)]; one = lambda k: dict(I, line_weight=(np.eye(4)[k] * 1e9).tolist())
print('no signal tests, part a differs on', diff(arms(0., A)), '; equal intervals, part b', diff(arms(0., P, pairs=[[1.1, 1.1, 1]])))
for gap in ('absolute', 'relative'):
    print('three times wider intervals,', gap, ': lines differing by class H T O D', [diff(arms(0., P, one(k), [[1., 3., 1.]], gap=gap)) for k in range(4)])
for fb in neff4.FALLBACK:
    for c in (0., .1, 1.):
        o = arms(.3, A, fallback=fb, cost=c); print(fb, c, 'replays', [round(float(x['live'].sum(1).mean()), 2) for x in o], 'tries', [round(float(x['tried'].mean()), 2) for x in o])
print('one try and replay anyway: differs on', diff(arms(.3, A, dict(I, variants=[[1]]))), '; budget never exceeded', all((x['live'].sum(1) + .5 * x['tried'] <= runs + 1e-6).all() for x in arms(.3, A, cost=.5)))
```

## 9. 量到的输入（模拟前提交）

`recorded4.py` 与预注册一致，没有改动。

- **变体数**：107 条未被取代的 `search_exposure` 都写了变体数，其中 85 条是 0。K ≥ 1 的只有 22 条，来自 5 条线，中位 1，90% 分位 4.9，最大 21。记录里很少在回放之外比较多个变体，远不是前三次假设的每位置 20 次。**第 7 节预测的中位 3–12 是错的。**
- **成本**：22 条可用，每个信号的中位是 0.16 次回放，两个设定为 0.0016 与 0.199。
- **信号类别**：两位读者 100 条里 96 条一致。F 14.5，P 10，I 7.5，没有新信号 68。
- **O 类的差占区间半宽的比例**：0.03–0.70。
- K 中位为 1 时，"总回放"的两个设定里两臂在大多数位置上没有区别，（甲）的作用比第 5 节推算的更小。

## 10. 推送预注册后收到的审计意见（模拟前写下）

第三次的独立审计把那次 PASS 降为 INCONCLUSIVE，并提出三条。预注册已推送（09350fde4），判决规则不改：

1. **格子的区间该按不同的向量聚类**（400 次是从 257 个里有放回抽的）。`neff4.py` 有同样的缺陷，**没能纳入判决**；另报按不同向量聚类的读数和它会得出的判决。总体不受影响，每个向量只用一次。
2. **重试不能免费，并报告每次回放的 U**。重试成本已在预注册的判决里。每 100 次回放的 U **没能纳入判决**，另行报告。
3. **判决须在 kappa 的接受范围内成立**。已在预注册里：两个设定 0.1 与 0.9 覆盖接受集的 10%–90%（0.12–0.90），变号即 INCONCLUSIVE。

第 1、2 条由 `raw4.py` 报告：它原样运行 `neff4.run`，另存每个任务的结果；假输入上两者的输出文件逐字节相同。

步骤顺序：预注册推送 → 抽取与读者归类 → 本节提交并推送 → 开始模拟。

### 脚本 raw4.py（3df45a6d480ba70f2ecea832719d5036f146f0602d8431acd59d9301ace4cd72）

```python
"""neff4.run unchanged, with every job's result kept, plus report-only readings asked for after the preregistration:
cells clustered on the distinct parameter vector, and U per 100 replays used. Usage: raw4.py W [--smoke]"""
import glob, json, os, sys
from collections import defaultdict
import numpy as np
import neff, neff4
W = sys.argv[1]; plain, score_, load_ = neff4.one, neff4.score, neff4.load


def score(o):
    return dict(score_(o), runs=o['live'].sum(1).astype(float))


def one(job):
    r = plain(job)
    with open(f'{W}/out/raw-{os.getpid()}.jsonl', 'a') as fh:
        fh.write(json.dumps([r[0], r[1], int(job[3]), r[2], r[3], r[4], r[5]]) + '\n')
    return r


def load(w):
    neff4.score = score; load_(w)


def report():
    by = defaultdict(lambda: defaultdict(list))
    for f in glob.glob(f'{W}/out/raw-*.jsonl'):
        for s in open(f):
            si, key, vec, _, diff, _, x = json.loads(s); by[si, key][vec].append((x, diff))
    neff4.load(W); out = []
    for si, st in enumerate(neff4.ST):
        table = {}
        for key in sorted(k for s, k in by if s == si):
            g = by[si, key].values(); every = [x for v in g for x, _ in v]
            def ratio(x, weight):                          # mean over all jobs, standard error clustered on the vector
                n = sum(map(len, weight)); m = sum(map(sum, x)) / n; e = np.array([sum(a) - m * len(a) for a in x])
                h = 1.96 * np.sqrt(len(e) / (len(e) - 1) * (e ** 2).sum()) / n; return [float(m), float(m - h), float(m + h)]
            d = lambda k: ratio([[x[k][1] - x[k][0] for x, _ in v] for v in g], [v for v in g])
            m = lambda k, a: float(np.mean([x[k][a] for x in every]))
            per = [100 * m('U', a) / m('runs', a) for a in (0, 1)]
            jack = []                                      # U per 100 replays: jackknife over vectors
            U = np.array([[sum(x['U'][a] for x, _ in v) for a in (0, 1)] for v in g]); R = np.array([[sum(x['runs'][a] for x, _ in v) for a in (0, 1)] for v in g])
            j = 100 * (U.sum(0) - U) / (R.sum(0) - R); j = j[:, 1] - j[:, 0]; h = 1.96 * np.sqrt((len(j) - 1) / len(j) * ((j - j.mean()) ** 2).sum())
            table[key] = dict(vectors=len(g), different=sum(y for v in g for _, y in v), dU=d('U'), dP=d('P'), runs=[m('runs', 0), m('runs', 1)], U_per_100=per, dU_per_100=[float(per[1] - per[0] + s * h) for s in (0, -1, 1)])
        v, unmet = neff4.judge(table); out.append(dict(setting=st, verdict=v, unmet=unmet, table=table))
        p = table['population']; print(st, v, 'runs', np.round(p['runs'], 3), 'U/100 runs', np.round(p['U_per_100'], 5), 'difference', np.round(p['dU_per_100'], 6), 'lowest cell dU', round(min(t['dU'][1] for k, t in table.items() if k != 'population'), 4))
    parts = {p: neff4.part_verdict([r for r in out if r['setting']['part'] == p]) for p in 'ab'}
    json.dump(dict(parts=parts, settings=out), open(f'{W}/out/report4.json', 'w'), indent=1); print('report only, clustered on the vector:', parts)


if __name__ == '__main__':
    neff4.one, neff4.load = one, load
    neff4.run(W); report()
```

## 11. 结果

**（甲）tau_int 用于 Agent 自己的信号检验：INCONCLUSIVE，总体 ΔU 在设定之间变号。**
**（乙）tau_int 用于产品的配对区间：FAIL，四个设定全部 FAIL。**

都不采用。规则、阈值、判决脚本没有改。每个设定的总体 4,112,000 条线（257 个向量），18 格各 80,000 条线。

### （甲）

| kappa | 都没通过时 | 成本 | 不同的线 | 总体 ΔU | 总体 ΔP | 格子 ΔU 下端最低（预注册 / 按不同向量聚类） | 每 100 次回放的 ΔU（只报告） | 设定判决 |
|---|---|---|---|---|---|---|---|---|
| 0.1 | 回放最后一个 | 0.0016 | 6,653 | -0.00002 [-0.00006, +0.00002] | -0.00001 [-0.00002, -0.00000] | -0.0127 / -0.0288 | -0.00005 [-0.00016, +0.00005] | FAIL |
| 0.1 | 回放最后一个 | 0.1994 | 7,937 | -0.00022 [-0.00027, -0.00017] | -0.00004 [-0.00005, -0.00003] | -0.6350 / -0.6545 | -0.00012 [-0.00023, -0.00001] | FAIL |
| 0.1 | 回放最好的 | 0.0016 | 4,916 | +0.00007 [+0.00004, +0.00011] | +0.00000 [-0.00001, +0.00001] | -0.0019 / -0.0019 | +0.00018 [+0.00009, +0.00027] | PASS |
| 0.1 | 回放最好的 | 0.1994 | 6,286 | -0.00013 [-0.00017, -0.00008] | -0.00003 [-0.00004, -0.00001] | -0.4468 / -0.4619 | +0.00010 [-0.00001, +0.00021] | FAIL |
| 0.1 | 不回放 | 0.0016 | 7,802 | -0.00023 [-0.00028, -0.00019] | -0.00003 [-0.00005, -0.00002] | -0.9901 / -1.0313 | -0.00013 [-0.00023, -0.00004] | FAIL |
| 0.1 | 不回放 | 0.1994 | 9,181 | -0.00043 [-0.00050, -0.00037] | -0.00006 [-0.00008, -0.00005] | -1.2837 / -1.3262 | -0.00022 [-0.00035, -0.00009] | FAIL |
| 0.9 | 回放最后一个 | 0.0016 | 5,842 | +0.00022 [+0.00018, +0.00026] | +0.00003 [+0.00002, +0.00004] | -0.0010 / -0.0010 | +0.00054 [+0.00044, +0.00065] | PASS |
| 0.9 | 回放最后一个 | 0.1994 | 6,229 | +0.00017 [+0.00013, +0.00021] | +0.00002 [+0.00001, +0.00003] | +0.0026 / +0.0026 | +0.00062 [+0.00050, +0.00074] | PASS |
| 0.9 | 回放最好的 | 0.0016 | 4,837 | +0.00027 [+0.00022, +0.00031] | +0.00003 [+0.00002, +0.00004] | -0.0013 / -0.0012 | +0.00066 [+0.00054, +0.00077] | PASS |
| 0.9 | 回放最好的 | 0.1994 | 5,245 | +0.00022 [+0.00017, +0.00026] | +0.00002 [+0.00001, +0.00004] | +0.0016 / +0.0015 | +0.00073 [+0.00060, +0.00086] | PASS |
| 0.9 | 不回放 | 0.0016 | 7,587 | +0.00018 [+0.00013, +0.00022] | +0.00002 [+0.00001, +0.00003] | +0.0052 / +0.0052 | +0.00074 [+0.00061, +0.00086] | PASS |
| 0.9 | 不回放 | 0.1994 | 7,967 | +0.00013 [+0.00008, +0.00017] | +0.00001 [-0.00000, +0.00002] | +0.0073 / +0.0072 | +0.00081 [+0.00067, +0.00095] | PASS |

- **正负号由 kappa、都没通过时的做法和成本共同决定**：kappa = 0.9 时 6 个设定全部 PASS；kappa = 0.1 时 5 个 FAIL、1 个 PASS。检验看得准时收紧有用；看不准时收紧只是多花回放、丢掉好改动。
- 前两样账本没有数据，因为 397 条登记里没有一次信号检验；成本只有代理量（22 条变体记录的间隔时间）。样本量不是问题，总体区间半宽只有 0.00003–0.00007。
- **即使为正也极小**：最大 +0.00027，是 δ 的 1/74，因为 Agent 几乎不做这种检验。

### （乙）

| 差值口径 | T 先验 | 不同的线 | 总体 ΔU | 总体 ΔP | 格子 ΔU 下端最低（预注册 / 按不同向量聚类） | 每 100 次回放的 ΔU（只报告） | 设定判决 |
|---|---|---|---|---|---|---|---|
| 绝对夏普差 | 0.25 | 1,389 | -0.00008 [-0.00009, -0.00006] | -0.00001 [-0.00001, -0.00000] | -0.0019 / -0.0019 | -0.00019 [-0.00023, -0.00016] | FAIL |
| 绝对夏普差 | 0.0 | 748 | -0.00001 [-0.00002, -0.00001] | -0.00000 [-0.00000, +0.00000] | -0.0004 / -0.0004 | -0.00003 [-0.00004, -0.00001] | FAIL |
| 占半宽比例 | 0.25 | 23,096 | -0.00052 [-0.00057, -0.00046] | -0.00004 [-0.00005, -0.00003] | -0.0109 / -0.0111 | -0.00127 [-0.00140, -0.00113] | FAIL |
| 占半宽比例 | 0.0 | 22,212 | -0.00050 [-0.00055, -0.00045] | -0.00003 [-0.00004, -0.00002] | -0.0090 / -0.0091 | -0.00122 [-0.00134, -0.00109] | FAIL |

- 四个设定的总体 ΔU 区间都整体 < 0，72 格里没有一格为正。规则 2 全部满足：损失小，但没有改进。
- 原因：多数情况下新区间更宽，会让开发期夏普更低的候选也算"分不开"，在这个模型里只会把推荐往低处带。
- 只说明推荐时的先后。产品区间的另一用处，即判断候选与对照是否分得开（13 / 476 会变），影响的是写下的解释，不在模型里，这里没有检验。

### 只报告的读数

- 按不同向量聚类后，16 个设定的判决和两部分的判决都不变。只有一个设定（kappa 0.1、回放最后一个、低成本）多出 2 格 ΔU 不满足规则 2，它本来就是 FAIL。
- 每 100 次回放的 ΔU 的方向同样随 kappa 变，不改变结论。

### 预测对照

（甲）INCONCLUSIVE、kappa = 0.9 为正：对。（乙）FAIL、没有设定为正：对。K 的中位 3–12：错（1）。成本 0.01–0.2：中位 0.16 在内，低端设定 0.0016 更低。

### 仍然缺什么，下一步

- （甲）缺的是 kappa 和检验不过时的做法，不是更多模拟。kappa 可以直接量：约三成登记（100 条里 32 条）用了新信号，对它们补做一次离线信号检验，再与已记录的开发期配对效应相关。这要读市场数据、重建信号，是一次独立的测量，需另行预注册。
- 即使量清楚，f 不变时收益上限仍约为 δ 的 1/70。只有 Agent 真的开始做信号检验，这一条才有实际影响。
- （乙）在推荐先后这一用途上已有结论。要重开，须有新的用途或新的记录。

### 执行

05:11:24 提交并推送第 9、10 节，05:11:30 开始模拟，约 25 分钟，2 个进程。没有偏离。

### 各设定的 18 格

| 设定 | ΔU 整体 > 0 / < 0 的格数 | ΔU 估计的范围 | ΔP 下端最低 |
|---|---|---|---|
| 甲 0.1 回放最后一个 0.0016 | 6 / 0 | -0.0006 … +0.0297 | -0.0043 |
| 甲 0.1 回放最后一个 0.1994 | 6 / 12 | -0.5865 … +0.0063 | -0.0673 |
| 甲 0.1 回放最好的 0.0016 | 12 / 1 | -0.0010 … +0.3037 | +0.0000 |
| 甲 0.1 回放最好的 0.1994 | 6 / 12 | -0.4052 … +0.0064 | -0.0493 |
| 甲 0.1 不回放 0.0016 | 6 / 12 | -0.9207 … +0.0094 | -0.1023 |
| 甲 0.1 不回放 0.1994 | 6 / 12 | -1.2095 … +0.0126 | -0.1568 |
| 甲 0.9 回放最后一个 0.0016 | 15 / 0 | -0.0000 … +0.9364 | +0.0000 |
| 甲 0.9 回放最后一个 0.1994 | 18 / 0 | +0.0036 … +0.4320 | +0.0000 |
| 甲 0.9 回放最好的 0.0016 | 12 / 0 | -0.0003 … +1.0718 | +0.0000 |
| 甲 0.9 回放最好的 0.1994 | 18 / 0 | +0.0026 … +0.5382 | +0.0000 |
| 甲 0.9 不回放 0.0016 | 18 / 0 | +0.0064 … +0.8086 | -0.0001 |
| 甲 0.9 不回放 0.1994 | 18 / 0 | +0.0085 … +0.3255 | -0.0083 |
| 乙 绝对 0.25 | 0 / 12 | -0.0015 … +0.0000 | -0.0002 |
| 乙 绝对 0.0 | 0 / 8 | -0.0003 … +0.0000 | -0.0001 |
| 乙 比例 0.25 | 0 / 12 | -0.0096 … +0.0000 | -0.0013 |
| 乙 比例 0.0 | 0 / 12 | -0.0078 … +0.0000 | -0.0013 |
