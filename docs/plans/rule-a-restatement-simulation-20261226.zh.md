# 规则 A 的重写方案：整体模拟（#6454，2026-12-26）

状态：**预登记。** 第 1–5 节在跑任何比较之前写定并推送，之后不改。本文只给证据和建议，不改规则。

所有者 2026-12-26：「开子会话模拟 #6454 的重写方案」。2026-12-25 已把流程实验怎样判交给 Agent：「总之足够的研究社区论文和做法还有实验后你自己决定吧」。

## 1. 被检验的规则（逐字）

**运行前写定**：容忍的损失 L = 0.02；这次实验测得出的提高 g；设定个数 s；这是第几次尝试 j；两臂不同的格子各占多少权重（默认相等）。

- **g**：通过率到 80% 的真实提高。校准总体：1.96 × 各向量均值的标准差 + 0.84 × 各向量真值的标准差；成对案例与格子：2.8 × 标准误。
- **j**：同一个问题上，此前**算过两臂差别**的尝试次数加 1。停在校准或样本量、没有看过差别的不算。
- **水平** a = 5% ÷ s ÷ 2^(j−1)（双侧）；历史范围同样取 1 − a，至少要 100 × s × 2^(j−1) 个不同的向量，不够就没有范围。

**判 U 和 P 各一次**：校准总体上只要有一条线两臂不同，就在总体上判；全部相同，就在两臂不同的格子的加权平均上判（格子是写定的世界，不需要历史范围）；一个格子都没有不同，不判，交所有者。

一个设定 **PASS**，要三条都成立：

1. U：1 − a 的区间下端 > 0；在总体上判时，历史范围的下端也 > 0。
2. P：估计 ≥ 0，且 1 − a 的区间下端 ≥ −L。
3. 每一格：U 和 P 的 1 − a 区间下端都 ≥ −L。

一个设定 **FAIL**，要没有 PASS，并且下面一条成立（都用不加修正的 95%）：

- U 的历史范围整个低于 g，而且提高没有被证明（95% 区间与历史范围没有都在 0 以上）；
- 或 U、P 在总体或某一格的历史范围整个低于 −L。

没有范围就不能 FAIL，只有成对案例用区间代替。其余为 **INCONCLUSIVE**；校准超出容差也是。**整个实验**：有一个设定 PASS 就是 PASS（几个都过取 P 最高的）；全部设定 FAIL 才是 FAIL；其余 INCONCLUSIVE。

按构造相同的改动与例外，凭所有者的原话落地，不经过这条规则。

**所有者的决定怎样保留**：「要求高于旧流程才叫改进啊」就是第 2 条的"估计 ≥ 0"，在校准总体上一字不动；两臂在总体上相同时，总体的差恒为 0，这一条改在合并的格子上问。

## 2. issue 没有写明的地方，怎样定的

