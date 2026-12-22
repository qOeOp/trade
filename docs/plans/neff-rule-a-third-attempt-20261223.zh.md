# 有效独立观测数（tau_int 与 N_eff）：规则 A 第三次尝试预注册（2026-12-23）

状态：**已完成，按预注册判 PASS，但正负号取决于站不住的 f，不建议采用（第 11 节）**。第 1–9 节与脚本在读取账本里的推荐记录、以及任何拟合之前提交并推送，之后不改。关联 [#5352](https://github.com/qOeOp/trade/issues/5352) 的"Effective independent observations"一行；[第一次](neff-rule-a-experiment-20261222.zh.md)（PR #5980）与[第二次](neff-rule-a-second-attempt-20261223.zh.md)（PR #6045）都是 INCONCLUSIVE，两臂从未比较过。

所有者原话（2026-12-23）：「功效不够的也是深挖 功效不够就像rd一样继续探索 因为没法证明功效不够是因为他本身没功效而不是我们研究不够彻底」。

通过规则、U、P、δ 与校准要求只以 [experiment-acceptance.md](../../.agents/skills/product-doctor/references/experiment-acceptance.md) 为准。只做实验并记录；PASS 也只记录。

## 1. 已经看到过什么

- **接受率**：第一次 45 / 8,000（另一条流 50 / 8,000），下限 50；第二次 96 / 40,000（0.24%），下限 100。接受集的参数分位、各目标的拟合都看过。
- **两臂不同的决定 / 总数**：开发期门槛 0 / 531；留出期门槛 0 / 412（计入与不计入此前试验各一次）；候选与对照分得开 13 / 476，只看收益区间 23 / 476，全部是"分得开 → 分不开"；登记的最小效应达到可检出差异 3 / 476，观察到的差别达到 3 / 476；年收益区间含 0 58 / 517；日收益均值 |t| ≥ 1.96 60 / 531；照字面的推荐规则：全部门槛通过者 1 / 14 条线（有通过者的 2 条），过开发期门槛者 2 / 14 条线，每 5 次运行 4 / 100；Agent 自己写的朴素显著性 3 份（都不是信号检验），f = 0.0076。
- 字面规则在每条线上选出的版本及其开发期夏普（例如 0.39 对最高的 2.57）。
- 第一次的文字扫描里碰到过若干推荐判断的片段（"Promote …@71 as the new recommended champion"一类），给我的印象是 Agent 常推荐读数最高的新版本。没有系统读过，也没有和字面规则对过。
- 比较步骤只在假账本上跑过。冒烟的总体 ΔU：第二次 −0.0014，本次 +0.0024（各 800 条线，区间都含 0，向量是随意指定的）。看过之后没有改模型、格子、δ 或判定。

**没看过**：账本里推荐了谁（`judgment_subject` 的 `recommended`）还没有抽取；真实接受集上的任何 ΔU、ΔP。

## 2. 事先回答：这几个不同的决定，够不够 80% 功效

- **直接用账本：不够。** 每条线的差值，两臂不同的占 q = 1/14，这些线上差值的标准差取 s = 0.5–1：检出 δ = 0.02 要 2.80²·q·s²/δ² = **350–1,400 条线**，账本有 14 条。14 条线能检出的最小 ΔU 约 0.10–0.20，是 δ 的 5–10 倍。增加不同决定的是更多有两个以上通过者的线，不是更多的试验。
- **规则 A 的判据是校准后的模拟，在那里够。** 线数由我们定：总体 160 万条、每格 8 万条，区间半宽远小于 0.014。账本的计数在这里不当样本用，只决定模型里规则多常起作用。计数很小带来的不确定由第 4 节的狄利克雷抽样带进总体区间。
- 两条事先的界限：总体上不同的线数为 0 → 两臂相同，走规则 1 的例外；为 1–30 → 少于第二次文档第 4 节算出的 31 条，判 INCONCLUSIVE。
- 第二处修改让拟合只需约 25 分钟（第 5 节），所以不为省时间而跳过。

## 3. 两种做法

与第二次第 2 节相同：新做法把标准误换成 s·√(tau_int / N)，也管产品的配对区间（最宽的解释）。

## 4. 推荐怎样作出：按记录，不按字面

第二次照字面执行"分不开时取修订较少的"。这次先看 Agent 实际怎样做（`recorded.py`），规则如下，写在抽取推荐记录之前：

- **场合**：每条未被取代、恰有一个 `recommended` 对象 r 的推荐判断，且 r 在该判断之前有本线通过的研究运行。
- **候选池**：该判断之前、与 r 的运行同日期的本线候选。b = 池中开发期夏普最高者。用产品的配对比较（模板设计）得出与 b 分不开的集合；T\* = 其中（含 b）修订最少者，再取夏普较高者。
- **四类**：**H** r = b；**T** r = T\*；**O** r 是另一个与 b 分不开的；**D** 其他。r = b = T\* 时看不出怎样选的，不计。
- 每条线总权重 1，平均分给它的场合，得四类的权重 c（合计至多 14）。
- **模拟里**：每条线按类抽一种做法，两臂相同。H 取最高者；T 取 T\*；O 在分不开的集合里按两臂共用的随机次序取第一个；D 在全部通过者里同样随机取。只有 T、O 会因区间变宽而不同。
- 类的概率：每个向量的每次抽样取 Dirichlet(c + 0.25)，使 14 条线的小样本不确定进入区间。**若 T 与 O 的权重都是 0，概率固定为实测值，不加 0.25**：不为制造效应而给它们概率。

## 5. 模型与抽样

模型、9 个目标、容差、先验、f = 0.0076 与类别、476 组配对倍数都与第二次相同（`neff.py`、`neff2.py`、`measured.json` 不变），只有两处不同：第 4 节的推荐方式，以及只给被信号检验筛选的位置抽 20 个信号（第二次给每个位置都抽，绝大部分用不到）。后者不改变分布：假账本上 6 个向量 × 2 臂 × 5 个量，两种写法 60 个均值差最大 |z| = 2.15。推荐方式不影响校准：拟合只读有没有候选通过。

**不用第二次提议的序贯抽样，仍用均匀抽样。** 提议它是因为均匀抽样太慢；去掉浪费后每向量 0.014 秒（2 个进程），均匀抽样负担得起。接受集就是"先验里能复现账本的部分"的独立样本，**不存在序贯抽样相对均匀抽样有没有偏差的问题**，各向量也相互独立，区间的聚类不必改。

**接受率先在假账本上量过**（`neff3.py rate`，3,000 个向量，40 份由模型自己生成的账本）：中位 1.2%，25% 分位 0.13%，10% 分位 0.03%。它随账本变化很大，所以预算以真实目标上唯一的实测 96 / 40,000 为准（95% 区间 0.19%–0.29%），模型与目标都没有变。

- **预算 100,000 个向量**，期望 240 个。**下限 150**（不设在 96–100 附近）；取区间下端 0.19% 时期望 195，少于 150 的概率 < 0.1%。
- **种子 5352232，只此一条流**：向量 `default_rng([5352232, 0])`，第 i 个向量 `[5352232, 1, i]`，挑选 `[5352232, 2]`，总体 `[5352232, 3, i]`，格子 `[5352232, 10 + 格号, i]`。进程数不影响结果。第二次的 96 个不并入。
- 少于 150：INCONCLUSIVE，不比较，不追加，不换流。

## 6. 总体、格子、判决

与第二次第 7 节相同：

- 总体最多 400 个接受向量（不足则全用）× 4,000 条线。54 格 = 开发期真实夏普 {0, 1, 2} × 衰减 {1.0, 0.6, 0.3} × 年化波动 {账本中位, 50%} × {资金费率类信号 f = 1，独立信号 f = 1，没有信号检验}，每格 400 个向量 × 200 条线。区间按向量聚类。
- **规则 1**：总体 ΔU 区间整体 > 0；ΔP 估计 ≥ 0 且下端 ≥ −δ。两臂在总体上完全相同时：每格 ΔP 估计 ≥ 0 且下端 ≥ −δ，且至少一个两臂不同的格子 ΔU 区间整体 > 0。**规则 2**：每格 ΔU、ΔP 下端 ≥ −δ。δ = 0.02。
- 全部满足 → **PASS**；有不满足且该区间半宽 ≤ 0.014 → **FAIL**；不满足的都没有功效 → **INCONCLUSIVE**。
- 只报告：f = 1 全为资金费率的总体；推荐率、推荐噪声的概率、推荐中样本外 ≤ 0 的比例；模拟中不同的线占比与账本的对照。

## 7. 预测（运行前写下）

- 推荐记录：H 最多（权重过半），T 很少。
- 校准通过（约 97%）。
- 总体上不同的线 < 1%，|ΔU| < 0.002，ΔU 的区间很可能含 0 → 最可能 FAIL。
- 资金费率类 f = 1 的格子里 ΔU 有正有负：真优势、不衰减时为正；纯噪声时接近 0。若有格子不过，会是信号检验变严、好改动被挡掉的格子。

## 8. 执行

- 数据：`/tmp/neff-rule-a2/data` 与 `clones`（第二次的副本），新抽取的只有推荐判断与其对象。不碰现行账本、归档目录、凭据。
- 顺序：推送本文 → 抽取推荐 → `recorded.py` → 提交结果 → `neff3.py fit` → `compare`。至多 2 个工作进程。拟合每 2,000 个向量落盘，可续跑。
- 预计：拟合 25 分钟，机器忙时可能到 1 小时；比较约 10 分钟。

## 9. 局限（事先知道的）

- 五代里大部分推荐是在旧的收益与回撤目标下作出的；收盘规则 2026-12-20 才改。
- 四类只看开发期夏普与修订数；Agent 实际还看费用、回撤、邻点。D 类包含这些理由。
- 模型里通过者须过全部门槛，账本的场合用的是当时全部候选。
- 其余同第二次第 9 节：各运行波动相同；回撤区间不进模型；格子里的 f = 1 是假设。

原始输出在 `/tmp/neff-rule-a3/out/`。`neff.py` 全文与差别在第一次的文档，`neff2.py`、`sites.py` 全文在第二次的文档。

SHA-256：

    3a6e737a6af1a47107ba94292e0690b37bd97efd11db13f4ba9d22df18da1828  extract3.sh
    ec8400ba9747b1d3741e299b9909e9846419ace1e9e8f2116aa63d79587b4363  recorded.py
    55b73b41f9d3c0b28a101364787351a8000cfd9d2678edf063d35c93b3786812  neff3.py
    17c8bac4172207e745574bff68a0a74f39dedb59c553646b024b35264dddac55  check3.py
    83d6404a5382a84b73d6e926ef8477c140d1b04a4c13116c0bec7a08df224891  neff.py
    69872daac28c739a44f8fb3b9a1f18e833742dd2352f23dee22bbe5be143c507  neff2.py
    219692ff7833cdc590530f3f3be96074d6b18531dcfa17f371da6c313635c887  sites.py

### 脚本 extract3.sh

```sh
#!/bin/zsh
# Read-only SELECT. Usage: extract3.sh LEDGER_COPY GEN OUT_DIR
set -e
cd $1
dolt sql -r json -q "SELECT j.judgment_id, j.line_id, j.created_at, (SELECT GROUP_CONCAT(DISTINCT s.source_sha256) FROM judgment_subject s WHERE s.judgment_id = j.judgment_id AND s.role = 'recommended') AS recommended FROM judgment j WHERE j.kind = 'recommendation' AND j.judgment_id NOT IN (SELECT supersedes FROM judgment WHERE supersedes IS NOT NULL) ORDER BY j.judgment_id" > $3/$2-recommendations.json
```

### 脚本 recorded.py

```python
"""How recorded recommendations chose among the candidates their line had. Run at the repository root:
  uv run --frozen python recorded.py W    -> out/recorded.json, out/policy.json
Occasion: a recommendation judgment not superseded, with exactly one `recommended` source r that has a passed research run
of its line, created before the judgment. Pool: the line's distinct sources with such a run on the same days as r's.
b: the pool's highest development Sharpe. Undistinguished: the product's paired comparison with b (sites.DEFAULT) crosses
zero, or the two series are equal. T*: the fewest revisions among b and the undistinguished ones (then the higher Sharpe).
Class: H if r = b; T if r = T*; O if r is another undistinguished one; D otherwise. An occasion with r = b = T* says nothing
about the choice and is left out. Every line weighs one, split over its occasions."""
import json, math, os, sys
from collections import defaultdict
from multiprocessing import Pool
import numpy as np
sys.path.insert(0, os.getcwd())
import neff, sites
from neff import GENS, ns, rows


def one_line(job):
    W, g, line = job
    parent = {r['source_sha256']: r['parent_source_sha256'] for r in rows(W, g, 'parents')}
    def depth(c):
        k = 0
        while parent.get(c):
            c = parent[c]; k += 1
        return k
    ret = defaultdict(dict)
    trials = [t for t in rows(W, g, 'trials') if t['line_id'] == line and t['purpose'] == 'research' and t['status'] == 'passed']
    ids = {t['trial_id'] for t in trials}
    for r in rows(W, g, 'returns'):
        if r['trial_id'] in ids:
            ret[r['trial_id']][int(r['ts_event_ns'])] = float(r['native_return'])
    runs = {}
    for t in trials:
        a, b = ns(t['trade_start']), ns(t['trade_end'])
        d = {k: x for k, x in sorted(ret[t['trial_id']].items()) if a <= k < b}
        x = np.array(list(d.values()))
        if len(x) and x.std() > 0 and t['source_sha256'] not in runs:
            runs[t['source_sha256']] = dict(at=ns(t['created_at']), days=list(d), x=x, dev=float(x.mean() / x.std(ddof=1)), depth=depth(t['source_sha256']))
    memo = {}
    def cross(c, b):
        if (c, b) not in memo:
            p = sites.compare(runs[b]['x'], runs[c]['x'], sites.DEFAULT, 1); memo[c, b] = [True, True] if p is None else [bool(y) for y in p['cross']]
        return memo[c, b]
    out, skipped = [], defaultdict(int)
    for j in rows(W, g, 'recommendations'):
        if j['line_id'] != line:
            continue
        rec = [s for s in (j['recommended'] or '').split(',') if s]
        if len(rec) != 1:
            skipped['not one recommended source'] += 1; continue
        r = rec[0]; when = ns(j['created_at'])
        if r not in runs or runs[r]['at'] >= when:
            skipped['no earlier research run on the line'] += 1; continue
        pool = [c for c, x in runs.items() if x['at'] < when and x['days'] == runs[r]['days']]
        b = max(pool, key=lambda c: runs[c]['dev'])
        und = [[c for c in pool if c == b or cross(c, b)[arm]] for arm in (0, 1)]
        tie = [min(u, key=lambda c: (runs[c]['depth'], -runs[c]['dev'])) for u in und]
        if r == b == tie[0]:
            kind = 'same'
        else:
            kind = 'H' if r == b else 'T' if r == tie[0] else 'O' if r in und[0] else 'D'
        year = math.sqrt(365)
        out.append(dict(gen=g, line=line, judgment=j['judgment_id'], pool=len(pool), undistinguished=[len(u) for u in und], kind=kind,
                        sharpe_recommended=round(runs[r]['dev'] * year, 3), sharpe_highest=round(runs[b]['dev'] * year, 3),
                        depth=[runs[r]['depth'], runs[b]['depth']], sets_differ=set(und[0]) != set(und[1]), tie_differs=tie[0] != tie[1]))
    return out, dict(skipped)


if __name__ == '__main__':
    W = sys.argv[1]; share = np.zeros(4); occ, skipped = [], defaultdict(int)
    with Pool(2) as pool:
        for o, s in pool.map(one_line, [(W, g, l['line_id']) for g in GENS for l in rows(W, g, 'lines')], chunksize=1):
            occ += o; k = [x['kind'] for x in o if x['kind'] != 'same']
            for x in k:
                share['HTOD'.index(x)] += 1 / len(k)
            for a, b in s.items():
                skipped[a] += b
    acts = bool(share[1] + share[2] > 0)
    policy = dict(policy_acts=acts, policy_dirichlet=(share + 0.25).tolist(),
                  policy_fixed=(share / share.sum()).tolist() if share.sum() else [1.0, 0, 0, 0], line_weight=share.tolist())
    json.dump(dict(occasions=occ, skipped=skipped), open(f'{W}/out/recorded.json', 'w'), indent=1); json.dump(policy, open(f'{W}/out/policy.json', 'w'), indent=1)
    count = lambda f: sum(map(f, occ))
    print('occasions', len(occ), 'skipped', dict(skipped), {k: count(lambda x: x['kind'] == k) for k in ('H', 'T', 'O', 'D', 'same')})
    print('undistinguished set differs between the arms', count(lambda x: x['sets_differ']), '; a T occasion whose pick differs', count(lambda x: x['kind'] == 'T' and x['tie_differs']))
    print(policy); [print(x) for x in occ]
```

### 脚本 neff3.py

```python
"""Third attempt: neff2.py's model with (1) signals drawn only for the slots a signal test fills (same distribution, far
less work), (2) the recommendation made as recorded recommendations were (recorded.py's four classes).
Usage: python neff3.py CMD W [--smoke]     fit W | compare W | rate W (acceptance on made-up targets)"""
import csv, json, math, sys, time
from collections import defaultdict
from multiprocessing import Pool
import numpy as np
import neff, neff2
from neff import CRIT, DELTA, NAMES, OBS_D, PANEL, RULE_SHARE, TAU_GRID, TAU_LOGSD, TAU_MED, TRIES, interval, sr0_factor_of

SMOKE = '--smoke' in sys.argv
neff.SEED = SEED = 5352232
neff.WORKERS = 2
neff.N_VEC, neff.N_LEDGER, neff.MIN_ACC = (100000, 300, 150) if not SMOKE else (60, 40, 2)
POP_VEC, POP_LINES = (400, 4000) if not SMOKE else (4, 200)
CELL_VEC, CELL_LINES = (400, 200) if not SMOKE else (4, 50)
Z = 1.959963984540054
H, T, O, D_ = range(4)     # highest; tie-break; another undistinguished one; any other


def recommend(dev, pas, par, depth, rho, half, cls, key):
    """Index recommended per line (-1: none) for the line's class: H the passer with the highest development Sharpe b;
    T the fewest revisions among b and the passers undistinguished from it; O a random one of those; D_ a random passer."""
    n, R = dev.shape; k = pas.sum(1); b = np.where(pas, dev, -np.inf).argmax(1)
    out = np.where(k > 0, b, -1)
    any_ = (k > 1) & (cls == D_); out[any_] = np.where(pas[any_], key[any_], np.inf).argmin(1)
    idx = np.flatnonzero((k > 1) & ((cls == T) | (cls == O)))
    if not len(idx):
        return out
    P = par[idx]; path = np.zeros((len(idx), R, R), np.int16); at = np.arange(len(idx))
    for s in range(1, R):
        path[:, s, :s] = path[at, P[:, s], :s] + 1
        path[:, :s, s] = path[:, s, :s]
    se = math.sqrt(365 / OBS_D) * np.sqrt(2 * (1 - rho ** path[at, b[idx]]))
    und = pas[idx] & (np.abs(dev[idx] - dev[idx, b[idx]][:, None]) <= Z * half[idx] * se)
    und[at, b[idx]] = True
    order = np.where((cls[idx] == T)[:, None], depth[idx] * 1e3 - dev[idx], key[idx])
    out[idx] = np.where(und, order, np.inf).argmin(1)
    return out


def simulate(rng, v, runs, meas, bk, f, mix, edge=None, sigma=None, arms=('naive', 'neff')):
    p = dict(zip(NAMES, v)); n, R = len(runs), int(runs.max())
    sigma = meas['vol'] if sigma is None else sigma
    noise = rng.random(n) < p['pi0'] if edge is None else np.full(n, edge == 0)
    base = p['m'] + p['S'] * rng.standard_normal(n) if edge is None else np.full(n, float(edge))
    base = np.where(noise, 0.0, base)
    F = p['A_L'] * rng.random(n)
    def change(shape, quiet):
        return ((p['m_w'] + p['s_w'] * rng.standard_normal(shape)) * ~quiet, rng.standard_normal(shape),
                p['a'] * (rng.random(shape) < p['p_f']))
    w, eps, fit = change((n, R), noise[:, None])
    screened = rng.random((n, R)) < RULE_SHARE * f
    screened[:, 0] = False
    eta_h, eta_v = rng.standard_normal((n, R)), rng.standard_normal((n, R, meas['veto_years']))
    q = math.sqrt(1 - p['rho'] ** 2); se_d, se_h = math.sqrt(365 / OBS_D), math.sqrt(365 / 730)
    mult = meas['pairs_array'][rng.integers(0, len(meas['pairs_array']), (n, R))]
    root_t = np.sqrt(mult[:, :, 2])
    e0, h0, v0 = rng.standard_normal(n), rng.standard_normal(n), rng.standard_normal((n, meas['veto_years']))
    slot = np.nonzero(screened); m = len(slot[0]); shape = (m, TRIES)
    if m:
        ws, es, fs = change(shape, noise[slot[0]][:, None])
        cls = rng.choice(3, size=shape, p=mix)
        tau = np.exp(math.log(TAU_MED) + TAU_LOGSD * rng.standard_normal(shape))
        ti = np.where(cls == 0, np.abs(np.log(tau)[..., None] - np.log(TAU_GRID)).argmin(-1), 0)
        j = rng.integers(0, bk['z'].shape[1], shape); xi, tau_hat = bk['z'][ti, j], bk['tau_hat'][ti, j]
        D = np.where(cls == 1, PANEL, TAU_GRID[ti]); Dhat = np.where(cls == 1, PANEL, 1.0) * tau_hat
        z = p['kappa'] * ((ws + fs) / (se_d * q) + es) + math.sqrt(1 - p['kappa'] ** 2) * xi
        t = {'naive': z * np.sqrt(D), 'neff': z * np.sqrt(D / Dhat)}
    prob = rng.dirichlet(meas['policy_dirichlet']) if meas['policy_acts'] else np.array(meas['policy_fixed'])
    policy, key = rng.choice(4, size=n, p=prob), rng.random((n, R))
    rows, live = np.arange(n), np.arange(R)[None, :] < runs[:, None]
    out, held = {}, None
    for arm in arms:
        if m or held is None:
            W_, E_, A_, pick = w.copy(), eps.copy(), fit.copy(), np.zeros((n, R), int)
            if m:
                ok = t[arm] > CRIT; ok[:, -1] = True; c = ok.argmax(1); r = np.arange(m)
                W_[slot], E_[slot], A_[slot], pick[slot] = ws[r, c], es[r, c], fs[r, c], c
            E_ *= root_t
            theta = base.copy(); e, h, vv = e0, h0, v0
            dev, ho, true = np.empty((n, R)), np.empty((n, R)), np.empty((n, R)); vet = np.empty((n, R), bool)
            par, depth = np.zeros((n, R), int), np.zeros((n, R), int); cur = np.zeros(n, int); best = np.full(n, -np.inf)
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
        if len(arms) == 1:                      # the fit reads only whether a candidate passes, not which is recommended
            b = np.where(pas.any(1), 0, -1)
        else:
            b = recommend(dev, pas, par, depth, p['rho'], mult[:, :, 0 if arm == 'naive' else 1], policy, key)
        rec = b >= 0
        out[arm] = dict(rec=rec, pick=b, src=pick[rows, b], true=np.where(rec, true[rows, b], np.nan), noise=noise, dev=dev, ho=ho,
                        tried=(np.where(screened, pick + 1, 1) * live).sum(1), live=live)
    return out


neff.simulate = simulate
load_ = neff.load
def load(W):
    load_(W); M = neff.MEAS
    M['pairs_array'] = np.asarray(M['pairs'])
    try:
        M.update(json.load(open(f'{W}/out/policy.json')))
    except FileNotFoundError:                   # the fit does not read the policy
        M.update(policy_acts=False, policy_fixed=[1.0, 0, 0, 0])
neff.load = load


def fit(W):
    """neff.fit's vectors, seeds and rule, written to disk every 2,000 vectors and resumable."""
    load(W); M = neff.MEAS; N = neff.N_VEC
    vec = neff.LOW + (neff.HIGH - neff.LOW) * np.random.default_rng([SEED, 0]).random((N, len(NAMES)))
    path = f'{W}/out/fit_part.npy'; obs = np.array([M['stats'][s] for s in neff.STATS])
    try:
        done = list(np.load(path))
    except FileNotFoundError:
        done = []
    t = time.time()
    with Pool(neff.WORKERS, initializer=load, initargs=(W,)) as pool:
        while len(done) < N:
            a = len(done); done += pool.map(neff.fit_one, [(i, vec[i]) for i in range(a, min(N, a + 2000))], chunksize=20)
            np.save(path, np.array(done)); print(len(done), round(time.time() - t), 's', flush=True)
    r = np.array(done); q = r[:, :-1].reshape(N, 3, len(obs)); inside = (q[:, 0] <= obs) & (obs <= q[:, 2]); acc = inside.all(1)
    np.savez(f'{W}/out/fit.npz', vec=vec, q=q, inside=inside, acc=acc, rec=r[:, -1])
    rep = dict(vectors=N, accepted=int(acc.sum()), calibrated=bool(acc.sum() >= neff.MIN_ACC),
               each_alone={s: int(inside[:, j].sum()) for j, s in enumerate(neff.STATS)},
               all_but={s: int(np.delete(inside, j, 1).all(1).sum()) for j, s in enumerate(neff.STATS)},
               observed_vs_simulated={s: [float(obs[j]), float(np.median(q[acc][:, 1, j]))] for j, s in enumerate(neff.STATS)} if acc.any() else None,
               parameters={nm: np.quantile(vec[acc][:, j], [.1, .5, .9]).round(3).tolist() for j, nm in enumerate(NAMES)} if acc.any() else None,
               line_recommend_rate=np.quantile(r[acc, -1], [.1, .5, .9]).tolist() if acc.any() else None)
    json.dump(rep, open(f'{W}/out/fit.json', 'w'), indent=1); print(json.dumps(rep, indent=1))


def rate(W, k=3000):
    """Acceptance of k uniform vectors against made-up ledgers the model itself produced from other vectors."""
    load(W); M = neff.MEAS; lines = len(M['runs'])
    vec = neff.LOW + (neff.HIGH - neff.LOW) * np.random.default_rng([99, 0]).random((k, len(NAMES)))
    t = time.time(); c = time.process_time()
    with Pool(neff.WORKERS, initializer=load, initargs=(W,)) as pool:
        r = np.array(pool.map(neff.fit_one, list(enumerate(vec)), chunksize=20))
    print('seconds per vector, wall with 2 processes', round((time.time() - t) / k, 4)); q = r[:, :-1].reshape(k, 3, -1)
    rates = []
    for s in range(40):
        g = np.random.default_rng([99, 7, s]); v = neff.LOW + (neff.HIGH - neff.LOW) * g.random(len(NAMES))
        o = simulate(g, v, np.array(M['runs']), M, neff.BANK, M['f'], M['mix'], arms=('naive',))['naive']
        x = neff.ledger_stats(o['dev'], o['ho'], o['live'], o['rec'], lines)[0]
        rates.append(float(((q[:, 0] <= x) & (x <= q[:, 2])).all(1).mean()))
    print('acceptance on 40 made-up ledgers: quantiles 0/10/25/50/75/100 %', np.quantile(rates, [0, .1, .25, .5, .75, 1]).round(5).tolist())


def compare(W):
    load(W); neff2.neff.load = load
    neff2.SEED, neff2.POP_VEC, neff2.POP_LINES, neff2.CELL_VEC, neff2.CELL_LINES = SEED, POP_VEC, POP_LINES, CELL_VEC, CELL_LINES
    neff2.compare(W)


if __name__ == '__main__':
    dict(fit=fit, compare=compare, rate=rate)[sys.argv[1]](sys.argv[2])
```

### 脚本 check3.py

```python
"""Checks on made-up data: check3.py W. The sparse draws give neff2's distribution; the classes act as written."""
import json, sys, numpy as np
import neff, neff2
dense = neff2.simulate
import neff3
W = sys.argv[1]; neff3.load(W); M = neff.MEAS; B = neff.BANK; M['f'] = .2
runs = np.resize([44, 37, 28, 15], 6000); worst = 0
for s in range(6):
    v = neff.LOW + (neff.HIGH - neff.LOW) * np.random.default_rng(s).random(11); v[0] = .3
    a, b = (f(np.random.default_rng([k, s]), v, runs, M, B, .5, [.5, .2, .3], arms=('naive', 'neff')) for k, f in enumerate((dense, neff3.simulate)))
    for arm in a:
        for g in (lambda o: np.where(o['live'], o['dev'], 0).sum(1) / o['live'].sum(1), lambda o: np.where(o['live'], o['ho'], 0).sum(1) / o['live'].sum(1),
                  lambda o: o['rec'] * 1.0, lambda o: o['tried'] * 1.0, lambda o: np.where(o['live'], o['dev'], -9).max(1)):
            x, y = g(a[arm]), g(b[arm]); worst = max(worst, abs(x.mean() - y.mean()) / max(1e-9, np.sqrt(x.var() / len(x) + y.var() / len(y))))
print('60 means, dense against sparse: largest |z|', round(worst, 2), '(3.3 expected at most 1 time in 17)')
v = (neff.LOW + neff.HIGH) / 2; v[0] = .2
def arms(k, pairs=None, f=0.0):
    m = dict(M, policy_acts=False, policy_fixed=np.eye(4)[k].tolist()); 
    if pairs: m['pairs_array'] = np.array(pairs)
    o = neff3.simulate(np.random.default_rng(3), v, runs, m, B, f, [1, 0, 0]); return o['naive'], o['neff']
diff = lambda o: int((o[0]['pick'] != o[1]['pick']).sum())
print('wide new intervals, lines differing H T O D:', [diff(arms(k, [[1., 3., 1.]])) for k in range(4)], ' equal intervals:', [diff(arms(k, [[1.1, 1.1, 1.]])) for k in range(4)])
m = dict(M, policy_acts=False, policy_fixed=[0, 1., 0, 0]); r = np.random.default_rng(1)
o = neff3.simulate(r, v, runs, m, B, 0., [1, 0, 0])['naive']; print('recommending', int(o['rec'].sum()))
R = 12; n = 300; par = np.zeros((n, R), int); par[:, 1:] = np.stack([r.integers(0, s, n) for s in range(1, R)], 1); dep = np.zeros((n, R), int)
for s in range(1, R): dep[:, s] = dep[np.arange(n), par[:, s]] + 1
dev, half, pas = r.standard_normal((n, R)), r.uniform(.2, 2, (n, R)), r.random((n, R)) < .6
print('class T equals neff2.tie_break', bool((neff3.recommend(dev, pas, par, dep, .7, half, np.ones(n, int), r.random((n, R))) == neff2.tie_break(dev, pas, par, dep, .7, half)).all()))
```

## 10. 推荐实际怎样作出（拟合前提交）

`recorded.py` 与预注册一致，没有改动。五代共 51 条未被取代、恰有一个对象的推荐，全部可用：v0.4 40 条，v0.5 3 条，v0.6 2 条，v0.7 1 条，v0.8 5 条，每条线至少 1 条。后几代每次推荐都取代上一条，所以只剩最后一条。

| 类 | 场合 | 按线加权（合计 14） |
|---|---|---|
| H 开发期夏普最高者 | 19 | 6.22（44%） |
| **T 分不开时取修订最少者（review.md 字面规则）** | **0** | **0** |
| O 另一个与最高者分不开的 | 20 | 5.34（38%） |
| D 其他 | 6 | 2.44（17%） |
| 看不出（最高者也是 T\*） | 6 | 不计 |

- **字面规则从没被照做过**，所以第二次用它数出的 1 / 14 与 2 / 14，不是 Agent 实际会改变的推荐。
- 51 个场合里 15 个的"分不开集合"在两臂不同，新做法的集合只大不小。集合变大只在 O 类可能换人。
- **O 类实际推荐的都离最高者很近**：夏普差中位 0.024，最大 0.40。第 4 节让 O 在分不开的集合里随机取，会选出差得多的候选，因此**高估**规则的作用。这是事先写定的，不改；另加一个只报告的总体：O 也取最高者（即 H、D 两类），两臂只因信号检验而不同。
- 狄利克雷参数 (6.47, 0.25, 5.59, 2.69)。

## 11. 结果：PASS，但不足以采用

**按预注册的规则判 PASS。这个 PASS 的正负号取决于一个站不住的输入（信号检验的占比 f），我不建议据此采用。** 规则、阈值、脚本在看到结果后都没有改。

**校准**：100,000 个向量接受 257 个（0.26%，下限 150）。

**总体**（257 个接受向量，不足 400 故全用，各 4,000 条线，共 1,028,000 条）：

- 两臂推荐不同的线 13,687 条（1.3%）。
- ΔU = +0.00052 [+0.00025, +0.00078]，整体 > 0；U 0.3592 → 0.3597。
- ΔP = +0.00011 [+0.00005, +0.00016]。规则 1 满足。
- 54 格的 ΔU 下端最低 −0.0188（2.0 / 1.0 / 0.14 / 无），ΔP 下端最低 −0.0020，都 ≥ −0.02。规则 2 满足，前者只差 0.0012。
- 只报告：推荐率 0.2513 → 0.2515；推荐噪声的概率 0.1362 → 0.1363；推荐中样本外 ≤ 0 的比例 0.1365 → 0.1365；每条线试过的信号 41.5 → 42.4。f = 1 全为资金费率的总体 ΔU +0.4281 [+0.3861, +0.4702]。

### 为什么不足以采用

**1. 正负号由 f 决定。** 看到判决后追加的只报告检查（`report_f.py`，同样的向量与种子，只改 f）：

| f | 不同的线 | ΔU | ΔU > 0 的向量 |
|---|---|---|---|
| 0.0000 | 3,343 | -0.00087 [-0.00098, -0.00076] | 19 / 257 |
| 0.0019 | 6,009 | -0.00052 [-0.00066, -0.00038] | 89 / 257 |
| 0.0038 | 8,488 | -0.00006 [-0.00023, +0.00012] | 126 / 257 |
| 0.0076 | 13,687 | +0.00052 [+0.00025, +0.00078] | 154 / 257 |
| 0.0151 | 22,961 | +0.00184 [+0.00143, +0.00225] | 176 / 257 |

f 为 0 时 ΔU 显著为负，按同一规则会是 FAIL；约 0.004 时持平。

**2. 0.0076 不是信号检验的占比。** 它是 3 / 397，而第二次的文档已写明这 3 份**都不是信号检验**，只是按"拿不准的归入"的事先规则计入。实际看到的是 0 / 397：其 95% 上限恰约 0.0076，均匀先验下 f 高于 0.004 的概率约 20%。预注册把 f 当固定值，没有带进这个不确定，这是设计缺陷，两次预注册都没有看出来。

**3. 两个部分方向相反。** 只留信号检验（O 类也取最高者，第 10 节事先说明的只报告总体，`report_h.py`）：ΔU +0.00143 [+0.00117, +0.00169]。只留区间变宽（f = 0）：−0.00087。没有信号检验的 18 格里 12 格 ΔU 区间整体 < 0，其余 6 格（真实夏普 0）为 0：更宽的区间让 O 类在更大的集合里随机取，选到更差的候选。O 随机取会高估这一损失，实际推荐离最高者很近；但没有任何一格显示它有好处。

**4. 效应很小。** 总体 ΔU 是 δ 的 1/39。规则 1 只要求区间整体 > 0，线数足够多时任何非零的正效应都会通过。

**5. 信号检验的好处依赖假设。** 模型里每个位置可以免费试 20 个信号，检验更严就继续试，因此选出更强的信号；没有计重试的代价。f = 1 的格子真实夏普会累积到 10 左右，不现实，只能当压力测试读。

### 预测对照

校准通过：对。总体不同的线 < 1%：错（1.3%）。|ΔU| < 0.002：对。最可能 FAIL：错。推荐记录 H 过半：错（44%）；T 很少：对（0）。

### 下一步

- 把两部分分开预注册（规则 A 本就要求一次评一个部分）：（甲）Agent 自己做信号检验时用 tau_int；（乙）产品的配对区间改用 tau_int。
- （甲）的 f 改为从 0 / 397 的后验抽样，或先直接查记录里有没有信号检验；重试要计代价。
- （乙）的 O 类改为按实际推荐与最高者的夏普差取，不随机取。

### 偏离

都不影响判决：`report_f.py` 在看到判决后加，`report_h.py` 在拟合期间写；第 10 节 O 类夏普差的中位先误写为 0.04，拟合期间更正为 0.024。比较用时约 3 分钟，2 个进程。

### 各格（真实夏普 / 衰减 / 波动 / 信号检验；每格 400 个向量，80,000 条线）

| 格 | 不同的线 | ΔU | ΔP |
|---|---|---|---|
| 0 / 1.0 / 0.14 / 资金费率 | 17,456 | -0.0001 [-0.0014, +0.0012] | +0.0000 [+0.0000, +0.0000] |
| 0 / 1.0 / 0.14 / 独立 | 3,231 | +0.0002 [-0.0004, +0.0007] | +0.0000 [+0.0000, +0.0000] |
| 0 / 1.0 / 0.14 / 无 | 100 | +0.0000 [+0.0000, +0.0000] | +0.0000 [+0.0000, +0.0000] |
| 0 / 1.0 / 0.50 / 资金费率 | 15,689 | -0.0002 [-0.0014, +0.0011] | +0.0000 [+0.0000, +0.0000] |
| 0 / 1.0 / 0.50 / 独立 | 3,083 | +0.0005 [-0.0000, +0.0010] | +0.0000 [+0.0000, +0.0000] |
| 0 / 1.0 / 0.50 / 无 | 83 | +0.0000 [+0.0000, +0.0000] | +0.0000 [+0.0000, +0.0000] |
| 0 / 0.6 / 0.14 / 资金费率 | 17,255 | +0.0009 [-0.0004, +0.0022] | +0.0000 [+0.0000, +0.0000] |
| 0 / 0.6 / 0.14 / 独立 | 3,352 | +0.0005 [-0.0001, +0.0010] | +0.0000 [+0.0000, +0.0000] |
| 0 / 0.6 / 0.14 / 无 | 91 | +0.0000 [+0.0000, +0.0000] | +0.0000 [+0.0000, +0.0000] |
| 0 / 0.6 / 0.50 / 资金费率 | 15,858 | +0.0003 [-0.0009, +0.0015] | +0.0000 [+0.0000, +0.0000] |
| 0 / 0.6 / 0.50 / 独立 | 3,075 | +0.0002 [-0.0003, +0.0008] | +0.0000 [+0.0000, +0.0000] |
| 0 / 0.6 / 0.50 / 无 | 74 | +0.0000 [+0.0000, +0.0000] | +0.0000 [+0.0000, +0.0000] |
| 0 / 0.3 / 0.14 / 资金费率 | 17,208 | +0.0000 [-0.0013, +0.0014] | +0.0000 [+0.0000, +0.0000] |
| 0 / 0.3 / 0.14 / 独立 | 3,382 | -0.0003 [-0.0009, +0.0002] | +0.0000 [+0.0000, +0.0000] |
| 0 / 0.3 / 0.14 / 无 | 83 | +0.0000 [+0.0000, +0.0000] | +0.0000 [+0.0000, +0.0000] |
| 0 / 0.3 / 0.50 / 资金费率 | 15,887 | +0.0004 [-0.0009, +0.0016] | +0.0000 [+0.0000, +0.0000] |
| 0 / 0.3 / 0.50 / 独立 | 3,092 | +0.0001 [-0.0004, +0.0006] | +0.0000 [+0.0000, +0.0000] |
| 0 / 0.3 / 0.50 / 无 | 73 | +0.0000 [+0.0000, +0.0000] | +0.0000 [+0.0000, +0.0000] |
| 1.0 / 1.0 / 0.14 / 资金费率 | 77,261 | +2.8920 [+2.6711, +3.1128] | +0.0236 [+0.0211, +0.0261] |
| 1.0 / 1.0 / 0.14 / 独立 | 38,856 | +0.0375 [+0.0246, +0.0505] | -0.0000 [-0.0007, +0.0007] |
| 1.0 / 1.0 / 0.14 / 无 | 1,763 | -0.0106 [-0.0118, -0.0094] | -0.0002 [-0.0003, -0.0001] |
| 1.0 / 1.0 / 0.50 / 资金费率 | 77,311 | +2.9050 [+2.6835, +3.1266] | +0.0243 [+0.0216, +0.0269] |
| 1.0 / 1.0 / 0.50 / 独立 | 38,597 | +0.0371 [+0.0233, +0.0508] | -0.0001 [-0.0007, +0.0005] |
| 1.0 / 1.0 / 0.50 / 无 | 1,718 | -0.0102 [-0.0113, -0.0091] | -0.0002 [-0.0004, -0.0001] |
| 1.0 / 0.6 / 0.14 / 资金费率 | 74,777 | +1.7426 [+1.6098, +1.8754] | +0.0490 [+0.0444, +0.0536] |
| 1.0 / 0.6 / 0.14 / 独立 | 37,612 | +0.0221 [+0.0139, +0.0304] | -0.0000 [-0.0010, +0.0009] |
| 1.0 / 0.6 / 0.14 / 无 | 1,428 | -0.0054 [-0.0061, -0.0048] | -0.0006 [-0.0008, -0.0004] |
| 1.0 / 0.6 / 0.50 / 资金费率 | 74,540 | +1.7448 [+1.6106, +1.8790] | +0.0507 [+0.0466, +0.0549] |
| 1.0 / 0.6 / 0.50 / 独立 | 37,513 | +0.0222 [+0.0141, +0.0304] | -0.0009 [-0.0019, +0.0000] |
| 1.0 / 0.6 / 0.50 / 无 | 1,431 | -0.0059 [-0.0066, -0.0053] | -0.0006 [-0.0008, -0.0004] |
| 1.0 / 0.3 / 0.14 / 资金费率 | 66,597 | +0.8649 [+0.7961, +0.9337] | +0.1068 [+0.0996, +0.1141] |
| 1.0 / 0.3 / 0.14 / 独立 | 34,138 | +0.0132 [+0.0088, +0.0176] | -0.0005 [-0.0017, +0.0008] |
| 1.0 / 0.3 / 0.14 / 无 | 897 | -0.0023 [-0.0026, -0.0020] | -0.0007 [-0.0009, -0.0005] |
| 1.0 / 0.3 / 0.50 / 资金费率 | 66,167 | +0.8644 [+0.7961, +0.9327] | +0.1080 [+0.1007, +0.1152] |
| 1.0 / 0.3 / 0.50 / 独立 | 33,771 | +0.0131 [+0.0088, +0.0174] | -0.0003 [-0.0015, +0.0009] |
| 1.0 / 0.3 / 0.50 / 无 | 876 | -0.0022 [-0.0026, -0.0019] | -0.0006 [-0.0008, -0.0004] |
| 2.0 / 1.0 / 0.14 / 资金费率 | 78,446 | +2.8649 [+2.6454, +3.0844] | +0.0024 [+0.0017, +0.0031] |
| 2.0 / 1.0 / 0.14 / 独立 | 39,267 | +0.0310 [+0.0169, +0.0451] | -0.0002 [-0.0004, +0.0000] |
| 2.0 / 1.0 / 0.14 / 无 | 2,636 | -0.0173 [-0.0188, -0.0159] | -0.0001 [-0.0001, -0.0000] |
| 2.0 / 1.0 / 0.50 / 资金费率 | 78,551 | +2.8849 [+2.6653, +3.1046] | +0.0032 [+0.0026, +0.0039] |
| 2.0 / 1.0 / 0.50 / 独立 | 39,036 | +0.0388 [+0.0249, +0.0527] | -0.0001 [-0.0003, +0.0002] |
| 2.0 / 1.0 / 0.50 / 无 | 2,594 | -0.0152 [-0.0167, -0.0138] | -0.0001 [-0.0001, -0.0000] |
| 2.0 / 0.6 / 0.14 / 资金费率 | 77,962 | +1.7385 [+1.6050, +1.8720] | +0.0126 [+0.0110, +0.0143] |
| 2.0 / 0.6 / 0.14 / 独立 | 38,949 | +0.0188 [+0.0104, +0.0271] | -0.0003 [-0.0008, +0.0002] |
| 2.0 / 0.6 / 0.14 / 无 | 2,224 | -0.0084 [-0.0092, -0.0076] | -0.0004 [-0.0006, -0.0003] |
| 2.0 / 0.6 / 0.50 / 资金费率 | 77,893 | +1.7366 [+1.6045, +1.8688] | +0.0138 [+0.0121, +0.0155] |
| 2.0 / 0.6 / 0.50 / 独立 | 38,866 | +0.0242 [+0.0162, +0.0321] | -0.0003 [-0.0008, +0.0003] |
| 2.0 / 0.6 / 0.50 / 无 | 2,283 | -0.0091 [-0.0100, -0.0081] | -0.0004 [-0.0006, -0.0003] |
| 2.0 / 0.3 / 0.14 / 资金费率 | 72,900 | +0.8757 [+0.8081, +0.9432] | +0.0793 [+0.0734, +0.0852] |
| 2.0 / 0.3 / 0.14 / 独立 | 36,141 | +0.0113 [+0.0069, +0.0157] | -0.0010 [-0.0020, +0.0001] |
| 2.0 / 0.3 / 0.14 / 无 | 1,236 | -0.0028 [-0.0031, -0.0025] | -0.0009 [-0.0012, -0.0007] |
| 2.0 / 0.3 / 0.50 / 资金费率 | 72,604 | +0.8763 [+0.8093, +0.9433] | +0.0799 [+0.0740, +0.0857] |
| 2.0 / 0.3 / 0.50 / 独立 | 36,275 | +0.0138 [+0.0095, +0.0181] | -0.0001 [-0.0012, +0.0010] |
| 2.0 / 0.3 / 0.50 / 无 | 1,323 | -0.0033 [-0.0036, -0.0029] | -0.0015 [-0.0018, -0.0012] |

### 脚本 report_h.py（590f970b97d237aa6ed699216900af758ced22f8112c53ef0cb6e776535fdf3c）

```python
"""Report only, no verdict: the population with class O recommending the highest too, and the share of lines with a passer
whose recommendation differs. Usage: report_h.py W"""
import json, sys
from multiprocessing import Pool
import numpy as np
import neff, neff2, neff3
W = sys.argv[1]
def load_h(W):
    neff3.load(W); w = neff.MEAS['line_weight']; s = sum(w)
    neff.MEAS.update(policy_acts=False, policy_fixed=[(w[0] + w[2]) / s, 0, 0, w[3] / s])
if __name__ == '__main__':
    neff3.load(W); M = neff.MEAS; z = np.load(f'{W}/out/fit.npz'); acc = z['vec'][z['acc']]
    pv = acc[np.random.default_rng([neff3.SEED, 2]).permutation(len(acc))[:neff3.POP_VEC]]
    jobs = [('h', i, v, neff3.POP_LINES, M['f'], M['mix'], None, None, None, [neff3.SEED, 3, i]) for i, v in enumerate(pv)]
    with Pool(2, initializer=load_h, initargs=(W,)) as pool:
        r = pool.map(neff.compare_one, jobs, chunksize=4)
    out = dict(lines=sum(x[4] for x in r), different=sum(x[3] for x in r), dU=neff.interval([x[2]['U'][1] - x[2]['U'][0] for x in r]), dP=neff.interval([x[2]['P'][1] - x[2]['P'][0] for x in r]))
    json.dump(out, open(f'{W}/out/report_h.json', 'w')); print(out)
```

### 脚本 report_f.py（2b0132784f19d98b62c340b08b12c5279b8076370aac5671b9f104e6de51bc7a）

```python
"""Report only, added after the verdict was seen: the population at other signal-test shares f, with the preregistered
recommendation classes; same vectors and seeds. Usage: report_f.py W"""
import json, sys
from multiprocessing import Pool
import numpy as np
import neff, neff2, neff3
W = sys.argv[1]
if __name__ == '__main__':
    neff3.load(W); M = neff.MEAS; z = np.load(f'{W}/out/fit.npz'); acc = z['vec'][z['acc']]
    pv = acc[np.random.default_rng([neff3.SEED, 2]).permutation(len(acc))[:neff3.POP_VEC]]
    fs = [0.0, M['f'] / 4, M['f'] / 2, M['f'], 2 * M['f']]
    jobs = [(f, i, v, neff3.POP_LINES, f, M['mix'], None, None, None, [neff3.SEED, 3, i]) for f in fs for i, v in enumerate(pv)]
    with Pool(2, initializer=neff3.load, initargs=(W,)) as pool:
        res = pool.map(neff.compare_one, jobs, chunksize=4)
    out = {}
    for f in fs:
        r = [x for x in res if x[0] == f]; d = np.array([x[2]['U'][1] - x[2]['U'][0] for x in r])
        out[f] = dict(lines=sum(x[4] for x in r), different=sum(x[3] for x in r), dU=neff.interval(d), dP=neff.interval([x[2]['P'][1] - x[2]['P'][0] for x in r]),
                      vectors_positive=int((d > 0).sum()), median=float(np.median(d)), dU_without_top5=float(np.sort(d)[:-5].mean()))
        print(f, out[f])
    json.dump(out, open(f'{W}/out/report_f.json', 'w'))
```
