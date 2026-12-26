# 规则 A 怎样看出 P 的损失：预登记模拟（#6469，2026-12-27）

状态：**预登记。** 正式运行之前写定并推送，之后不改。变更类别 M：结果交所有者，不改规则正文。
所有者：「你的任务是想办法处理issue并关闭 不能因为麻烦或者有其他阻塞就直接不尝试」「功效不够的也是深挖 功效不够就像rd一样继续探索」。

## 1. 问题

规则 A 只用模拟区间看 P（找到真策略的机会），看不见历史把参数定得多松。历史松时，P 真降 0.02 的改动仍会通过：试 1 个设定 0.20，12 个 0.93（[上次](rule-a-restatement-simulation-20261226.zh.md)）。让 P 也过整个历史范围，漏判降到 0.02，但 P 真不变的改动通过率从 0.46 降到 0.11。有没有两头都更好的写法？

## 2. 先算能好到什么程度

历史松，就是"真实世界的 P 差"与"算出的平均 P 差"之间有一个抽样误差，标准差记为 τ（这次松的世界是 0.024）。任何只读这些向量的规则，都是在分辨"真差 0"与"真差 −0.02"。按 Neyman–Pearson 引理，漏判率为 h 时，不变的改动通过率最多是 Φ(Φ⁻¹(h) + 0.02 / τ)。