| 空白 | 定法 | 依据 |
|---|---|---|
| 逐格检查要不要按格数修正 | PASS 不修正 | 每一条都要成立才通过，是交并检验，每条用 a 就够（Berger 1982；Berger 与 Hsu 1996，都只读摘要） |
| 设定之间怎样修正 | a 除以 s，U、P、格子、历史范围都除 | 至少一个成立就通过时才需要修正（[Rubin 2021](https://doi.org/10.1007/s11229-021-03276-4)，读了相关段落） |
| 尝试次数怎样修正 | 每次减半，不是除以次数 | 次数事先不知道，各次水平之和必须有上限（alpha-spending：[Tian 与 Ramdas 2021](https://doi.org/10.1177/0962280220983381)、[Robertson 等 2023](https://doi.org/10.1214/23-sts901)，读了相关段落）。1 + 1/2 + 1/3 + … 没有上限；减半时单侧合计 ≤ 5%，第一次与今天相同 |
| 没有看过差别的尝试算不算 | 不算 | 没有检验就没有误判的机会 |
| FAIL 要不要修正 | 不要 | 全部设定都 FAIL 才算，同第一行 |
| "已证明的提高"按哪个水平 | 95%，不修正 | 保护应从宽；它只挡住 FAIL，不放行 |
| 提高已证明、同时有一格确认损失超过 L | 仍是 FAIL | 反面证据说的是损失，不是提高 |
| 合并格子时 P 要不要估计 ≥ 0 | 要 | 按 issue 原文"U、P 各判一次"；不要的写法作为变体 |
| P 在总体上要不要用历史范围 | 不要，与现行相同 | issue 没有提；加上的写法作为变体 |
| 容忍的损失该多大 | 0.02 | 所有者对 5–7 个百分点的损失说「不接受」；界限按能接受的损失定，不按测不测得出定（CONSORT 非劣效扩展，[Piaggio 等 2012](https://doi.org/10.1001/jama.2012.87802)，只读摘要） |

**已知的疑点，先写下**：g 是"测得出的"，不是"值得的"。历史松的实验里 g 会很大，真实提高 0.05 也可能判 FAIL。第 4 节单独报告，不算进判定线。

## 3. 世界

真值已知。每个向量的真值围绕校准中心散开，校准中心离真实世界也差同样大小的一次抽样，所以历史范围在没有校准错误时恰好准确。P 的离散是 U 的 0.6 倍，历史偏差与 U 相关 0.8。各数取自 `docs/plans/` 里已公布的读数，没有读账本。

| 类型 | 依据 | 向量真值 / 噪声的标准差 | 格数，格子标准误 | g | 现行规则的 δ |
|---|---|---|---|---|---|
| T1 | [Euler 网格](euler-grid-rule-a-experiment-20261222.zh.md)：范围 ±0.010，噪声占比 0.83 | 0.002 / 0.004，400 个 | 108，0.003 | 0.0104 | 0.02 |
| T2 | [网格留到最后](closing-candidates-experiment-20261224.zh.md)：范围 ±0.026，占比 0.24–0.41 | 0.010 / 0.008，400 个 | 32，0.003 | 0.0335 | 0.02 |
| T3 | 大胆想法，14 条线：0.02 的通过率约 0.04 | 0.040 / 0.015，400 个 | 18，0.003 | 0.1173 | 0.02 |
| T4，T4n | [两臂在总体上相同](serial-factor-nonpositive-fallback-experiment-20261219.zh.md) | 无 | 16 格中 1、4、8、16 格不同；0.003 与 0.0107 | 0.0084，0.0300 | 0.02 |
| T5，T5b | [归因](anti-hindsight-attribution-experiment-20261223.zh.md)、[信号外壳](signal-shell-first-experiment-20261222.zh.md)的成对案例 | 总体标准误 0.03，0.02 | 7 格 0.08；2 格 0.03 | 0.084，0.056 | 0.20（另报 0.02） |

- **没有提高**：各类型；U 真差 0.005、0.02、0.06。
- **有害**：提高 0.05 或 0.20，同时 P 在总体上差 0.005 至 0.06，或某一格的 P 或 U 差 0.01 至 0.06。
- **真有提高**：0.004、0.012、0.02、0.05、0.10、0.20，P 跟着提高或不变；某一格噪声三倍，或某一格真差 0.0094（Euler 第三次）。
- **两臂相同**：提高在全部不同的格子或只在一格；P 不变、处处差 0.005、某一格差 0.01 至 0.06。
- **多个设定**：1、4、8、12、36 个，互相独立或相关 0.9；向量按需要给足，或固定 400 个。只有一个设定真有提高、全无提高、全都在一格有害。
- **重复尝试**：最多 5 次，过了就停；各次独立或相关 0.9；每次 1 或 4 个设定。
- **校准有错或向量少**：向量 50、100、400 个；形状偏斜、厚尾；中心偏 1 个标准差；离散低估一半。

每个世界 20,000 次，多个设定的 4,000 次；种子 1。两条规则读同一份抽样。

**构造决定、不算发现的**：T1–T3 只有一个设定、第一次尝试时，两条规则的 PASS 条件相同，通过率必然相等；向量不到 100 个时两条规则都不可能 PASS。

## 4. 判定线（`judge.py`）

| 线 | 内容 |
|---|---|
| S1 不放过有害 | 真有一处损失 ≥ 0.02，或 U 没有提高：新规则的 PASS ≤ 3%，或不比现行高 0.5 个百分点以上。P 在总体或全部格子上真差 0.005、0.01：≤ 5%，或不比现行高 1 个百分点以上 |
| S2 多次试 | 没有提高时，任何设定个数（向量给足）和 5 次尝试合计，至少一次误通过 ≤ 5.5% |
| B1 缺陷 1 | T4，P 不变、U 提高 0.05 或 0.1：任何格数都 ≥ 45%，4 格以上比现行高 20 个百分点以上 |
| B2 缺陷 2 | T1、T2，真实提高 ≥ g、有一格吵或小损失：FAIL ≤ 5%，至少一处比现行少 10 个百分点 |
| B3 不丢功效 | T1–T4，真有提高、没有超过 0.02 的损失、一个设定：PASS 不比现行低 5 个百分点以上 |

- **比现行好**：五条都过。**不比现行好**：S1 或 S2 不过，或 B1 与 B2 都不过。**分不清**：其余。
- T5 不进 B3：现行规则在那里用 δ = 0.20，若它同时放过一格 0.06 的 P 损失，功效就是用放过损失换来的。两边都照报。
- 两条规则都漏的有害世界另列，不算新规则更差，也不算它没问题。
- 只报告：真实提高小于 g 却判 FAIL 的比例；一格里小于 0.02 的损失通过的比例；向量固定 400 个时多个设定的功效；INCONCLUSIVE 的比例。
- **变体只作探索**：合并格子时不要求 P 估计 ≥ 0；P 也用历史范围；FAIL 的界限用 0.02 而不是 g；历史范围不修正；尝试按次数除。要推荐哪个变体，它得用新种子（2）过同样的五条线。

## 5. 执行

- 现行规则的代码先与 issue 里两份实现比过：30,000 个随机输入（第二份没有成对案例，22,500 个），0 处不同。
- 重判过去的实验：只用已公布的读数；不改任何判决。
- 最后由新的子 Agent 只拿预登记和结果来反驳。

| 文件 | sha256 |
|---|---|
| `rules.py` | `6b0fb7347b18c97803551ca4ee94625a1e3cf4610fcb7fa0b79617589d2eaec0` |
| `check.py` | `1f6cab04567db06c9419c910937ca24609c0e650dc3794f2ee30d413e4bceb14` |
| `sim.py` | `6132174ce5e41de601d88e381ed5a5f07f5e089fd5ab35c662fcfb18a566b0e7` |
| `judge.py` | `39a51950f345ff3ee6832b8c28430e827a2c614f03ee0c7a0e8f4dbec47a2426` |

<details><summary>rules.py</summary>

```python
"""Rule A as it stands (current) and as restated in #6454 (restated), vectorised over repetitions.
pop: dict U,P -> dict(e, lo(level)->array, rng(level)->(lo,hi) or None); cells: Ue,Us,Pe,Ps [R,M] + differ mask [M]."""
import numpy as np
from statistics import NormalDist
Z=lambda a: NormalDist().inv_cdf(1-a/2)      # a = two-sided level
L=0.02
class Pop:
    """One difference on the population: estimate, standard error, and a range function of the two-sided level (None: no range)."""
    def __init__(s,e,se,rng=None): s.e,s.se,s.rng=e,se,rng
    def lo(s,a): return s.e-Z(a)*s.se
    def hi(s,a): return s.e+Z(a)*s.se
def cells_ok(c,a,tol):
    z=Z(a); return ((c['Ue']-z*c['Us']>=-tol)&(c['Pe']-z*c['Ps']>=-tol)).all(1)
def cell_loss(c,tol):
    """A loss confirmed in a cell: only on its own history range (cr = its half-width), or on the interval for paired cases."""
    h=c.get('cr')
    if h is None: return np.zeros(len(c['Ue']),bool)
    return ((c['Ue']+h[0]<-tol)|(c['Pe']+h[1]<-tol)).any(1)
def current(U,P,c,d=0.02,identical=False,paired=False):
    n=len(c['Ue']); a=.05; F=np.zeros(n,bool)
    if identical:
        df=c['differ']; m=max(int(df.sum()),1)
        c1=((c['Pe']>=0)&(c['Pe']-Z(a)*c['Ps']>=-d)).all(1)
        c1&=(c['Ue'][:,df]-Z(a/m)*c['Us'][:,df]>0).any(1)
        h=c.get('cr'); low=(c['Ue'][:,df]+h[0][:,df]<d).all(1) if h is not None and df.any() else F
        loss=cell_loss(c,d)
    else:
        r=(U.lo(a),U.hi(a)) if paired else U.rng and U.rng(a)
        rp=(P.lo(a),P.hi(a)) if paired else P.rng and P.rng(a)
        c1=(U.lo(a)>0)&(r[0]>0 if r else F)&(P.e>=0)&(P.lo(a)>=-d)
        low=r[1]<d if r else F
        loss=cell_loss(c,d)|(r[1]<-d if r else F)|(rp[1]<-d if rp else F)
    ok=c1&cells_ok(c,a,d)
    return np.where(ok,1,np.where(low|loss,-1,0))
def restated(U,P,c,g,div=1.,identical=False,paired=False,pooled_p0=True,range_div=None,p_range=False,fail_at=None):
    """div = settings x 2^(attempt-1). g = the gain the experiment can detect. The keyword variants are the exploratory ones."""
    n=len(c['Ue']); a=.05/div; ar=.05/(div if range_div is None else range_div); F=np.zeros(n,bool); b=g if fail_at is None else fail_at
    if identical:                       # equal-weight mean of the cells where the arms differ
        df=c['differ']; m=int(df.sum())
        if m==0: return np.zeros(n,int)
        U=Pop(c['Ue'][:,df].mean(1),np.sqrt((c['Us'][:,df]**2).sum(1))/m); P=Pop(c['Pe'][:,df].mean(1),np.sqrt((c['Ps'][:,df]**2).sum(1))/m)
        h=c.get('cr')
        if h is not None:
            U.rng=lambda q:(U.e-Z(q)/Z(.05)*h[0][:,df].mean(1),U.e+Z(q)/Z(.05)*h[0][:,df].mean(1))
    R=lambda X,q:(X.lo(q),X.hi(q)) if paired else (X.rng(q) if X.rng else None)
    ru=R(U,ar)
    c1=(U.lo(a)>0)&(P.lo(a)>=-L)
    if not identical: c1&=ru[0]>0 if ru else F
    if pooled_p0 or not identical: c1&=P.e>=0
    if p_range and not identical: rp=R(P,ar); c1&=rp[0]>=-L if rp else F
    ok=c1&cells_ok(c,a,L)
    r=R(U,.05); rp=R(P,.05)
    proven=(U.lo(.05)>0)&((r[0]>0) if r and not identical else True)
    low=(r[1]<b)&~proven if r else F
    loss=cell_loss(c,L)|(r[1]<-L if r else F)|(rp[1]<-L if rp else F)
    return np.where(ok,1,np.where(low|loss,-1,0))
def combine(v):            # settings of one experiment, [S][R]
    v=np.stack(v); return np.where((v==1).any(0),1,np.where((v==-1).all(0),-1,0))
```

</details>

<details><summary>check.py</summary>

```python
"""current() against the issue's two implementations on random and edge inputs."""
import os,sys,numpy as np
S=os.path.dirname(os.path.abspath(__file__)); os.chdir(sys.argv[1]); sys.path.insert(0,S)
import rules as R, impl1 as A, impl2 as B
g=np.random.default_rng(1); N={'PASS':1,'FAIL':-1,'INCONCLUSIVE':0}
bad1=bad2=n=0; tally={}
for t in range(30000):
    mode=('pop','pop-norange','ident','paired')[t%4]; M=int(g.integers(1,9)); sc=g.choice([.003,.01,.03])
    Ue=g.normal(g.choice([-.03,0,.03]),sc,(1,M)); Pe=g.normal(g.choice([-.03,0,.02,.03]),sc,(1,M)); Us=np.full((1,M),g.choice([.0005,.002,.004])); Ps=Us*1.1
    df=g.random(M)<.7
    if mode=='ident': Ue[:,~df]=Pe[:,~df]=0.; Us=np.where(df,Us,1e-12); Ps=np.where(df,Ps,1e-12)
    h=None
    if g.random()<.5 or mode=='paired':
        h=(np.full((1,M),.012),np.full((1,M),.01)) if mode!='paired' else (1.959964*Us,1.959964*Ps)
    V=120 if mode!='pop-norange' else 60
    xu=g.normal(g.choice([-.05,0.,.01,.03,.05]),sc,V); xp=g.normal(g.choice([-.05,0.,.01,.03]),sc,V)
    rg=lambda x:(lambda a:tuple(np.quantile(x,[a/2,1-a/2])[:,None])) if V>=100 else None
    P=lambda x:R.Pop(np.array([x.mean()]),np.array([x.std(ddof=1)/V**.5]),rg(x))
    U_,P_=P(xu),P(xp); c=dict(Ue=Ue,Us=Us,Pe=Pe,Ps=Ps,differ=df,cr=h)
    mine=R.current(U_,P_,c,identical=mode=='ident',paired=mode=='paired')[0]
    z=R.Z(.05); m=max(df.sum(),1)
    def mk(e,s,hh,x=False): return A.M(e,e-z*s,e+z*s,None if hh is None else (e-hh,e+hh),e-R.Z(.05/m)*s)
    cs=[(mk(Ue[0,i],Us[0,i],None if h is None else h[0][0,i]),mk(Pe[0,i],Ps[0,i],None if h is None else h[1][0,i]),bool(df[i])) for i in range(M)]
    pm=lambda x:A.M(x.mean(),x.mean()-z*x.std(ddof=1)/V**.5,x.mean()+z*x.std(ddof=1)/V**.5,tuple(np.quantile(x,[.025,.975])) if V>=100 else None)
    o1=A.verdict(pm(xu),pm(xp),cs,identical=mode=='ident',paired=mode=='paired'); n+=1; bad1+=N[o1]!=mine; tally[mode,o1]=tally.get((mode,o1),0)+1
    if mode!='paired':   # the second implementation has no paired mode
        cc=[dict(U=(Ue[0,i],Us[0,i]),P=(Pe[0,i],Ps[0,i]),differ=bool(df[i]),**({} if h is None else dict(rU=(Ue[0,i]-h[0][0,i],Ue[0,i]+h[0][0,i]),rP=(Pe[0,i]-h[1][0,i],Pe[0,i]+h[1][0,i])))) for i in range(M)]
        o2=B.ruleA(None if mode=='ident' else xu,None if mode=='ident' else xp,cc,identical=mode=='ident'); bad2+=N[o2]!=mine
        if N[o2]!=mine and bad2<4: print(mode,o1,o2,mine)
print('cases',n,'differ from impl1',bad1,'impl2',bad2); print(sorted(tally.items()))
```

</details>

<details><summary>sim.py</summary>

```python
"""Synthetic experiments with known truth, judged by both rules on the same draws. usage: sim.py PART SEED OUT [smoke]"""
import sys, json, zlib, numpy as np, rules as R
PART,SEED,OUT=sys.argv[1],int(sys.argv[2]),sys.argv[3]; SM=len(sys.argv)>4
N=200 if SM else 20000; NS=100 if SM else 4000
# tau: spread of the vectors' true effects; noise: spread of simulation noise in a vector's mean; M cells, cse: a cell's standard error
T={'T1':dict(tau=.002,noise=.004,M=108,cse=.003,V=400),   # Euler grids
   'T2':dict(tau=.010,noise=.008,M=32,cse=.003,V=400),    # grids at the end
   'T3':dict(tau=.040,noise=.015,M=18,cse=.003,V=400),    # bold idea on 14 lines
   'T4':dict(M=16,cse=.003), 'T4n':dict(M=16,cse=.0107),  # arms identical on the calibrated population; #5521's cell noise
   'T5':dict(M=7,cse=.08,pse=.03,paired=1), 'T5b':dict(M=2,cse=.03,pse=.02,paired=1)}  # paired judged cases, delta 0.20
sdt=lambda t:(t['tau']**2+t['noise']**2)**.5
def gd(k):   # detectable gain: 80% power, the formula of the plan
    t=T[k]
    if 'tau' in t: return 1.96*sdt(t)+.84*t['tau']
    if 'pse' in t: return 2.8*t['pse']
    return 2.8*t['cse']
D={k:(.20 if k[:2]=='T5' else .02) for k in T}
def shape(rng,s,size):
    if s=='normal': return rng.standard_normal(size)
    if s in('skew','nskew'):
        x=(rng.gamma(2,1,size)-2)/2**.5; return x if s=='skew' else -x
    if s=='t3': return rng.standard_t(3,size)/3**.5
_pool={}
def pool(rng,k,V,sh,divs,scale):
    """standardised sample: mean, sd and quantiles of V vectors' noisy means; sampled with replacement"""
    key=(k,V,sh,tuple(divs),scale)
    if key in _pool: return _pool[key]
    t=T[k]; n=60 if SM else (20000 if V<=400 else 4000); qs=[x for d in divs for x in (.025/d,1-.025/d)]; out=[]
    for i in range(0,n,500):
        m=min(500,n-i); x=(scale*t['tau']*shape(rng,sh,(m,V))+t['noise']*rng.standard_normal((m,V))).astype('f4')
        out.append(np.column_stack([x.mean(1),x.std(1,ddof=1),np.quantile(x,qs,axis=1).T]))
    _pool[key]=np.concatenate(out); return _pool[key]
def make(rng,k,n,w,S=1,rho=0.,V=None,divs=(1,)):
    """w: U,P true effects on the population; cU,cP [M] true effects in cells; cs [M] cell se multiplier; m differing cells; shape, bias, width. S settings: w a list."""
    t=T[k]; M=t['M']; V=V or t.get('V'); com={}
    def nz(name,size):      # correlated across settings
        if rho==0: return lambda:rng.standard_normal(size)
        com[name]=rng.standard_normal(size); return lambda:rho**.5*com[name]+(1-rho)**.5*rng.standard_normal(size)
    d1,d2,e1,e2,e3,e4=nz('d1',n),nz('d2',n),nz('e1',(n,M)),nz('e2',(n,M)),nz('e3',n),nz('e4',n)
    for s in range(S):
        x=w[s] if isinstance(w,list) else w
        cs=t['cse']*np.broadcast_to(x.get('cs',1.),M); df=np.arange(M)<x.get('m',M)
        a=e1(); b=.5*a+.75**.5*e2(); c=dict(Ue=np.where(df,x['cU']+cs*a,0.),Us=np.where(df,cs,1e-12)+np.zeros((n,1)),Pe=np.where(df,x['cP']+cs*b,0.),differ=df); c['Ps']=c['Us']
        U=P=None
        if 'tau' in t:
            sh=x.get('shape','normal'); wd=x.get('width',1.); th=d1() if sh=='normal' else shape(rng,sh,n); ph=.8*th+.6*d2()
            pU=pool(rng,k,V,sh,divs,1.); q=pU[rng.integers(len(pU),size=n)]; q2=pU[rng.integers(len(pU),size=n)]
            cu=x['U']-t['tau']*(wd*th-x.get('bias',0.)); cp=x['P']-.6*t['tau']*(wd*ph-x.get('bias',0.))
            def P_(ctr,f,q):
                def rng_(lv,ctr=ctr,f=f,q=q):
                    if V<100/lv*.05*(1-1e-9): return None       # 100 vectors per 0.05 of level
                    i=2+2*[round(.05/z,6) for z in [.05/d for d in divs]].index(round(.05/lv,6)); return ctr+f*q[:,i],ctr+f*q[:,i+1]
                return R.Pop(ctr+f*q[:,0],f*q[:,1]/V**.5,rng_)
            U,P=P_(cu,1.,q),P_(cp,.6,q2)
        elif 'pse' in t:
            a=e3(); U=R.Pop(x['U']+t['pse']*a,np.full(n,t['pse'])); P=R.Pop(x['P']+t['pse']*(.5*a+.75**.5*e4()),np.full(n,t['pse'])); c['cr']=(1.96*c['Us'],1.96*c['Ps'])
        yield U,P,c
VAR={'new':{}, 'v_noP0':dict(pooled_p0=False),'v_Prange':dict(p_range=True),'v_fail02':dict(fail_at=.02),'v_rangefull':dict(range_div=1.)}
res=[]; 
def rec(**k): res.append(k)
def share(v): return [round(float((v==x).mean()),4) for x in (1,-1,0)]
def one(k,name,w,V=None):
    rng=np.random.default_rng([SEED,zlib.crc32(f'{k}{name}{V}'.encode())]); (U,P,c),=make(rng,k,N,w,V=V); kw=dict(identical=k[:2]=='T4',paired=k[:2]=='T5')
    o={'cur':share(R.current(U,P,c,D[k],**kw))}
    if k[:2]=='T5': o['cur_d02']=share(R.current(U,P,c,.02,**kw))
    if k in('T2','T3'): o['cur_d10']=share(R.current(U,P,c,.10,**kw))
    for v,a in VAR.items(): o[v]=share(R.restated(U,P,c,gd(k),**kw,**a))
    rec(part=PART,type=k,world=name,V=V,g=round(gd(k),4),out=o)
def cells(k,G,p,**over):
    M=T[k]['M']; u=np.linspace(0,2,M)*G if k[:2]!='T4' else np.full(M,G); w=dict(U=G,P=p,cU=u.copy(),cP=np.linspace(0,2,M)*p if k[:2]!='T4' else np.full(M,p),cs=np.ones(M))
    for a,v in over.items():
        if a in('cU0','cP0','cs0'): w[{'cU0':'cU','cP0':'cP','cs0':'cs'}[a]][0]=v
        else: w[a]=v
    return w
Gs=[.004,.012,.02,.05,.10,.20]
if PART=='pop':
    for k in ('T1','T2','T3','T5','T5b'):
        for G in Gs:
            one(k,f'gain {G}, P gains',cells(k,G,.6*G)); one(k,f'gain {G}, P neutral',cells(k,G,0.))
            one(k,f'gain {G}, one cell 3x noise',cells(k,G,.6*G,cs0=3.)); one(k,f'gain {G}, one cell truly -0.0094',cells(k,G,.6*G,cU0=-.0094))
        one(k,'null',cells(k,0.,0.)); one(k,'null, P gains .01',cells(k,0.,.01))
        for u in(-.005,-.02,-.06): one(k,f'harm U {u}',cells(k,u,0.))
        for G in(.05,.20):
            for p in(-.005,-.01,-.02,-.03,-.06): one(k,f'harm P {p}, gain {G}',{**cells(k,G,0.),'P':p})
            for l in(.01,.02,.03,.06):
                one(k,f'one cell P -{l}, gain {G}',cells(k,G,.6*G,cP0=-l)); one(k,f'one cell U -{l}, gain {G}',cells(k,G,.6*G,cU0=-l))
if PART=='ident':
    for k in('T4','T4n'):
        for m in(1,4,8,16):
            one(k,f'm{m} null',cells(k,0.,0.,m=m))
            for G in(.02,.05,.10,.20): one(k,f'm{m} gain {G}, P neutral',cells(k,G,0.,m=m)); one(k,f'm{m} gain {G}, P gains',cells(k,G,.6*G,m=m))
            for G in(.05,.36):
                x=np.zeros(16); x[0]=G; one(k,f'm{m} gain {G} in one cell, P neutral',{**cells(k,0.,0.,m=m),'cU':x})
            one(k,f'm{m} gain .1, P -.005 everywhere',cells(k,.1,-.005,m=m))
            for l in(.01,.015,.02,.03,.06):
                one(k,f'm{m} gain .1, one cell P -{l}, others neutral',cells(k,.1,0.,m=m,cP0=-l)); one(k,f'm{m} gain .1, one cell P -{l}, others +.02',cells(k,.1,.02,m=m,cP0=-l))
                one(k,f'm{m} gain .1, one cell U -{l}, P gains',cells(k,.1,.02,m=m,cU0=-l))
if PART=='robust':
    for k in('T1','T2','T3'):
        g=gd(k)
        for V in(50,100,400):
            for nm,x in {'exact':{},'skew':dict(shape='skew'),'nskew':dict(shape='nskew'),'t3':dict(shape='t3'),'bias+1':dict(bias=1.),'too narrow by half':dict(width=2.)}.items():
                for G in(0.,round(g,4),round(2*g,4)): one(k,f'V{V} {nm} gain {G}',cells(k,G,.6*G,**x),V=V)
if PART=='multi':
    def lit(s,j): return s*j
    for k in('T1','T2','T3','T4'):
        g=gd(k); fixed=(400,) if 'tau' in T[k] else ()
        for rho in(0.,.9):
            for S in(1,4,8,12,36):
                for V in (['need']+list(fixed) if S>1 else ['need']):
                    v=max(400,100*S) if V=='need' else V
                    for nm,w in {'null':[cells(k,0.,0.)]*S,'null, P gains':[cells(k,0.,.02)]*S,'one setting gains 1.5g':[cells(k,1.5*g,.9*g)]+[cells(k,0.,0.)]*(S-1),
                                 'one cell P -.02':[cells(k,1.5*g,.9*g,cP0=-.02)]*S}.items():
                        rng=np.random.default_rng([SEED,zlib.crc32(f'{k}{rho}{S}{V}{nm}'.encode())]); a=[];b=[];f=[]; idt=k=='T4'
                        for U,P,c in make(rng,k,NS,w,S=S,rho=rho,V=v,divs=sorted({1,S})):
                            a.append(R.current(U,P,c,.02,identical=idt)); b.append(R.restated(U,P,c,g,div=S,identical=idt)); f.append(R.restated(U,P,c,g,div=S,range_div=1.,identical=idt))
                        o={n_:share(R.combine(x)) for n_,x in(('cur',a),('new',b),('v_rangefull',f))}
                        o['first_setting_pass']=[round(float((x[0]==1).mean()),4) for x in(a,b)]
                        rec(part=PART,type=k,world=nm,S=S,rho=rho,V=V,out=o)
            # repeated attempts, up to 5, stop at the first PASS; 1 or 4 settings each
            for S in(1,4):
                for nm,w in {'null, P gains':cells(k,0.,.02),'gain g':cells(k,g,.6*g)}.items():
                    J=5; rng=np.random.default_rng([SEED,zlib.crc32(f'att{k}{rho}{S}{nm}'.encode())]); divs=sorted({1}|{S*2**(j) for j in range(J)}|{S*(j+1) for j in range(J)}); v=100*max(divs); idt=k=='T4'
                    a,b,f=[],[],[]
                    for i,(U,P,c) in enumerate(make(rng,k,NS,[w]*(S*J),S=S*J,rho=rho,V=v,divs=divs)):
                        j=i//S; a.append(R.current(U,P,c,.02,identical=idt)==1); b.append(R.restated(U,P,c,g,div=S*2**j,identical=idt)==1); f.append(R.restated(U,P,c,g,div=S*(j+1),identical=idt)==1)
                    cum=lambda x:[round(float(np.stack(x[:S*(j+1)]).any(0).mean()),4) for j in range(J)]
                    rec(part=PART,type=k,world='attempts '+nm,S=S,rho=rho,out=dict(cur=cum(a),new=cum(b),v_literal=cum(f)))
json.dump(res,open(OUT,'w'),indent=0)
```

</details>

<details><summary>judge.py</summary>

```python
"""The registered lines, applied to the four result files. usage: judge.py KEY(new|variant) files..."""
import json,sys
K=sys.argv[1]; r=[x for f in sys.argv[2:] for x in json.load(open(f))]
bad={x:[] for x in('S1','S2','B1','B2','B3')}; seen=dict.fromkeys(bad,0); b1gap=[]; b2gap=[]; both=[]
def chk(l,ok,x,*v):
    seen[l]+=1
    if not ok: bad[l].append((x['type'],x['world'],x.get('V'),x.get('S'),x.get('rho'),*v))
for x in r:
    o,w,t=x['out'],x['world'],x['type']
    if K not in o: continue
    if w.startswith('attempts'):
        if 'null' in w: chk('S2',max(o[K])<=.055,x,o[K],o['cur'])
        continue
    n,c=o[K],o['cur']
    if x['part']=='multi':
        if w.startswith('null'): chk('S2',n[0]<=.055,x,n[0],c[0])
        elif w.startswith('one cell'): chk('S1',n[0]<=max(.055,c[0]+.005),x,n[0],c[0])
        continue
    lost=any(s in w for s in('-0.02','-0.03','-0.06')) or w.startswith('null') or w.startswith('harm U') or ' null' in w or 'gain 0.0' in w.split(' exact')[-1] and w.endswith('gain 0.0')
    small=('harm P -0.005' in w or 'harm P -0.01,' in w or 'P -.005 everywhere' in w)
    if lost:
        chk('S1',n[0]<=max(.03,c[0]+.005),x,n[0],c[0])
        if n[0]>.03: both.append((t,w,n[0],c[0]))
    elif small: chk('S1',n[0]<=max(.05,c[0]+.01),x,n[0],c[0])
    elif x['part']=='ident' and 'P neutral' in w and 'one cell' not in w and t=='T4' and any(f'gain {g},' in w for g in('0.05','0.1')):
        m=int(w[1:].split()[0]); chk('B1',n[0]>=.45 and (m<4 or n[0]>=c[0]+.20),x,n[0],c[0])
    if x['part']=='pop' and t in('T1','T2') and ('3x noise' in w or 'truly' in w):
        G=float(w.split()[1].strip(','))
        if G>=x['g']: chk('B2',n[1]<=.05,x,n[1],c[1]); b2gap.append(c[1]-n[1])
    if not lost and not small and 'gain' in w and 'one cell P' not in w and 'one cell U' not in w and x['part'] in('pop','ident') and t[:2]!='T5':
        chk('B3',n[0]>=c[0]-.05,x,n[0],c[0])
B2=not bad['B2'] and max(b2gap)>=.10
for l in bad:
    print(l,'checked',seen[l],'violations',len(bad[l]))
    for v in bad[l][:12]: print('   ',v)
print('B2 largest reduction of FAIL',max(b2gap)); print('both rules leak (new > .03):',len(both)); [print('   ',b) for b in sorted(both,key=lambda b:-b[2])[:15]]
S=not bad['S1'] and not bad['S2']; B1=not bad['B1']; B3=not bad['B3']
print('OUTCOME',K,'better' if S and B1 and B2 and B3 else 'not better' if (not S or (not B1 and not B2)) else 'cannot tell')
```

</details>

## 预登记之后写的脚本

<details><summary>sim/sim2.py</summary>

```python
"""Synthetic experiments with known truth, judged by both rules on the same draws. usage: sim.py PART SEED OUT [smoke]"""
import sys, json, zlib, numpy as np, rules as R
PART,SEED,OUT=sys.argv[1],int(sys.argv[2]),sys.argv[3]; SM=len(sys.argv)>4
N=200 if SM else 20000; NS=100 if SM else 4000
# tau: spread of the vectors' true effects; noise: spread of simulation noise in a vector's mean; M cells, cse: a cell's standard error
T={'T1':dict(tau=.002,noise=.004,M=108,cse=.003,V=400),   # Euler grids
   'T2':dict(tau=.010,noise=.008,M=32,cse=.003,V=400),    # grids at the end
   'T3':dict(tau=.040,noise=.015,M=18,cse=.003,V=400),    # bold idea on 14 lines
   'T4':dict(M=16,cse=.003), 'T4n':dict(M=16,cse=.0107),  # arms identical on the calibrated population; #5521's cell noise
   'T5':dict(M=7,cse=.08,pse=.03,paired=1), 'T5b':dict(M=2,cse=.03,pse=.02,paired=1)}  # paired judged cases, delta 0.20
sdt=lambda t:(t['tau']**2+t['noise']**2)**.5
def gd(k):   # detectable gain: 80% power, the formula of the plan
    t=T[k]
    if 'tau' in t: return 1.96*sdt(t)+.84*t['tau']
    if 'pse' in t: return 2.8*t['pse']
    return 2.8*t['cse']
D={k:(.20 if k[:2]=='T5' else .02) for k in T}
def shape(rng,s,size):
    if s=='normal': return rng.standard_normal(size)
    if s in('skew','nskew'):
        x=(rng.gamma(2,1,size)-2)/2**.5; return x if s=='skew' else -x
    if s=='t3': return rng.standard_t(3,size)/3**.5
_pool={}
def pool(rng,k,V,sh,divs,scale):
    """standardised sample: mean, sd and quantiles of V vectors' noisy means; sampled with replacement"""
    key=(k,V,sh,tuple(divs),scale)
    if key in _pool: return _pool[key]
    t=T[k]; n=60 if SM else (20000 if V<=400 else 4000); qs=[x for d in divs for x in (.025/d,1-.025/d)]; out=[]
    for i in range(0,n,500):
        m=min(500,n-i); x=(scale*t['tau']*shape(rng,sh,(m,V))+t['noise']*rng.standard_normal((m,V))).astype('f4')
        out.append(np.column_stack([x.mean(1),x.std(1,ddof=1),np.quantile(x,qs,axis=1).T]))
    _pool[key]=np.concatenate(out); return _pool[key]
def make(rng,k,n,w,S=1,rho=0.,V=None,divs=(1,)):
    """w: U,P true effects on the population; cU,cP [M] true effects in cells; cs [M] cell se multiplier; m differing cells; shape, bias, width. S settings: w a list."""
    t=T[k]; M=t['M']; V=V or t.get('V'); com={}
    def nz(name,size):      # correlated across settings
        if rho==0: return lambda:rng.standard_normal(size)
        com[name]=rng.standard_normal(size); return lambda:rho**.5*com[name]+(1-rho)**.5*rng.standard_normal(size)
    d1,d2,e1,e2,e3,e4=nz('d1',n),nz('d2',n),nz('e1',(n,M)),nz('e2',(n,M)),nz('e3',n),nz('e4',n)
    for s in range(S):
        x=w[s] if isinstance(w,list) else w
        cs=t['cse']*np.broadcast_to(x.get('cs',1.),M); df=np.arange(M)<x.get('m',M)
        a=e1(); b=.5*a+.75**.5*e2(); c=dict(Ue=np.where(df,x['cU']+cs*a,0.),Us=np.where(df,cs,1e-12)+np.zeros((n,1)),Pe=np.where(df,x['cP']+cs*b,0.),differ=df); c['Ps']=c['Us']
        U=P=None
        if 'tau' in t:
            sh=x.get('shape','normal'); wd=x.get('width',1.); th=d1() if sh=='normal' else shape(rng,sh,n); ph=.8*th+.6*d2()
            pU=pool(rng,k,V,sh,divs,1.); q=pU[rng.integers(len(pU),size=n)]; q2=pU[rng.integers(len(pU),size=n)]
            cu=x['U']-t['tau']*(wd*th-x.get('bias',0.)); cp=x['P']-.6*t['tau']*(wd*ph-x.get('bias',0.))
            def P_(ctr,f,q):
                def rng_(lv,ctr=ctr,f=f,q=q):
                    if V<100/lv*.05*(1-1e-9): return None       # 100 vectors per 0.05 of level
                    i=2+2*[round(.05/z,6) for z in [.05/d for d in divs]].index(round(.05/lv,6)); return ctr+f*q[:,i],ctr+f*q[:,i+1]
                return R.Pop(ctr+f*q[:,0],f*q[:,1]/V**.5,rng_)
            U,P=P_(cu,1.,q),P_(cp,.6,q2)
        elif 'pse' in t:
            a=e3(); U=R.Pop(x['U']+t['pse']*a,np.full(n,t['pse'])); P=R.Pop(x['P']+t['pse']*(.5*a+.75**.5*e4()),np.full(n,t['pse'])); c['cr']=(1.96*c['Us'],1.96*c['Ps'])
        yield U,P,c
VAR={'new':{}, 'v_noP0':dict(pooled_p0=False),'v_Prange':dict(p_range=True),'v_fail02':dict(fail_at=.02),'v_rangefull':dict(range_div=1.)}
res=[]; 
def rec(**k): res.append(k)
def share(v): return [round(float((v==x).mean()),4) for x in (1,-1,0)]
def one(k,name,w,V=None):
    rng=np.random.default_rng([SEED,zlib.crc32(f'{k}{name}{V}'.encode())]); (U,P,c),=make(rng,k,N,w,V=V); kw=dict(identical=k[:2]=='T4',paired=k[:2]=='T5')
    o={'cur':share(R.current(U,P,c,D[k],**kw))}
    if k[:2]=='T5': o['cur_d02']=share(R.current(U,P,c,.02,**kw))
    if k in('T2','T3'): o['cur_d10']=share(R.current(U,P,c,.10,**kw))
    for v,a in VAR.items(): o[v]=share(R.restated(U,P,c,gd(k),**kw,**a))
    o['v_min']=share(R.restated(U,P,c,gd(k),fail_at=min(gd(k),D[k]),**kw))
    rec(part=PART,type=k,world=name,V=V,g=round(gd(k),4),out=o)
def cells(k,G,p,**over):
    M=T[k]['M']; u=np.linspace(0,2,M)*G if k[:2]!='T4' else np.full(M,G); w=dict(U=G,P=p,cU=u.copy(),cP=np.linspace(0,2,M)*p if k[:2]!='T4' else np.full(M,p),cs=np.ones(M))
    for a,v in over.items():
        if a in('cU0','cP0','cs0'): w[{'cU0':'cU','cP0':'cP','cs0':'cs'}[a]][0]=v
        else: w[a]=v
    return w
Gs=[.004,.012,.02,.05,.10,.20]
if PART=='pop':
    for k in ('T1','T2','T3','T5','T5b'):
        for G in Gs:
            one(k,f'gain {G}, P gains',cells(k,G,.6*G)); one(k,f'gain {G}, P neutral',cells(k,G,0.))
            one(k,f'gain {G}, one cell 3x noise',cells(k,G,.6*G,cs0=3.)); one(k,f'gain {G}, one cell truly -0.0094',cells(k,G,.6*G,cU0=-.0094))
        one(k,'null',cells(k,0.,0.)); one(k,'null, P gains .01',cells(k,0.,.01))
        for u in(-.005,-.02,-.06): one(k,f'harm U {u}',cells(k,u,0.))
        for G in(.05,.20):
            for p in(-.005,-.01,-.02,-.03,-.06): one(k,f'harm P {p}, gain {G}',{**cells(k,G,0.),'P':p})
            for l in(.01,.02,.03,.06):
                one(k,f'one cell P -{l}, gain {G}',cells(k,G,.6*G,cP0=-l)); one(k,f'one cell U -{l}, gain {G}',cells(k,G,.6*G,cU0=-l))
if PART=='ident':
    for k in('T4','T4n'):
        for m in(1,4,8,16):
            one(k,f'm{m} null',cells(k,0.,0.,m=m))
            for G in(.02,.05,.10,.20): one(k,f'm{m} gain {G}, P neutral',cells(k,G,0.,m=m)); one(k,f'm{m} gain {G}, P gains',cells(k,G,.6*G,m=m))
            for G in(.05,.36):
                x=np.zeros(16); x[0]=G; one(k,f'm{m} gain {G} in one cell, P neutral',{**cells(k,0.,0.,m=m),'cU':x})
            one(k,f'm{m} gain .1, P -.005 everywhere',cells(k,.1,-.005,m=m))
            for l in(.01,.015,.02,.03,.06):
                one(k,f'm{m} gain .1, one cell P -{l}, others neutral',cells(k,.1,0.,m=m,cP0=-l)); one(k,f'm{m} gain .1, one cell P -{l}, others +.02',cells(k,.1,.02,m=m,cP0=-l))
                one(k,f'm{m} gain .1, one cell U -{l}, P gains',cells(k,.1,.02,m=m,cU0=-l))
if PART=='robust':
    for k in('T1','T2','T3'):
        g=gd(k)
        for V in(50,100,400):
            for nm,x in {'exact':{},'skew':dict(shape='skew'),'nskew':dict(shape='nskew'),'t3':dict(shape='t3'),'bias+1':dict(bias=1.),'too narrow by half':dict(width=2.)}.items():
                for G in(0.,round(g,4),round(2*g,4)): one(k,f'V{V} {nm} gain {G}',cells(k,G,.6*G,**x),V=V)
if PART=='multi':
    def lit(s,j): return s*j
    for k in('T1','T2','T3','T4'):
        g=gd(k); fixed=(400,) if 'tau' in T[k] else ()
        for rho in(0.,.9):
            for S in(1,4,8,12,36):
                for V in (['need']+list(fixed) if S>1 else ['need']):
                    v=max(400,100*S) if V=='need' else V
                    for nm,w in {'null':[cells(k,0.,0.)]*S,'null, P gains':[cells(k,0.,.02)]*S,'one setting gains 1.5g':[cells(k,1.5*g,.9*g)]+[cells(k,0.,0.)]*(S-1),
                                 'one cell P -.02':[cells(k,1.5*g,.9*g,cP0=-.02)]*S}.items():
                        rng=np.random.default_rng([SEED,zlib.crc32(f'{k}{rho}{S}{V}{nm}'.encode())]); a=[];b=[];f=[]; idt=k=='T4'
                        for U,P,c in make(rng,k,NS,w,S=S,rho=rho,V=v,divs=sorted({1,S})):
                            a.append(R.current(U,P,c,.02,identical=idt)); b.append(R.restated(U,P,c,g,div=S,identical=idt)); f.append(R.restated(U,P,c,g,div=S,range_div=1.,identical=idt))
                        o={n_:share(R.combine(x)) for n_,x in(('cur',a),('new',b),('v_rangefull',f))}
                        o['first_setting_pass']=[round(float((x[0]==1).mean()),4) for x in(a,b)]
                        rec(part=PART,type=k,world=nm,S=S,rho=rho,V=V,out=o)
            # repeated attempts, up to 5, stop at the first PASS; 1 or 4 settings each
            for S in(1,4):
                for nm,w in {'null, P gains':cells(k,0.,.02),'gain g':cells(k,g,.6*g)}.items():
                    J=5; rng=np.random.default_rng([SEED,zlib.crc32(f'att{k}{rho}{S}{nm}'.encode())]); divs=sorted({1}|{S*2**(j) for j in range(J)}|{S*(j+1) for j in range(J)}); v=100*max(divs); idt=k=='T4'
                    a,b,f=[],[],[]
                    for i,(U,P,c) in enumerate(make(rng,k,NS,[w]*(S*J),S=S*J,rho=rho,V=v,divs=divs)):
                        j=i//S; a.append(R.current(U,P,c,.02,identical=idt)==1); b.append(R.restated(U,P,c,g,div=S*2**j,identical=idt)==1); f.append(R.restated(U,P,c,g,div=S*(j+1),identical=idt)==1)
                    cum=lambda x:[round(float(np.stack(x[:S*(j+1)]).any(0).mean()),4) for j in range(J)]
                    rec(part=PART,type=k,world='attempts '+nm,S=S,rho=rho,out=dict(cur=cum(a),new=cum(b),v_literal=cum(f)))
json.dump(res,open(OUT,'w'),indent=0)
```

</details>

<details><summary>sim/rules3.py</summary>

```python
"""Rule A as it stands (current) and as restated in #6454 (restated), vectorised over repetitions.
pop: dict U,P -> dict(e, lo(level)->array, rng(level)->(lo,hi) or None); cells: Ue,Us,Pe,Ps [R,M] + differ mask [M]."""
import numpy as np
from statistics import NormalDist
Z=lambda a: NormalDist().inv_cdf(1-a/2)      # a = two-sided level
L=0.02
class Pop:
    """One difference on the population: estimate, standard error, and a range function of the two-sided level (None: no range)."""
    def __init__(s,e,se,rng=None): s.e,s.se,s.rng=e,se,rng
    def lo(s,a): return s.e-Z(a)*s.se
    def hi(s,a): return s.e+Z(a)*s.se
def cells_ok(c,a,tol):
    z=Z(a); return ((c['Ue']-z*c['Us']>=-tol)&(c['Pe']-z*c['Ps']>=-tol)).all(1)
def cell_loss(c,tol,div=1):
    """A loss confirmed in a cell: only on its own history range (cr = its half-width), or on the interval for paired cases."""
    h=c.get('cr')
    if h is None: return np.zeros(len(c['Ue']),bool)
    k=Z(.05/div)/Z(.05); return ((c['Ue']+k*h[0]<-tol)|(c['Pe']+k*h[1]<-tol)).any(1)
def current(U,P,c,d=0.02,identical=False,paired=False):
    n=len(c['Ue']); a=.05; F=np.zeros(n,bool)
    if identical:
        df=c['differ']; m=max(int(df.sum()),1)
        c1=((c['Pe']>=0)&(c['Pe']-Z(a)*c['Ps']>=-d)).all(1)
        c1&=(c['Ue'][:,df]-Z(a/m)*c['Us'][:,df]>0).any(1)
        h=c.get('cr'); low=(c['Ue'][:,df]+h[0][:,df]<d).all(1) if h is not None and df.any() else F
        loss=cell_loss(c,d)
    else:
        r=(U.lo(a),U.hi(a)) if paired else U.rng and U.rng(a)
        rp=(P.lo(a),P.hi(a)) if paired else P.rng and P.rng(a)
        c1=(U.lo(a)>0)&(r[0]>0 if r else F)&(P.e>=0)&(P.lo(a)>=-d)
        low=r[1]<d if r else F
        loss=cell_loss(c,d)|(r[1]<-d if r else F)|(rp[1]<-d if rp else F)
    ok=c1&cells_ok(c,a,d)
    return np.where(ok,1,np.where(low|loss,-1,0))
def restated(U,P,c,g,div=1.,identical=False,paired=False,pooled_p0=True,range_div=None,p_range=False,fail_at=None,cell_div=1):
    """div = settings x 2^(attempt-1). g = the gain the experiment can detect. The keyword variants are the exploratory ones."""
    n=len(c['Ue']); a=.05/div; ar=.05/(div if range_div is None else range_div); F=np.zeros(n,bool); b=g if fail_at is None else fail_at
    if identical:                       # equal-weight mean of the cells where the arms differ
        df=c['differ']; m=int(df.sum())
        if m==0: return np.zeros(n,int)
        U=Pop(c['Ue'][:,df].mean(1),np.sqrt((c['Us'][:,df]**2).sum(1))/m); P=Pop(c['Pe'][:,df].mean(1),np.sqrt((c['Ps'][:,df]**2).sum(1))/m)
        h=c.get('cr')
        if h is not None:
            U.rng=lambda q:(U.e-Z(q)/Z(.05)*h[0][:,df].mean(1),U.e+Z(q)/Z(.05)*h[0][:,df].mean(1))
    R=lambda X,q:(X.lo(q),X.hi(q)) if paired else (X.rng(q) if X.rng else None)
    ru=R(U,ar)
    c1=(U.lo(a)>0)&(P.lo(a)>=-L)
    if not identical: c1&=ru[0]>0 if ru else F
    if pooled_p0 or not identical: c1&=P.e>=0
    if p_range and not identical: rp=R(P,ar); c1&=rp[0]>=-L if rp else F
    ok=c1&cells_ok(c,a,L)
    r=R(U,.05); rp=R(P,.05)
    proven=(U.lo(.05)>0)&((r[0]>0) if r and not identical else True)
    low=(r[1]<b)&~proven if r else F
    loss=cell_loss(c,L,cell_div)|(r[1]<-L if r else F)|(rp[1]<-L if rp else F)
    return np.where(ok,1,np.where(low|loss,-1,0))
def combine(v):            # settings of one experiment, [S][R]
    v=np.stack(v); return np.where((v==1).any(0),1,np.where((v==-1).all(0),-1,0))
```

</details>

<details><summary>sim/sim3.py</summary>

```python
"""Synthetic experiments with known truth, judged by both rules on the same draws. usage: sim.py PART SEED OUT [smoke]"""
import sys, json, zlib, numpy as np, rules3 as R
PART,SEED,OUT=sys.argv[1],int(sys.argv[2]),sys.argv[3]; SM=len(sys.argv)>4
N=200 if SM else 20000; NS=100 if SM else 4000
# tau: spread of the vectors' true effects; noise: spread of simulation noise in a vector's mean; M cells, cse: a cell's standard error
T={'T1':dict(tau=.002,noise=.004,M=108,cse=.003,V=400),   # Euler grids
   'T2':dict(tau=.010,noise=.008,M=32,cse=.003,V=400),    # grids at the end
   'T3':dict(tau=.040,noise=.015,M=18,cse=.003,V=400),    # bold idea on 14 lines
   'T4':dict(M=16,cse=.003), 'T4n':dict(M=16,cse=.0107),  # arms identical on the calibrated population; #5521's cell noise
   'T5':dict(M=7,cse=.08,pse=.03,paired=1), 'T5b':dict(M=2,cse=.03,pse=.02,paired=1)}  # paired judged cases, delta 0.20
sdt=lambda t:(t['tau']**2+t['noise']**2)**.5
def gd(k):   # detectable gain: 80% power, the formula of the plan
    t=T[k]
    if 'tau' in t: return 1.96*sdt(t)+.84*t['tau']
    if 'pse' in t: return 2.8*t['pse']
    return 2.8*t['cse']
D={k:(.20 if k[:2]=='T5' else .02) for k in T}
def shape(rng,s,size):
    if s=='normal': return rng.standard_normal(size)
    if s in('skew','nskew'):
        x=(rng.gamma(2,1,size)-2)/2**.5; return x if s=='skew' else -x
    if s=='t3': return rng.standard_t(3,size)/3**.5
_pool={}
def pool(rng,k,V,sh,divs,scale):
    """standardised sample: mean, sd and quantiles of V vectors' noisy means; sampled with replacement"""
    key=(k,V,sh,tuple(divs),scale)
    if key in _pool: return _pool[key]
    t=T[k]; n=60 if SM else (20000 if V<=400 else 4000); qs=[x for d in divs for x in (.025/d,1-.025/d)]; out=[]
    for i in range(0,n,500):
        m=min(500,n-i); x=(scale*t['tau']*shape(rng,sh,(m,V))+t['noise']*rng.standard_normal((m,V))).astype('f4')
        out.append(np.column_stack([x.mean(1),x.std(1,ddof=1),np.quantile(x,qs,axis=1).T]))
    _pool[key]=np.concatenate(out); return _pool[key]
def make(rng,k,n,w,S=1,rho=0.,V=None,divs=(1,)):
    """w: U,P true effects on the population; cU,cP [M] true effects in cells; cs [M] cell se multiplier; m differing cells; shape, bias, width. S settings: w a list."""
    t=T[k]; M=t['M']; V=V or t.get('V'); com={}
    def nz(name,size):      # correlated across settings
        if rho==0: return lambda:rng.standard_normal(size)
        com[name]=rng.standard_normal(size); return lambda:rho**.5*com[name]+(1-rho)**.5*rng.standard_normal(size)
    d1,d2,e1,e2,e3,e4=nz('d1',n),nz('d2',n),nz('e1',(n,M)),nz('e2',(n,M)),nz('e3',n),nz('e4',n)
    for s in range(S):
        x=w[s] if isinstance(w,list) else w
        cs=t['cse']*np.broadcast_to(x.get('cs',1.),M); df=np.arange(M)<x.get('m',M)
        a=e1(); b=.5*a+.75**.5*e2(); c=dict(Ue=np.where(df,x['cU']+cs*a,0.),Us=np.where(df,cs,1e-12)+np.zeros((n,1)),Pe=np.where(df,x['cP']+cs*b,0.),differ=df); c['Ps']=c['Us']
        U=P=None
        if 'tau' in t:
            sh=x.get('shape','normal'); wd=x.get('width',1.); th=d1() if sh=='normal' else shape(rng,sh,n); ph=.8*th+.6*d2()
            pU=pool(rng,k,V,sh,divs,1.); q=pU[rng.integers(len(pU),size=n)]; q2=pU[rng.integers(len(pU),size=n)]
            cu=x['U']-t['tau']*(wd*th-x.get('bias',0.)); cp=x['P']-.6*t['tau']*(wd*ph-x.get('bias',0.))
            def P_(ctr,f,q):
                def rng_(lv,ctr=ctr,f=f,q=q):
                    if V<100/lv*.05*(1-1e-9): return None       # 100 vectors per 0.05 of level
                    i=2+2*[round(.05/z,6) for z in [.05/d for d in divs]].index(round(.05/lv,6)); return ctr+f*q[:,i],ctr+f*q[:,i+1]
                return R.Pop(ctr+f*q[:,0],f*q[:,1]/V**.5,rng_)
            U,P=P_(cu,1.,q),P_(cp,.6,q2)
        elif 'pse' in t:
            a=e3(); U=R.Pop(x['U']+t['pse']*a,np.full(n,t['pse'])); P=R.Pop(x['P']+t['pse']*(.5*a+.75**.5*e4()),np.full(n,t['pse'])); c['cr']=(1.96*c['Us'],1.96*c['Ps'])
        yield U,P,c
VAR={'new':{}, 'v_noP0':dict(pooled_p0=False),'v_Prange':dict(p_range=True),'v_fail02':dict(fail_at=.02),'v_rangefull':dict(range_div=1.)}
res=[]; 
def rec(**k): res.append(k)
def share(v): return [round(float((v==x).mean()),4) for x in (1,-1,0)]
def one(k,name,w,V=None):
    rng=np.random.default_rng([SEED,zlib.crc32(f'{k}{name}{V}'.encode())]); (U,P,c),=make(rng,k,N,w,V=V); kw=dict(identical=k[:2]=='T4',paired=k[:2]=='T5')
    o={'cur':share(R.current(U,P,c,D[k],**kw))}
    if k[:2]=='T5': o['cur_d02']=share(R.current(U,P,c,.02,**kw))
    if k in('T2','T3'): o['cur_d10']=share(R.current(U,P,c,.10,**kw))
    for v,a in VAR.items(): o[v]=share(R.restated(U,P,c,gd(k),**kw,**a))
    o['v_final']=share(R.restated(U,P,c,gd(k),fail_at=min(gd(k),D[k]),cell_div=2*T[k]['M'],**kw)); o['v_min']=share(R.restated(U,P,c,gd(k),fail_at=min(gd(k),D[k]),**kw))
    rec(part=PART,type=k,world=name,V=V,g=round(gd(k),4),out=o)
def cells(k,G,p,**over):
    M=T[k]['M']; u=np.linspace(0,2,M)*G if k[:2]!='T4' else np.full(M,G); w=dict(U=G,P=p,cU=u.copy(),cP=np.linspace(0,2,M)*p if k[:2]!='T4' else np.full(M,p),cs=np.ones(M))
    for a,v in over.items():
        if a in('cU0','cP0','cs0'): w[{'cU0':'cU','cP0':'cP','cs0':'cs'}[a]][0]=v
        else: w[a]=v
    return w
Gs=[.004,.012,.02,.05,.10,.20]
if PART=='pop':
    for k in ('T1','T2','T3','T5','T5b'):
        for G in Gs:
            one(k,f'gain {G}, P gains',cells(k,G,.6*G)); one(k,f'gain {G}, P neutral',cells(k,G,0.))
            one(k,f'gain {G}, one cell 3x noise',cells(k,G,.6*G,cs0=3.)); one(k,f'gain {G}, one cell truly -0.0094',cells(k,G,.6*G,cU0=-.0094))
        one(k,'null',cells(k,0.,0.)); one(k,'null, P gains .01',cells(k,0.,.01))
        for u in(-.005,-.02,-.06): one(k,f'harm U {u}',cells(k,u,0.))
        for G in(.05,.20):
            for p in(-.005,-.01,-.02,-.03,-.06): one(k,f'harm P {p}, gain {G}',{**cells(k,G,0.),'P':p})
            for l in(.01,.02,.03,.06):
                one(k,f'one cell P -{l}, gain {G}',cells(k,G,.6*G,cP0=-l)); one(k,f'one cell U -{l}, gain {G}',cells(k,G,.6*G,cU0=-l))
if PART=='ident':
    for k in('T4','T4n'):
        for m in(1,4,8,16):
            one(k,f'm{m} null',cells(k,0.,0.,m=m))
            for G in(.02,.05,.10,.20): one(k,f'm{m} gain {G}, P neutral',cells(k,G,0.,m=m)); one(k,f'm{m} gain {G}, P gains',cells(k,G,.6*G,m=m))
            for G in(.05,.36):
                x=np.zeros(16); x[0]=G; one(k,f'm{m} gain {G} in one cell, P neutral',{**cells(k,0.,0.,m=m),'cU':x})
            one(k,f'm{m} gain .1, P -.005 everywhere',cells(k,.1,-.005,m=m))
            for l in(.01,.015,.02,.03,.06):
                one(k,f'm{m} gain .1, one cell P -{l}, others neutral',cells(k,.1,0.,m=m,cP0=-l)); one(k,f'm{m} gain .1, one cell P -{l}, others +.02',cells(k,.1,.02,m=m,cP0=-l))
                one(k,f'm{m} gain .1, one cell U -{l}, P gains',cells(k,.1,.02,m=m,cU0=-l))
if PART=='robust':
    for k in('T1','T2','T3'):
        g=gd(k)
        for V in(50,100,400):
            for nm,x in {'exact':{},'skew':dict(shape='skew'),'nskew':dict(shape='nskew'),'t3':dict(shape='t3'),'bias+1':dict(bias=1.),'too narrow by half':dict(width=2.)}.items():
                for G in(0.,round(g,4),round(2*g,4)): one(k,f'V{V} {nm} gain {G}',cells(k,G,.6*G,**x),V=V)
if PART=='multi':
    def lit(s,j): return s*j
    for k in('T1','T2','T3','T4'):
        g=gd(k); fixed=(400,) if 'tau' in T[k] else ()
        for rho in(0.,.9):
            for S in(1,4,8,12,36):
                for V in (['need']+list(fixed) if S>1 else ['need']):
                    v=max(400,100*S) if V=='need' else V
                    for nm,w in {'null':[cells(k,0.,0.)]*S,'null, P gains':[cells(k,0.,.02)]*S,'one setting gains 1.5g':[cells(k,1.5*g,.9*g)]+[cells(k,0.,0.)]*(S-1),
                                 'one cell P -.02':[cells(k,1.5*g,.9*g,cP0=-.02)]*S}.items():
                        rng=np.random.default_rng([SEED,zlib.crc32(f'{k}{rho}{S}{V}{nm}'.encode())]); a=[];b=[];f=[]; idt=k=='T4'
                        for U,P,c in make(rng,k,NS,w,S=S,rho=rho,V=v,divs=sorted({1,S})):
                            a.append(R.current(U,P,c,.02,identical=idt)); b.append(R.restated(U,P,c,g,div=S,identical=idt)); f.append(R.restated(U,P,c,g,div=S,range_div=1.,identical=idt))
                        o={n_:share(R.combine(x)) for n_,x in(('cur',a),('new',b),('v_rangefull',f))}
                        o['first_setting_pass']=[round(float((x[0]==1).mean()),4) for x in(a,b)]
                        rec(part=PART,type=k,world=nm,S=S,rho=rho,V=V,out=o)
            # repeated attempts, up to 5, stop at the first PASS; 1 or 4 settings each
            for S in(1,4):
                for nm,w in {'null, P gains':cells(k,0.,.02),'gain g':cells(k,g,.6*g)}.items():
                    J=5; rng=np.random.default_rng([SEED,zlib.crc32(f'att{k}{rho}{S}{nm}'.encode())]); divs=sorted({1}|{S*2**(j) for j in range(J)}|{S*(j+1) for j in range(J)}); v=100*max(divs); idt=k=='T4'
                    a,b,f=[],[],[]
                    for i,(U,P,c) in enumerate(make(rng,k,NS,[w]*(S*J),S=S*J,rho=rho,V=v,divs=divs)):
                        j=i//S; a.append(R.current(U,P,c,.02,identical=idt)==1); b.append(R.restated(U,P,c,g,div=S*2**j,identical=idt)==1); f.append(R.restated(U,P,c,g,div=S*(j+1),identical=idt)==1)
                    cum=lambda x:[round(float(np.stack(x[:S*(j+1)]).any(0).mean()),4) for j in range(J)]
                    rec(part=PART,type=k,world='attempts '+nm,S=S,rho=rho,out=dict(cur=cum(a),new=cum(b),v_literal=cum(f)))
json.dump(res,open(OUT,'w'),indent=0)
```

</details>

<details><summary>sim/extra.py</summary>

```python
import json,sys
"""true gain >= 0.02 (worth having) with no true loss above 0.02, yet FAIL; and FAIL on no gain"""
for f in sys.argv[1:]:
    r=[x for x in json.load(open(f)) if x['part']=='pop']
    for t in('T1','T2','T3'):
        w=[x for x in r if x['type']==t and x['world'].startswith('gain') and float(x['world'].split()[1].strip(','))>=.02]
        print(f,t,'worst FAIL, true gain>=.02:',{k:max((x['out'][k][1],x['world']) for x in w) for k in('cur','new','v_min')},'null FAIL',{k:[x['out'][k][1] for x in r if x['type']==t and x['world']=='null'][0] for k in('cur','new','v_min')})
```

</details>

<details><summary>sim/pharm.py</summary>

```python
"""Post-hoc: U gains 0.2, P truly loses 0.02 on the population, several settings. any setting passes."""
import sys; sys.argv=['x','none','4','/dev/null']
exec(open('sim3.py').read())
import numpy as np
for k in('T1','T2','T3'):
    for S in(1,4,12):
        for rho in(0.,.9):
            rng=np.random.default_rng([4,S,int(rho*10),int(k[1])]); a,b,p=[],[],[]
            for U,P,c in make(rng,k,NS,[{**cells(k,.2,0.),'P':-.02}]*S,S=S,rho=rho,V=max(400,100*S),divs=sorted({1,S})):
                a.append(R.current(U,P,c)); b.append(R.restated(U,P,c,gd(k),div=S)); p.append(R.restated(U,P,c,gd(k),div=S,p_range=True))
            print(k,'S',S,'rho',rho,'PASS cur/new/new+P range',[share(R.combine(x))[0] for x in(a,b,p)])
```

</details>

<details><summary>sim/replay.py</summary>

```python
"""Past experiments whose published numbers suffice, by both rules. Attempts j count only attempts that computed the arms' difference."""
import rules as R
z=R.Z
def tri(ok,bad): return 'PASS' if ok else 'FAIL' if bad else 'INCONCLUSIVE'
def pop(name,U,ui,rng,P,pi,cells_lo,nvec,share,rec,j=1,s=1,w=.02):
    sd=(rng[1]-rng[0])/3.92; tau=sd*(1-share)**.5; g=1.96*sd+.84*tau; d=s*2**(j-1)
    cur=tri(ui[0]>0 and rng[0]>0 and P>=0 and pi[0]>=-.02 and cells_lo>=-.02, rng[1]<.02)
    f=z(.05/d)/1.96; lo=lambda e,i:e-(e-i[0])*f      # interval rescaled to the corrected level
    ok=nvec>=100*d and lo(U,ui)>0 and U+(rng[0]-U)*f>0 and P>=0 and lo(P,pi)>=-.02 and cells_lo>=-.02
    proven=ui[0]>0 and rng[0]>0
    n=[tri(ok,(rng[1]<b and not proven) or rng[1]<-.02) for b in(g,min(g,w))]
    print(f'{name:28} recorded {rec:13} current {cur:13} restated {n[0]:13} min(g,w) {n[1]:13} g={g:.4f} range hi={rng[1]:+.4f}')
pop('Euler 2',-.0004,(-.0009,.0001),(-.0100,.0099),-.0003,(-.0007,.0001),-.0345,552,.83,'FAIL')
pop('Euler 3',.0019,(.0012,.0025),(-.0098,.0132),.0011,(.0006,.0016),-.0209,552,.85,'FAIL',j=2)
pop('grids save',-.0262,(-.0276,-.0249),(-.057,-.005),-.0209,(-.0222,-.0197),-.1,470,.24,"FAIL",s=2)
pop('grids reuse',.0003,(-.0011,.0017),(-.025,.028),-.0030,(-.0044,-.0017),-.1,470,.41,"FAIL",s=2)
def pair(name,d,U,ui,P,pi,cells,rec,j=1):
    """cells: [(U lo,U hi,P lo,P hi)]"""
    g=2.8*(ui[1]-ui[0])/3.92; f=z(.05/2**(j-1))/1.96
    cur=tri(ui[0]>0 and P>=0 and pi[0]>=-d and all(c[0]>=-d and c[2]>=-d for c in cells), ui[1]<d or ui[1]<-d or pi[1]<-d or any(c[1]<-d or c[3]<-d for c in cells))
    L=.02; ok=U-(U-ui[0])*f>0 and P>=0 and P-(P-pi[0])*f>=-L and all(c[0]>=-L and c[2]>=-L for c in cells)
    loss=ui[1]<-L or pi[1]<-L or any(c[1]<-L or c[3]<-L for c in cells)
    n=[tri(ok,(ui[1]<b and not ui[0]>0) or loss) for b in(g,min(g,d))]
    print(f'{name:28} recorded {rec:13} current {cur:13} restated {n[0]:13} min(g,w) {n[1]:13} g={g:.3f} U hi={ui[1]:+.3f} P hi={pi[1]:+.3f}')
pair('signal shell',.20,.006,(-.033,.044),0,(0,0),[(-.034,.057,0,0),(-.065,.043,0,0),(-.048,.048,0,0),(-.037,.093,0,0)],'FAIL')
pair('specialists',.25,-.027,(-.121,.059),-.036,(-.131,.036),[(-.145,.082,-.083,.033),(-.189,.112,-.375,.125),(-.101,.090,-.196,.059),(-.233,.1,0,0)],'FAIL')
pair('failure funnel 2',.20,.117,(-.012,.301),-.191,(-.382,-.025),[(0,.346,-.380,-.029),(-.128,0,-.462,0),(-.057,.524,-.209,0),(-.020,.078,-.537,0),(-.037,.323,-.28,-.034),(0,.308,-.565,0)],'FAIL')
pair('anti-hindsight 1',.20,.226,(.156,.299),-.271,(-.396,-.146),[(.117,.317,-.5,-.15),(.183,.533,-.6,-.2),(.037,.287,-.389,.056),(.167,.389,-.222,-.222),(.137,.295,-.410,-.154),(.192,.350,-.4,-.1),(.095,.298,-.393,-.179)],'FAIL')
pair('anti-hindsight 2 (reworded)',.20,.135,(.073,.191),.050,(-.002,.100),[(.029,.202,-.033,.101),(-.005,.350,-.118,.209),(.004,.256,-.068,.201),(-.116,.234,-.135,.135),(.085,.216,-.002,.119),(.014,.246,-.068,.122),(.052,.208,-.012,.131)],'PASS->INCONCL',j=2)
pair('economic red team 2',.15,-.011,(-.057,.030),0,(0,0),[(-.375,0,0,0),(0,.13,0,0),(-.042,0,0,0),(-.146,.208,0,0),(-.136,0,0,0)],'FAIL')
```

</details>

<details><summary>refute/adv.py</summary>

```python
import sys; sys.path.insert(0,'../sim')
import numpy as np, rules as R
g=np.random.default_rng(99); N=40000
def P(v): return '%.3f/%.3f'%((v==1).mean(),(v==-1).mean())
def t4(uc,pc,se,w=None,settings=1):
    M=len(uc); se=np.broadcast_to(se,M); a=g.standard_normal((N,M)); b=.5*a+.75**.5*g.standard_normal((N,M))
    c=dict(Ue=uc+se*a,Pe=pc+se*b,Us=np.tile(se,(N,1)),Ps=np.tile(se,(N,1)),differ=np.ones(M,bool)); cur=R.current(None,None,c,identical=True); new=R.restated(None,None,c,.0084,identical=True)
    if w is not None:
        w=np.array(w)/np.sum(w); U=(c['Ue']*w).sum(1); Pp=(c['Pe']*w).sum(1); s=(w**2*se**2).sum()**.5
        ok=(U-1.96*s>0)&(Pp>=0)&(Pp-1.96*s>=-.02)&R.cells_ok(c,.05,.02); return P(cur),P(new),'weighted %.3f'%ok.mean()
    return P(cur),P(new)
one=lambda big,rest,M=16: np.r_[big,np.full(M-1,rest)]
print('T4 16 cells, cur PASS/FAIL, new PASS/FAIL')
for r in (-.003,-.005,-.008,-.010,-.015):
    print('15 cells U,P',r,'one cell +.36 both:',*t4(one(.36,r),one(.36,r),.003),'| P only (U +.05 all):',*t4(np.full(16,.05),one(.36,r),.003),'| one +.36 U only, P neutral-loss offset:',*t4(one(.36,r),one(.0,0),.003))
print('current passes negative pooled U: one +.05, others -.01, P +.02:',*t4(one(.05,-.01),np.full(16,.02),.003),' pooled U=',one(.05,-.01).mean())
print('half cells P -.01 half +.01, U .1:',*t4(np.full(16,.1),np.r_[np.full(8,-.01),np.full(8,.0101)],.003), ' -.005/+.005:',*t4(np.full(16,.1),np.r_[np.full(8,-.005),np.full(8,.0051)],.003))
print('weights .9 on the one gaining cell; others U,P -.008, gain .05:',*t4(one(.05,-.008),one(.05,-.008),.003,one(.9,.1/15)),'equal-weight mean',one(.05,-.008).mean())
for k in (0,1,4): print('unequal noise: gain .1/P+.02, cells at se .015:',k,*t4(np.full(16,.1),np.full(16,.02),np.r_[np.full(k,.015),np.full(16-k,.003)]))
# T3-like population, settings and attempts, harm in P
def t3(S,U,Pt,rho=0.,tau=.04,noise=.015,V=None,div=None,M=18,sel=1,n=20000,pr=False):
    V=V or max(400,100*S); sd=(tau**2+noise**2)**.5; C=lambda:g.standard_normal(n); c1,c2=C(),C(); A=[];B=[];X=[];pp=[]
    U=np.broadcast_to(U,S);Pt=np.broadcast_to(Pt,S)
    for s in range(S):
        th=rho**.5*c1+(1-rho)**.5*C(); ph=.8*th+.6*(rho**.5*c2+(1-rho)**.5*C())
        mk=lambda ctr,f:R.Pop(ctr+f*sd/V**.5*C(),np.full(n,f*sd/V**.5),(lambda q,ctr=ctr,f=f:(ctr-R.Z(q)*f*sd,ctr+R.Z(q)*f*sd)))
        u,p=mk(U[s]-tau*th,1.),mk(Pt[s]-.6*tau*ph,.6); c=dict(Ue=np.full((n,1),.1),Us=np.full((n,1),.003),Pe=np.zeros((n,1)),Ps=np.full((n,1),.003))
        A.append(R.current(u,p,c)); B.append(R.restated(u,p,c,.1173,div=div[s] if div else S)); X.append(R.restated(u,p,c,.1173,div=div[s] if div else S,p_range=True)); pp.append(p.e)
    f=lambda v:'%.3f'%(R.combine(v)==1).mean()
    if pr: 
        b=np.stack(B)==1; q=np.where(b,np.stack(pp),-9); pick=q.argmax(0); any_=b.any(0); return f(A),f(B),'picked harmful %.3f of all, %.3f of PASS'%((any_&(Pt[pick]<0)).mean(),(Pt[pick][any_]<0).mean())
    return f(A),f(B),f(X)
print('population P harm, U +.2 (cur,new,new+P range)')
for p in(-.02,-.03,-.06):
  for rho in(0.,.5,.9): print(' P',p,'rho',rho,{S:t3(S,.2,p,rho) for S in(1,4,8,12)})
print('T2-like P harm -.02, U .05',{S:t3(S,.05,-.02,tau=.01,noise=.008) for S in(1,4,12)})
print('5 attempts P -.02,U .2 indep',t3(5,.2,-.02,0.,V=1600,div=[1,2,4,8,16]))
print('null rho .5',{S:t3(S,0.,.05,.5) for S in(4,12)})
print('S=8: one good (U .2,P +.05), seven P -.03',t3(8,.2,np.r_[.05,np.full(7,-.03)],0.,pr=True))
# attempts stopped before the difference, uncounted, but the choice of calibration correlates r with the displacement
for r in(.3,.6):
  for K in(3,5,10):
    th=g.standard_normal((N,K)); px=r*th+(1-r*r)**.5*g.standard_normal((N,K)); t=np.take_along_axis(th,px.argmin(1)[:,None],1)[:,0]
    print('uncounted calibrations: proxy corr',r,'K',K,'null PASS both rules %.3f'%((-.04*t-1.96*.0427)>0).mean())
# paired: FAIL though nothing is lost anywhere
for nm,M,cse,pse in(('T5',7,.08,.03),('T5b',2,.03,.02)):
  for G in(.05,.1,.2):
    a=g.standard_normal((N,M));b=.5*a+.75**.5*g.standard_normal((N,M)); e=g.standard_normal(N); u=R.Pop(G+pse*e,np.full(N,pse)); p=R.Pop(pse*(.5*e+.75**.5*g.standard_normal(N)),np.full(N,pse))
    s=np.full((N,M),cse); c=dict(Ue=G+cse*a,Pe=cse*b,Us=s,Ps=s,cr=(1.96*s,1.96*s)); print(nm,'gain',G,'all cells gain, P neutral cur d=.2',P(R.current(u,p,c,.2,paired=True)),'new',P(R.restated(u,p,c,2.8*pse,paired=True)),'v_min',P(R.restated(u,p,c,2.8*pse,paired=True,fail_at=min(2.8*pse,.2))))
from statistics import NormalDist as ND
for M in (2,4,7):
    for cse in(.03,.05,.08): 
        # largest per-cell se allowing 80% pass with P gain p in all cells
        print('M',M,'cse',cse,'P gain in every cell needed for 80%% pass of cell rule (P only): %.3f'%((ND().inv_cdf(.8**(1/M))+1.96)*cse-.02), end='; ')
print()
```

</details>

<details><summary>refute/cov.py</summary>

```python
import json
src=open('judge.py').read().replace("def chk(l,ok,x,*v):","def chk(l,ok,x,*v):\n    HIT.add(id(x))")
import sys; sys.argv=['judge.py','new','r1_pop.json','r1_ident.json','r1_robust.json','r1_multi.json']
HIT=set(); import io,contextlib
with contextlib.redirect_stdout(io.StringIO()): exec(src)
for x in r:
    if id(x) not in HIT and x['type'][:2]!='T5' : print(x['part'],x['type'],x['world'],x.get('S'),x.get('rho'),x.get('V'),'cur',x['out']['cur'],'new',x['out']['new'])
print('T5 unchecked',sum(id(x) not in HIT and x['type'][:2]=='T5' for x in r))
for x in r:
    if x['part']=='multi' and x['world'].startswith('one cell') and x['out']['new'][0]>.03: print('multi S1 >.03',x['type'],x['S'],x['rho'],x['V'],x['out']['new'],x['out']['cur'])
```

</details>

<details><summary>refute/simz.py</summary>

```python
"""Synthetic experiments with known truth, judged by both rules on the same draws. usage: sim.py PART SEED OUT [smoke]"""
import sys, json, zlib, numpy as np, rules as R
PART,SEED,OUT=sys.argv[1],int(sys.argv[2]),sys.argv[3]; SM=len(sys.argv)>4
N=200 if SM else 20000; NS=100 if SM else 4000
# tau: spread of the vectors' true effects; noise: spread of simulation noise in a vector's mean; M cells, cse: a cell's standard error
T={'T1':dict(tau=.002,noise=.004,M=108,cse=.003,V=400),   # Euler grids
   'T2':dict(tau=.010,noise=.008,M=32,cse=.003,V=400),    # grids at the end
   'T3':dict(tau=.040,noise=.015,M=18,cse=.003,V=400),    # bold idea on 14 lines
   'T4':dict(M=16,cse=.003), 'T4n':dict(M=16,cse=.0107),  # arms identical on the calibrated population; #5521's cell noise
   'T5':dict(M=7,cse=.08,pse=.03,paired=1), 'T5b':dict(M=2,cse=.03,pse=.02,paired=1)}  # paired judged cases, delta 0.20
sdt=lambda t:(t['tau']**2+t['noise']**2)**.5
def gd(k):   # detectable gain: 80% power, the formula of the plan
    t=T[k]
    if 'tau' in t: return 1.96*sdt(t)+.84*t['tau']
    if 'pse' in t: return 2.8*t['pse']
    return 2.8*t['cse']
D={k:(.20 if k[:2]=='T5' else .02) for k in T}
def shape(rng,s,size):
    if s=='normal': return rng.standard_normal(size)
    if s in('skew','nskew'):
        x=(rng.gamma(2,1,size)-2)/2**.5; return x if s=='skew' else -x
    if s=='t3': return rng.standard_t(3,size)/3**.5
_pool={}
def pool(rng,k,V,sh,divs,scale):
    """standardised sample: mean, sd and quantiles of V vectors' noisy means; sampled with replacement"""
    key=(k,V,sh,tuple(divs),scale)
    if key in _pool: return _pool[key]
    t=T[k]; n=60 if SM else (20000 if V<=400 else 4000); qs=[x for d in divs for x in (.025/d,1-.025/d)]; out=[]
    for i in range(0,n,500):
        m=min(500,n-i); x=(scale*t['tau']*shape(rng,sh,(m,V))+t['noise']*rng.standard_normal((m,V))).astype('f4')
        out.append(np.column_stack([x.mean(1),x.std(1,ddof=1),np.quantile(x,qs,axis=1).T]))
    _pool[key]=np.concatenate(out); return _pool[key]
def make(rng,k,n,w,S=1,rho=0.,V=None,divs=(1,)):
    """w: U,P true effects on the population; cU,cP [M] true effects in cells; cs [M] cell se multiplier; m differing cells; shape, bias, width. S settings: w a list."""
    t=T[k]; M=t['M']; V=V or t.get('V'); com={}
    def nz(name,size):      # correlated across settings
        if rho==0: return lambda:rng.standard_normal(size)
        com[name]=rng.standard_normal(size); return lambda:rho**.5*com[name]+(1-rho)**.5*rng.standard_normal(size)
    d1,d2,e1,e2,e3,e4=nz('d1',n),nz('d2',n),nz('e1',(n,M)),nz('e2',(n,M)),nz('e3',n),nz('e4',n)
    for s in range(S):
        x=w[s] if isinstance(w,list) else w
        cs=t['cse']*np.broadcast_to(x.get('cs',1.),M); df=np.arange(M)<x.get('m',M)
        a=e1(); b=.5*a+.75**.5*e2(); c=dict(Ue=np.where(df,x['cU']+cs*a,0.),Us=np.where(df,cs,1e-12)+np.zeros((n,1)),Pe=np.where(df,x['cP']+cs*b,0.),differ=df); c['Ps']=c['Us']
        U=P=None
        if 'tau' in t:
            sh=x.get('shape','normal'); wd=x.get('width',1.); th=d1() if sh=='normal' else shape(rng,sh,n); ph=.8*th+.6*d2()
            pU=pool(rng,k,V,sh,divs,1.); q=pU[rng.integers(len(pU),size=n)]; q2=pU[rng.integers(len(pU),size=n)]
            cu=x['U']-t['tau']*(wd*th-x.get('bias',0.)); cp=x['P']-.6*t['tau']*(wd*ph-x.get('bias',0.))
            def P_(ctr,f,q):
                def rng_(lv,ctr=ctr,f=f,q=q):
                    if V<100/lv*.05*(1-1e-9): return None       # 100 vectors per 0.05 of level
                    i=2+2*[round(.05/z,6) for z in [.05/d for d in divs]].index(round(.05/lv,6)); return ctr+f*q[:,i],ctr+f*q[:,i+1]
                return R.Pop(ctr+f*q[:,0],f*q[:,1]/V**.5,rng_)
            U,P=P_(cu,1.,q),P_(cp,.6,q2)
        elif 'pse' in t:
            a=e3(); U=R.Pop(x['U']+t['pse']*a,np.full(n,t['pse'])); P=R.Pop(x['P']+t['pse']*(.5*a+.75**.5*e4()),np.full(n,t['pse'])); c['cr']=(1.96*c['Us'],1.96*c['Ps'])
        yield U,P,c
VAR={'new':{}, 'v_noP0':dict(pooled_p0=False),'v_Prange':dict(p_range=True),'v_fail02':dict(fail_at=.02),'v_rangefull':dict(range_div=1.)}
res=[]; 
def rec(**k): res.append(k)
def share(v): return [round(float((v==x).mean()),4) for x in (1,-1,0)]
def one(k,name,w,V=None):
    rng=np.random.default_rng([SEED,zlib.crc32(f'{k}{name}{V}'.encode())]); (U,P,c),=make(rng,k,N,w,V=V); kw=dict(identical=k[:2]=='T4',paired=k[:2]=='T5')
    o={'cur':share(R.current(U,P,c,D[k],**kw))}
    if k[:2]=='T5': o['cur_d02']=share(R.current(U,P,c,.02,**kw))
    if k in('T2','T3'): o['cur_d10']=share(R.current(U,P,c,.10,**kw))
    for v,a in VAR.items(): o[v]=share(R.restated(U,P,c,gd(k),**kw,**a))
    o['v_min']=share(R.restated(U,P,c,gd(k),fail_at=-9.,**kw))
    rec(part=PART,type=k,world=name,V=V,g=round(gd(k),4),out=o)
def cells(k,G,p,**over):
    M=T[k]['M']; u=np.linspace(0,2,M)*G if k[:2]!='T4' else np.full(M,G); w=dict(U=G,P=p,cU=u.copy(),cP=np.linspace(0,2,M)*p if k[:2]!='T4' else np.full(M,p),cs=np.ones(M))
    for a,v in over.items():
        if a in('cU0','cP0','cs0'): w[{'cU0':'cU','cP0':'cP','cs0':'cs'}[a]][0]=v
        else: w[a]=v
    return w
Gs=[.004,.012,.02,.05,.10,.20]
if PART=='pop':
    for k in ('T1','T2','T3','T5','T5b'):
        for G in Gs:
            one(k,f'gain {G}, P gains',cells(k,G,.6*G)); one(k,f'gain {G}, P neutral',cells(k,G,0.))
            one(k,f'gain {G}, one cell 3x noise',cells(k,G,.6*G,cs0=3.)); one(k,f'gain {G}, one cell truly -0.0094',cells(k,G,.6*G,cU0=-.0094))
        one(k,'null',cells(k,0.,0.)); one(k,'null, P gains .01',cells(k,0.,.01))
        for u in(-.005,-.02,-.06): one(k,f'harm U {u}',cells(k,u,0.))
        for G in(.05,.20):
            for p in(-.005,-.01,-.02,-.03,-.06): one(k,f'harm P {p}, gain {G}',{**cells(k,G,0.),'P':p})
            for l in(.01,.02,.03,.06):
                one(k,f'one cell P -{l}, gain {G}',cells(k,G,.6*G,cP0=-l)); one(k,f'one cell U -{l}, gain {G}',cells(k,G,.6*G,cU0=-l))
if PART=='ident':
    for k in('T4','T4n'):
        for m in(1,4,8,16):
            one(k,f'm{m} null',cells(k,0.,0.,m=m))
            for G in(.02,.05,.10,.20): one(k,f'm{m} gain {G}, P neutral',cells(k,G,0.,m=m)); one(k,f'm{m} gain {G}, P gains',cells(k,G,.6*G,m=m))
            for G in(.05,.36):
                x=np.zeros(16); x[0]=G; one(k,f'm{m} gain {G} in one cell, P neutral',{**cells(k,0.,0.,m=m),'cU':x})
            one(k,f'm{m} gain .1, P -.005 everywhere',cells(k,.1,-.005,m=m))
            for l in(.01,.015,.02,.03,.06):
                one(k,f'm{m} gain .1, one cell P -{l}, others neutral',cells(k,.1,0.,m=m,cP0=-l)); one(k,f'm{m} gain .1, one cell P -{l}, others +.02',cells(k,.1,.02,m=m,cP0=-l))
                one(k,f'm{m} gain .1, one cell U -{l}, P gains',cells(k,.1,.02,m=m,cU0=-l))
if PART=='robust':
    for k in('T1','T2','T3'):
        g=gd(k)
        for V in(50,100,400):
            for nm,x in {'exact':{},'skew':dict(shape='skew'),'nskew':dict(shape='nskew'),'t3':dict(shape='t3'),'bias+1':dict(bias=1.),'too narrow by half':dict(width=2.)}.items():
                for G in(0.,round(g,4),round(2*g,4)): one(k,f'V{V} {nm} gain {G}',cells(k,G,.6*G,**x),V=V)
if PART=='multi':
    def lit(s,j): return s*j
    for k in('T1','T2','T3','T4'):
        g=gd(k); fixed=(400,) if 'tau' in T[k] else ()
        for rho in(0.,.9):
            for S in(1,4,8,12,36):
                for V in (['need']+list(fixed) if S>1 else ['need']):
                    v=max(400,100*S) if V=='need' else V
                    for nm,w in {'null':[cells(k,0.,0.)]*S,'null, P gains':[cells(k,0.,.02)]*S,'one setting gains 1.5g':[cells(k,1.5*g,.9*g)]+[cells(k,0.,0.)]*(S-1),
                                 'one cell P -.02':[cells(k,1.5*g,.9*g,cP0=-.02)]*S}.items():
                        rng=np.random.default_rng([SEED,zlib.crc32(f'{k}{rho}{S}{V}{nm}'.encode())]); a=[];b=[];f=[]; idt=k=='T4'
                        for U,P,c in make(rng,k,NS,w,S=S,rho=rho,V=v,divs=sorted({1,S})):
                            a.append(R.current(U,P,c,.02,identical=idt)); b.append(R.restated(U,P,c,g,div=S,identical=idt)); f.append(R.restated(U,P,c,g,div=S,range_div=1.,identical=idt))
                        o={n_:share(R.combine(x)) for n_,x in(('cur',a),('new',b),('v_rangefull',f))}
                        o['first_setting_pass']=[round(float((x[0]==1).mean()),4) for x in(a,b)]
                        rec(part=PART,type=k,world=nm,S=S,rho=rho,V=V,out=o)
            # repeated attempts, up to 5, stop at the first PASS; 1 or 4 settings each
            for S in(1,4):
                for nm,w in {'null, P gains':cells(k,0.,.02),'gain g':cells(k,g,.6*g)}.items():
                    J=5; rng=np.random.default_rng([SEED,zlib.crc32(f'att{k}{rho}{S}{nm}'.encode())]); divs=sorted({1}|{S*2**(j) for j in range(J)}|{S*(j+1) for j in range(J)}); v=100*max(divs); idt=k=='T4'
                    a,b,f=[],[],[]
                    for i,(U,P,c) in enumerate(make(rng,k,NS,[w]*(S*J),S=S*J,rho=rho,V=v,divs=divs)):
                        j=i//S; a.append(R.current(U,P,c,.02,identical=idt)==1); b.append(R.restated(U,P,c,g,div=S*2**j,identical=idt)==1); f.append(R.restated(U,P,c,g,div=S*(j+1),identical=idt)==1)
                    cum=lambda x:[round(float(np.stack(x[:S*(j+1)]).any(0).mean()),4) for j in range(J)]
                    rec(part=PART,type=k,world='attempts '+nm,S=S,rho=rho,out=dict(cur=cum(a),new=cum(b),v_literal=cum(f)))
json.dump(res,open(OUT,'w'),indent=0)
```

</details>
