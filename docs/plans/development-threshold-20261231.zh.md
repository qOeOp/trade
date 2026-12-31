# 开发期紧缩夏普门槛提到 0.75 或 0.90：预登记（2026-12-31）

状态：**已登记，比较还没有运行。** 变更类别 S，按[规则 A](../../.agents/skills/product-doctor/references/experiment-acceptance.md) 判。只做实验，不改产品；改门槛还要所有者授权。
关联 [#5352](https://github.com/qOeOp/trade/issues/5352)、[#6584](https://github.com/qOeOp/trade/issues/6584)、[#6378](https://github.com/qOeOp/trade/issues/6378)。
所有者：「门槛是你定的，我只建议改正说明文字。 这个门槛如果不合理我们就讨论把它完善」（前一句是引用我的话）；问「要做一次预登记实验，比较几种开发期门槛吗？」，答「做实验」。

## 1. 问题

[收盘规则](sharpe-closing-rule-20261220.zh.md)的开发期门槛是紧缩夏普 ≥ 0.5，等于只问"夏普有没有到多次试验的运气基准"，读数的误差（长度、偏度、峰度、序列相关）不影响任何判定。提到 0.75 或 0.90，就是要求高出基准 0.67 或 1.28 个标准误。推荐会不会变好？

- 留出期门槛与否决年不动、不测。
- 「门槛只升不降」（#6584）不在这里：它已试过两次，都不定，并登记了在这 6 条线上不再试（[记录](monotone-development-bar-20261229.zh.md)）。

## 2. 三档做法

| 档 | 一个运行过开发期门槛的条件 |
|---|---|
| `t50`（现在） | 夏普 ≥ 基准 |
| `t75` | 夏普 ≥ 基准 + 0.674 × 标准误 |
| `t90` | 夏普 ≥ 基准 + 1.282 × 标准误 |

- 基准照产品：全部运行的夏普方差与有效试验数。标准误 = √(365 ÷ 开发期天数 × 系数)；系数是产品公式里偏度、峰度与序列相关那一项，每条线取自己各运行的中位（`factor.py`，只读开发期收益：0.921、1.233、0.825、0.900、0.963、0.830；格子用六条线的中位）。
- 一条线只有一个运行时，产品算不出读数（没有方差），三档都不加标准误，照 `bar2_sim.py` 以 0 为基准决定跑不跑邻点。
- 门槛同样管邻点（平台规则），与产品一致。所以高门槛的档少跑邻点，多改规则，这也是效果的一部分。

## 3. 模型与总体

- `gate_sim.py` 由 `mkgate.py` 从 #6584 第二次尝试的 `bar2_sim.py` 生成；抽取、曲面、改规则、关线、判决不改，只换门槛。`t50` 与它的 `cur` 逐位相同（冒烟已核对），三档用同一串随机数。
- **为什么用那次重拟合的 731 个向量，不用更早的 470 个**：开发期基准由运行之间的相似程度决定。470 个向量的模型里 90% 的运行互不相似，账本是 47%，并且没有通过"门槛会下降"的验收；731 个向量在 21 项读数上两次独立重读都落在账本的 95% 范围内，其中三项就是基准的行为（0.892 对账本 0.802，0.4% 对 1.6%，46% 对 47%）。
- 那次记 INCONCLUSIVE 是因为它是第四次尝试，要 800 个向量；这里不求 PASS（下一节），FAIL 只要 100 个。那些向量上没有算过任何方案差别。
- 总体：731 个向量 × 6 条线 × 每处 300 条线，每档约 132 万条。32 个格子（真实夏普 0 / 0.8 / 1.3 / 2.0 × 延续 0.3 / 0.9 × 波动 15% / 30% × 改动 20 / 40 次），每格 20,000 条。种子 202612311。留出期之前的搜索按 0 算。

## 4. 尝试次数、水平、判决

- **s = 2，j = 4，从严计入。** 之前三次：
  1. 2026-12-12 第四轮：在旧流程上单独加开发期紧缩夏普门槛 0.95–0.99，差值接近 0，区间跨 0（[记录](research-acceptance-without-user-targets-20261212.zh.md)；原文在提交 `fef90b995`）。旧流程用 20%/15% 目标，不是今天的规则，仍计入。
  2. 2026-12-19、12-20 的[三臂实验](dsr-closing-gate-experiment-20261219.zh.md)：登记过 0.5 / 0.9 / 0.95，两种结构都校准不成而停，没有算过差别；停在的读数里有开发期与留出期通过率，所以计入。
  3. 2026-12-31 的粗略模拟（正态、六种假设、没有校准，脚本 `rough.py` 在文末）：算过 0.75、0.90、0.95 与现在的通过率。
- 水平 a = 5% ÷ 2 ÷ 8 = 0.3125%。**判 PASS 要 1,600 个不同向量，只有 731 个，所以本次不可能 PASS**，只可能是 FAIL（95% 范围要 100 个向量）或 INCONCLUSIVE。仍然跑，是为了量出 U 的得失和 P 的代价，交所有者判断。
- **即使向量够，PASS 也不太可能**：第 2 条要求 P 的估计 ≥ 0。运行集合不变时，提高门槛只会把一个推荐变成没有推荐；P 只能靠路径不同（少跑邻点、多改规则）间接变高。**最可能的判决是 FAIL**：只要 U 的 95% 范围整体低于 0.02 且增益没有证实就是 FAIL。FAIL 只说明按 U 和 P 不值得改，不说明 0.5 最好。
- L = 0.02，w = 0.02，g 预期 0.03（来自同类总体上的旧实验）。P 的联合下端取 0.975 分位。
- `judge` 要求拟合已收敛、向量至少 100 个，抽取数与格子齐全；它不看 `fit.json` 的 `gate`（那是 #6584 的 800 个）。
- 两档若在总体上从不给出不同推荐，记 INCONCLUSIVE。
- 不测 0.95：粗略模拟里它与 0.90 同向，代价更大；多一档还要更多向量。

只报告、不判：推荐率、推荐里真实夏普 ≤ 0 的比例、没有真策略的线过开发期门槛的比例、有真策略的线仍有真策略过门槛的比例、运行数、每 100 个运行的 U。

## 5. 已经看过什么，预测

- 看过：粗略模拟的结果（两个否决年、相关 0.7：没本事的线 3.8% → 2.7% → 1.5%，真实夏普 1 的线 48% → 47% → 45%）；#6584 那次的全部拟合读数；上面 6 个系数。**没有看过**：本模型上任何一档与 `t50` 的差别。
- **预测**：两档都 FAIL。`t75` 的 ΔU 在 −0.005 至 +0.005，ΔP 在 −0.01 至 0；`t90` 的 ΔP 在 −0.03 至 −0.01。真实夏普 0.8 的格子损失最大。把握约七成。

## 6. 局限

- 只有 6 条线，4 条有留出期读数；拟合中各线平均水平的散布偏大（0.392 对 0.185），`late_hold` 偏低（0.049 对 1.351）。
- U、P 只看关线推荐。门槛还用于"可以关线"的提示和 Live 准入，误过在那里的代价不在内。
- Agent 会因为"过了"或"没过"改变研究方向、早停或多试；除邻点外没有模拟。
- 系数按线取中位，不按每个运行自己的值。模型里夏普的抽样误差没有乘这个系数（0.83–1.23），所以模型里的 0.75、0.90 不恰好是这两个把握。

## 7. 执行与脚本

4 个进程，`nice 15`，约 3 个核时，排队用本机的重活锁。脚本报错只修到能按本文运行，逐条写进结果。

**独立评审后改了**（没有跑过比较）：j 由 2 改为 4，补上漏掉的 12-12 与三臂两次；只有一个运行时不加标准误；第 4 节 PASS 的理由；补报告项。

sha256：mkgate.py `a4da641a39665bfe129b20a08ae52dd935cebb8455b0e7b70770b856f6f03e04`；gate_sim.py `312ae18f08b6da59a7c2e933544e1c6faebecb1fb1d6dfc1f6c2d447e3f1b468`；factor.py `e8d3a1020d2c6b1794048d19bc72140d3b972bc00b2badaafe6b98327bc63018`；factor.json `a88aa8e1b101a8e2b15c7ac9e21315d416533533877083842cbf598ca74dce87`；bar2_sim.py `684798bd94192244ab094e19811edf7fa78f3f781ebf58848dc2f0d283aeee42`；grid2_sim.py `6133fe0b9e6c3f3591b0f9ee2c53f1bc18e6810c1b46ecccea60d267a979b8e1`；ready_sim.py `44910056498a2ab9ddbecd1c820f83e8792741408d0062e7dfdb3aa973cfc71a`；euler_sim.py `80ac5b18596ad35e3b8b079a4930962df709cf5367a4cbe94b71e00434944b60`；history.json `3e44c49f82032c547e15cc3f83a13503d4c19959db3f7bed12699447d93f8947`；fit.json `d9ffab3417bbf013a4b4b391b313f7707e0c833dd572584f6940ae723351eafa`；vectors.npz `f36171ca20b17b3ab25d8b31574298d4aff1beca80bd94fd94607a96dcb98b17`。后七个与 [#6584 的记录](monotone-development-bar-20261229.zh.md)相同。

<details><summary>mkgate.py</summary>

```python
"""gate_sim.py from bar2_sim.py: the same lines, draws, surface, closing and judge; only the development threshold differs between the arms."""
t=open('bar2_sim.py').read()
def r(a,b,n=1):
    global t
    assert t.count(a)==n,(a,t.count(a)); t=t.replace(a,b)
t=t[t.index('import json, math'):]; t='''"""#5352: the development gate's threshold. Three processes on the calibrated model of grid2_sim (its lines, draws and surface unchanged):
  t50 the product's (deflated Sharpe >= 0.5: a Sharpe at the bar), t75 and t90 the same at 0.75 and 0.90: the bar plus z x the Sharpe's standard error,
  sqrt(365 / days x bracket), the bracket (skew, kurtosis, serial correlation) at its median over the ledger line's own runs (factor.py).
The threshold rules the plateau's neighbours too, as the product's does. Holdout and veto years are the product's in every arm.
usage: gate_sim.py run W STAGE PART PARTS OUT  (STAGE population | cells);  gate_sim.py judge W OUT...;  gate_sim.py smoke W"""
'''+t
a=t.index('def direct('); b=t.index('if __name__'); t=t[:a]+t[b:]
r('SEED = 202612298; MODES = ("cur", "ratchet", "leaders"); SETTINGS = 1; SAME = .9;','SEED = 202612311; MODES = ("t50", "t75", "t90"); THETA = dict(t50=.5, t75=.75, t90=.9); SETTINGS = 2;')
r('ATTEMPT = 4','ATTEMPT = 4')
r('"turned", "leaders", "stars"]','"dev_any", "margin", "stars"]')
i=t.index('        if mode == "ratchet"'); j=t.index('        bar[s] = now;'); t=t[:i]+t[j:]
r('''"""The bar after one registration: cur, on all runs; ratchet, never below an earlier one; leaders, on the runs unlike every earlier leader."""''','"""The bar after one registration: the product\'s, on all runs, plus the arm\'s margin; 0 in every arm while the line has one run, where the product has no reading."""')
r('now = Q.gate_of(*run[s].T)\n','now = Q.gate_of(*run[s].T) + margin * (run[s, 0] > 1)\n')
r('bar, lead, lrun, own = np.zeros(R), np.zeros((R, X), bool), np.zeros((R, 4)), np.zeros((R, X)); used','margin = S.ND.inv_cdf(THETA[mode]) * math.sqrt(S.YEAR / st["dev_days"] * st["bracket"]); bar = np.zeros(R); used')
r('bar[s] = now; own[s[:, None], slots] = now[:, None]','bar[s] = now')
r('out.update(bar=bar, own=own, grids=mid, leads=lrun[:, 0]); return out','out.update(bar=bar, margin=margin, grids=mid); return out')
r('        turned = (a & (L["dev"] < L["own"]) & (L["dev"] >= L["bar"][:, None])).sum(1)\n','')
r('turned, L["leads"], L["grids"]]','dev.any(1), np.full(len(k), L["margin"]), L["grids"]]')
r('def setup(W):\n    H = S.load(W);','def setup(W):\n    H = S.load(W); f = json.load(open(f"{W}/data/factor.json")); H = [dict(l, bracket=f[l["name"]]) for l in H]; MED.update(bracket=float(np.median(list(f.values()))));')
r('def setup(W)','MED = {}\ndef setup(W)')
r('cs = list(Q.cells(med).items())','cs = [(n, (dict(st, **MED), p)) for n, (st, p) in Q.cells(med).items()]')
r('    if cmd == "direct": return direct()\n','    if cmd == "smoke": return smoke(sys.argv[2])\n')
r('for ratchet against cur (s = 1); leaders read the same way, reported only and out of the verdict.','for t75 and t90 against t50.')
r('assert gates["gate"], "calibration gate not met: INCONCLUSIVE, no comparison"','assert gates["reached"] and gates["accepted"] >= 100, "too few vectors for a 95% range: INCONCLUSIVE, no comparison"')
i=t.index('    D0 = x'); j=t.index('    D = [x[:'); t=t[:i]+'''    D = [x[:, :, i, :, :2] - x[:, :, 0, :, :2] for i in range(1, len(MODES))]; differ = [bool((d != 0).any()) for d in D]; print("the arms differ on the population:", differ)
'''+t[t.index('; vms = [d.mean((1, 2)) for d in D]',j)+2:].replace('vms = [d.mean','    vms = [d.mean',1)
r('% (d["edge_line_passes_dev"] / max(d["edge_line"], 1e-9)))','% (d["edge_line_passes_dev"] / max(d["edge_line"], 1e-9)), "recommendations with a true Sharpe <= 0 %.3f" % (d["rec_true<=0"] / max(d["rec"], 1e-9)), "U per 100 runs %.4f" % (100 * d["U"] / d["runs"]))')
r('v = v if there else "INCONCLUSIVE"','v = v if differ[i - 1] else "INCONCLUSIVE"')
r('if __name__','''def smoke(W):
    """Correctness only, no reading of an arm: t50 is bar2_sim's cur bit for bit; every arm meets the same draws; the margin is the formula's."""
    import time, bar2_sim as B
    H, A, ps = setup(W); print("vectors", len(A), "lines", len(H), "columns", len(COLS))
    for i, j in ((0, 0), (5, 1), (11, 2)):
        key = [SEED, 99, i, j]; a, b = walk(H[j], ps[i], 40, key, "t50"), B.walk(H[j], ps[i], 40, key, "cur")
        print(H[j]["name"], "t50 equals cur:", all(np.array_equal(a[k], b[k]) for k in ("dev", "hold", "oos", "act", "veto", "bar")), "recommendation:", np.array_equal(closing(a)[0], B.closing(b)[0]))
        c = walk(H[j], ps[i], 40, key, "t90"); first = len(H[j]["episodes"][0]["x"]); print("  same first run in t90:", np.array_equal(a["dev"][:, :first], c["dev"][:, :first]), "margin", round(c["margin"], 4), "formula", round(S.ND.inv_cdf(.9) * math.sqrt(365 / H[j]["dev_days"] * H[j]["bracket"]), 4))
    t = time.time(); [job(l, ps[0], CHUNK, [SEED, 98, k]) for k, l in enumerate(H)]; u = time.time() - t; print("seconds for one vector at", CHUNK, "a line: %.1f; population %.1f core hours" % (u, u * PER / CHUNK * len(A) / 3600))


if __name__''')
open('gate_sim.py','w').write(t)
```

</details>

<details><summary>factor.py</summary>

```python
"""The variance bracket of the product's deflated Sharpe, (1 - skew SR + (kurt - 1)/4 SR^2) x serial, of each line's own development returns.
Run from the repository root: python factor.py W -> W/data/factor.json {line: median over its runs}. Development returns only; prints no gate outcome."""
import csv,json,statistics,sys
from collections import defaultdict
from datetime import datetime,timezone
import numpy as np
from report import measures
csv.field_size_limit(10**9); W=sys.argv[1]; out={}
day=lambda s:datetime.fromisoformat(s.strip()[:10]).replace(tzinfo=timezone.utc).timestamp()*1e9
names={l["name"] for l in json.load(open(f"{W}/data/history.json"))}
for g in("v04","v08"):
    rd=lambda n:list(csv.DictReader(open(f"{W}/data/{g}.{n}.csv"))); ret=defaultdict(dict)
    for r in rd("ret"): ret[r["trial_id"]][int(r["ts_event_ns"])]=float(r["native_return"])
    tr=[t for t in rd("trials") if t["purpose"]=="research"]
    for l in rd("lines"):
        if l["name"] not in names: continue
        b=[]
        for t in tr:
            if t["line_id"]!=l["line_id"]: continue
            x=np.array([v for k,v in sorted(ret[t["trial_id"]].items()) if day(t["s"])<=k<day(t["e"])])
            if len(x)<100 or x.std()==0: continue
            q=measures.serial_factor(x.tolist())
            if q is None: continue
            c=x-x.mean(); s=c.std(); sr=x.mean()/x.std(ddof=1); b.append((1-(c**3).mean()/s**3*sr+((c**4).mean()/s**4-1)/4*sr**2)*q)
        out[l["name"]]=float(np.median(b)); print(l["name"],len(b),"bracket quantiles",np.quantile(b,[.1,.5,.9]).round(3).tolist())
json.dump(out,open(f"{W}/data/factor.json","w"),indent=1)
```

</details>

<details><summary>rough.py</summary>

```python
"""Exploratory only: joint pass rate of the line's recommended candidate (best development Sharpe) through the three gates.
Annual Sharpe estimates ~ N(true, 1/years), equicorrelated rho; normal iid days; 3y dev, 2y holdout, V whole veto years, vol 20%."""
import numpy as np
from statistics import NormalDist
nd=NormalDist(); g=0.5772156649
def sr0(n,var):
    if n<=1: return np.zeros_like(var)
    return np.maximum(0,np.sqrt(var)*((1-g)*nd.inv_cdf(1-1/n)+g*nd.inv_cdf(1-1/(n*np.e))))
def est(r,L,K,true,yrs,rho,spread_noise=None):
    c=r.standard_normal((L,1)); e=r.standard_normal((L,K))
    return true+(np.sqrt(rho)*c+np.sqrt(1-rho)*e)/np.sqrt(yrs)
def run(S,K,rho,V,prior,part,L=200000,seed=1):
    r=np.random.default_rng(seed)
    dev=est(r,L,K,S,3,rho); hold=est(r,L,K,S,2,rho); vet=np.stack([est(r,L,K,S,1,rho) for _ in range(V)],0)
    i=dev.argmax(1); a=np.arange(L)
    neff=K/(1+(K-1)*rho**2)
    d=(dev[a,i]-sr0(neff,dev.var(1,ddof=1)))*np.sqrt(3)
    top=np.argsort(-dev,1)[:,:part]; h_all=np.take_along_axis(hold,top,1); hv=h_all.var(1,ddof=1)
    h=(hold[a,i]-sr0(part+prior,hv))*np.sqrt(2); h1=hold[a,i]*np.sqrt(2)
    v=(vet[:,a,i]>=0.10).all(0)
    z=lambda p: nd.inv_cdf(p)
    D=d>=0; 
    return {"dev .5":D.mean(),"veto":v.mean(),"hold .5":(h>=0).mean(),
      "NOW .5/.5":(D&v&(h>=0)).mean(),"hold .75":(D&v&(h>=z(.75))).mean(),"hold .90":(D&v&(h>=z(.90))).mean(),"hold .95":(D&v&(h>=z(.95))).mean(),
      "dev .75":((d>=z(.75))&v&(h>=0)).mean(),"dev .90":((d>=z(.90))&v&(h>=0)).mean(),"dev.95+hold.5":((d>=z(.95))&v&(h>=0)).mean()}
for V in (1,2):
  for rho,prior in ((.7,0),(.7,300),(0.3,0)):
    print(f"\nV={V} rho={rho} prior={prior} K=40 participants=10")
    for S in (0,.5,1,1.5,2):
        o=run(S,40,rho,V,prior,10); print(f"S={S:<4}"+" ".join(f"{k}:{100*x:5.1f}" for k,x in o.items()))
```

</details>