- τ = 0.024：漏判 0.20 时最多约 0.50；漏判 0.02 时最多约 0.11。**现行规则和"整个历史范围"都已经在这条线上。**
- 所以只有一个设定时，**不存在两头都更好的规则**。要漏判 ≤ 0.05 且通过率 ≥ 0.41，τ 必须 ≤ 约 0.014，靠的是更多历史，不是更好的公式。
- 文献同一个结论：模拟的输入参数由有限数据估出时，挑选方案的保证可能达不到，只能放弃目标或加数据（[Song、Nelson 与 Hong 2015](https://doi.org/10.1109/wsc.2015.7408183)；边收数据边判：[Wu 与 Zhou 2019](https://doi.org/10.1109/wsc40007.2019.9004892)。都只读了摘要）。

**还能改进的是多个设定**：现行规则对 P 不作任何修正，漏判随设定数从 0.20 涨到 0.93。

## 3. 候选

现行规则（A）的其余条款都不动，只给第 2 条加一句：

- **C20（主候选）**：把同一个向量上各设定的 P 放在一起看。每个向量 v 取 t(v) = 各设定中（该设定的平均 P 差 − 它在 v 上的 P 差）÷ 该设定的向量标准差 的最大值；q 为 t 的 1 − 0.20 ÷ 2^(j−1) 分位数。设定的 P 平均差 − q × 向量标准差 ≥ −0.02 才能通过。做法来自 [Romano 与 Wolf 2005](https://doi.org/10.1111/j.1468-0262.2005.00615.x)（只读摘要）：按各检验的联合分布一起修正，设定相似时少扣。
- **C10、C05**：0.20 换成 0.10、0.05。**F20**：不联合，0.20 平分给各设定。**B**：整个历史范围（上次的写法）。
- 0.20 的来历：现行规则只有一个设定时，在记录过的最松的世界里就漏这么多。C20 不求更严，只求**设定再多、历史再松也不超过它**。

## 4. 世界与判定线

真值已知；向量与真实世界出自同一分布；P 的离散是 U 的 0.6 倍、相关 0.8；18 格，格子里 P 不变（最不利：格子帮不上忙）。P 的 τ 取 0.0012 至 0.048 五档；P 真差 −0.06 至 +0.12；1、4、12 个设定，相关 0、0.5、0.9；最多 5 次尝试；形状偏斜或厚尾、中心偏一个标准差、离散低估一半。一个设定 4,000 次，多个 2,000 次，种子 1。

| 线 | 内容 |
|---|---|
| L1 | 每个设定的 P 都真差 ≥ 0.02：至少一个设定通过的比例 ≤ 0.22（C10 0.12，C05 0.07） |
| L1b | 同上，多次尝试合计 ≤ 0.42（每次减半，合计不超过两倍） |
| L2 | 一个设定，P 真不变或提高，τ ≤ 0.024：通过率不比现行低 0.05 以上 |
| L3 | 多个设定里只有一个真有提高（U +0.2，P +0.12）：不比现行低 0.10 以上 |
| L4 | 形状错误时一个设定的漏判 ≤ 0.25 |

- **五条都过才算比现行好。** B、F20、C10、C05 用同样的线。
- **L2 不含 τ = 0.048，是看过 200 次的冒烟（种子 99）之后定的**：那里现行规则漏 0.34，压到 0.20 必然丢约 0.12 的通过率（第 2 节的线决定，不是写法的缺点）。照报，由所有者看。
- "只有一个设定有害、其余不变"的世界只报告、不判：那里的通过多半来自无害的设定。
- 只报告：多个设定里只有一个有用且它的 P 不变时丢多少；中心或离散算错时的漏判；格子看得见一部分损失时的漏判（格子扫过历史没定住的参数时，第 3 条本来就会拦住）。
- 换种子（2）重跑再判一次；两次都过才推荐。最后由没看过结论的子 Agent 反驳。

## 5. 脚本

两个进程，`nice`，几分钟。sha256：psim.py `0af2f850e7bf042e6259c0c72cbf25b2de7fe6d3ee9f5369c31454cc40d4e554`；judge.py `3b10d0796d5e073467e3facf1f2c36a84ab583318a6ecdf7318ed4cb6775fa60`。

<details><summary>psim.py</summary>

```python
"""P's check in rule A: the adopted one against ones that read how loosely history fixes P. Known truth.
usage: psim.py SEED SHARD(0|1) OUT [smoke]"""
import sys,json,zlib,numpy as np
from statistics import NormalDist
N_=NormalDist(); Z=lambda a:N_.inv_cdf(1-a/2); L=.02; SEED=int(sys.argv[1]); SHARD=int(sys.argv[2]); SM=len(sys.argv)>4; F="f4"
REP=200 if SM else 4000; M=18; CSE=.003; NOISE=.015
RULES=('A','B','C20','C10','C05','F20')
def shp(g,k,size):
    if k=='normal': return g.standard_normal(size,F)
    if k in('skew','nskew'): x=(g.gamma(2,1,size)-2)/2**.5; return x if k=='skew' else -x
    return g.standard_t(3,size)/3**.5
def experiment(g,n,tau,U,P,S,rho,V,cP,divs,shape='normal',bias=0.,width=1.):
    """n experiments of S settings; U,P,cP length-S truths. Returns {rule: [n,S,len(divs)] bool}. divs: 2^(attempt-1) values."""
    r=rho**.5; q=(1-rho)**.5; tp=.6*tau
    def dev(shape_n,k):          # deviations of U and P, correlated across settings (last axis)
        a=q*shp(g,k,shape_n); b=q*g.standard_normal(shape_n,F)
        if r: a=a+r*shp(g,k,shape_n[:-1]+(1,)); b=b+r*g.standard_normal(shape_n[:-1]+(1,),F)
        return a,.8*a+.6*b
    tu,tq=dev((n,S),shape); xu,xp=dev((n,V,S),shape)          # truth and vectors come from one distribution
    xu=tau*xu+NOISE*g.standard_normal(xu.shape,F); xp=tp*xp+.6*NOISE*g.standard_normal(xp.shape,F)
    xu+=(U-tau*(width*tu-bias))[:,None,:]; xp+=(P-tp*(width*tq-bias))[:,None,:]
    mu,mp=xu.mean(1),xp.mean(1); su,sp=xu.std(1,ddof=1),xp.std(1,ddof=1)
    e1=g.standard_normal((n,S,M)); e2=.5*e1+.75**.5*g.standard_normal((n,S,M))
    cu=(U[:,None]*np.linspace(0,2,M)+CSE*e1).min(2); cp=(cP[:,None]+CSE*e2).min(2)
    t=((mp[:,None,:]-xp)/sp[:,None,:]).max(2)                  # studentised overshoot of the worst setting, vector by vector
    out={k:np.zeros((n,S,len(divs)),bool) for k in RULES}
    for j,d in enumerate(divs):
        a=.05/(S*d); z=Z(a)
        ok=np.zeros((n,S),bool) if V<100*S*d else (mu-z*su/V**.5>0)&(np.quantile(xu,a/2,axis=1)>0)
        ok&=(mp>=0)&(mp-z*sp/V**.5>=-L)&(cu-z*CSE>=-L)&(cp-z*CSE>=-L)
        out['A'][:,:,j]=ok; out['B'][:,:,j]=ok&(np.quantile(xp,a/2,axis=1)>=-L)
        for k,gm in(('C20',.2),('C10',.1),('C05',.05)):
            out[k][:,:,j]=ok&(mp-np.quantile(t,1-gm/d,axis=1)[:,None]*sp>=-L)
        out['F20'][:,:,j]=ok&(np.quantile(xp,.2/(S*d),axis=1)>=-L)      # the same share split evenly, no joint reading
    return out
res=[]; COUNT=[0,0.]
def run(name,tau,U,P,S=1,rho=0.,cP=None,att=1,**kw):
    w=max(400,100*S*2**(att-1))*S*att/(1 if S*att==1 else 2); i=int(COUNT[0]>COUNT[1]); COUNT[i]+=w      # the lighter shard takes the next world
    if i!=SHARD: return
    U,P=np.broadcast_to(U,S).astype(float),np.broadcast_to(P,S).astype(float); cP=np.zeros(S) if cP is None else np.broadcast_to(cP,S).astype(float)
    T=S*att; divs=[2**j for j in range(att)]; V=max(400,100*S*divs[-1]); hit={k:[] for k in RULES}
    g=np.random.default_rng([SEED,zlib.crc32(repr((name,tau,S,rho,att,sorted(kw.items()))).encode())])
    b=max(1,min(200,int(6e6/(V*T)))); n=0; R=REP if T==1 else REP//2
    while n<R:
        if att==1: o=experiment(g,b,tau,U,P,S,rho,V,cP,divs,**kw); [hit[k].append(o[k][:,:,0].any(1)[:,None]) for k in RULES]
        else:      # attempts share the calibrated history (truth's deviation) only through rho; each its own level
            parts=[experiment(g,b,tau,U,P,S,rho,V,cP,divs,**kw) for _ in range(att)]
            [hit[k].append(np.stack([parts[j][k][:,:,j].any(1) for j in range(att)],1)) for k in RULES]
        n+=b
    r=dict(world=name,tau_P=round(.6*tau,4),S=S,rho=rho,att=att,n=n,**{k:v for k,v in kw.items()})
    r['pass']={k:round(float(np.concatenate(hit[k]).any(1).mean()),4) for k in RULES}; res.append(r); print(r,flush=True)
TAU=(.002,.01,.02,.04,.08); G=.2
def one(x,S,other): v=np.full(S,other,float); v[0]=x; return v
for tau in TAU:
    for p in(-.06,-.03,-.02,-.01,-.005,0.,.02,.06,.12): run(f'P {p}',tau,G,p)
    for p in(-.02,0.): run(f'gain .1, P {p}',tau,.1,p)
    for S in(4,12):
        for rho in(0.,.5,.9):
            for p in(-.02,0.,.12): run(f'P {p} everywhere',tau,G,p,S=S,rho=rho)
            for p in(0.,.12): run(f'one setting gains, P {p}',tau,one(G,S,0.),one(p,S,0.),S=S,rho=rho)
            run('one setting loses P, rest neutral',tau,G,one(-.02,S,0.),S=S,rho=rho)
for tau in(.02,.04,.08):
    for S in(1,4):
        for rho in(0.,.9):
            if S==1 and rho: continue
            for p in(-.02,0.): run(f'attempts, P {p}',tau,G,p,S=S,rho=rho,att=5 if S==1 else 3)
    for kw in(dict(shape='skew'),dict(shape='nskew'),dict(shape='t3'),dict(bias=1.),dict(width=2.)):
        for p in(-.02,0.): run(f'misfit, P {p}',tau,G,p,**kw)
    for u in(0.,.25,.5,.75,1.): run(f'cells see all but {u} of a loss of .02',tau,G,-.02,cP=-.02*(1-u))
json.dump(res,open(sys.argv[3],'w'),indent=0)
```

</details>

<details><summary>judge.py</summary>

```python
"""The registered lines. usage: judge.py files..."""
import json,sys; from statistics import NormalDist as D
r=[x for f in sys.argv[1:] for x in json.load(open(f))]; N=D()
get=lambda **k:[x for x in r if all(x.get(a)==b for a,b in k.items())]
def line(name,bad,n): print(name,'checked',n,'violations',len(bad)); [print('   ',b) for b in bad[:10]]; return not bad
V={}
for K in('C20','C10','C05','B','F20'):
    cap={'C20':.20,'C10':.10,'C05':.05}.get(K,.20); print('=====',K)
    plain=[x for x in r if not any(k in x for k in('shape','bias','width')) and 'cells' not in x['world']]
    a=[x for x in plain if x['att']==1 and any(s in x['world'] for s in('P -0.02','P -0.03','P -0.06'))]
    l1=line('L1 harm',[(x['world'],x['tau_P'],x['S'],x['rho'],x['pass'][K],x['pass']['A']) for x in a if x['pass'][K]>cap+.02],len(a))
    a=[x for x in plain if x['att']>1 and '-0.02' in x['world']]
    l1b=line('L1b attempts',[(x['world'],x['tau_P'],x['S'],x['rho'],x['pass'][K],x['pass']['A']) for x in a if x['pass'][K]>2*cap+.02],len(a))
    a=[x for x in plain if x['att']==1 and x['S']==1 and x['world'].split('P ')[-1] in('0.0','0.02','0.06','0.12')]
    l2=line('L2 power, one setting',[(x['world'],x['tau_P'],x['pass'][K],x['pass']['A']) for x in a if x['pass'][K]<x['pass']['A']-.05],len(a))
    a=[x for x in plain if x['world']=='one setting gains, P 0.12']
    l3=line('L3 power, one good setting of several',[(x['world'],x['tau_P'],x['S'],x['rho'],x['pass'][K],x['pass']['A']) for x in a if x['pass'][K]<x['pass']['A']-.10],len(a))
    a=[x for x in r if 'shape' in x and '-0.02' in x['world']]
    l4=line('L4 wrong shape',[(x['shape'],x['tau_P'],x['pass'][K],x['pass']['A']) for x in a if x['pass'][K]>cap+.05],len(a))
    V[K]=l1 and l1b and l2 and l3 and l4; print('OUTCOME',K,'better than adopted' if V[K] else 'not better')
print('===== frontier (one setting, gain .2): neutral pass a rule could reach at each harm pass')
for t in(.0012,.006,.012,.024,.048):
    h,n=get(world='P -0.02',tau_P=t,S=1,att=1),get(world='P 0.0',tau_P=t,S=1,att=1)
    h=[x for x in h if not any(k in x for k in('shape','bias','width'))]; n=[x for x in n if not any(k in x for k in('shape','bias','width'))]
    if h and n: print(t,{k:(h[0]['pass'][k],n[0]['pass'][k],round(N.cdf(N.inv_cdf(min(max(h[0]['pass'][k],1e-9),1-1e-9))+.02/t),3)) for k in h[0]['pass']})
```

</details>
