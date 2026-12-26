# 上线后分阶段加仓（#5301，2026-12-27）：预登记

状态：**预登记。** 任何比较运行之前写定并提交，之后不改。只做实验，不改产品、技能或 Live；不是投资建议，不说该投多少钱，也不评价任何真实候选。

所有者：2026-12-12「#5301 就按这个建议」；2026-12-27「继续派发其他issue修复」。

## 1. 问题

候选通过关线测试并上线后，先用小仓位，看新数据再加仓或停止，能不能让没有真本事的候选少亏钱，又不让真候选损失太多？

**没有事先定下的界限，所以这个实验只描述，不判通过或失败。** 等多久、少赚多少、错停多少可以接受，由所有者看着结果定。推荐、关线测试和准入都不变，规则 A 的 U 和 P 按构造不动。

## 2. issue 写下之后变了什么

- 关线规则改成紧缩夏普门槛。`powersim4` 的世界是按旧目标校准的，不用。
- **用最新的世界**：[#6449 第三次](https://github.com/qOeOp/trade/blob/11bab725795e29c1aaa361947e6836865f7f7404/docs/plans/plateau-any-registration-20261227.zh.md)的 `real`（今天真实的关线），470 个校准通过的向量、原来 14 条线的结构。脚本重建后哈希一致。留出期字段读入前清空。
- **产品已有一道停止**：每个 Live 运行从最高点回撤 15% 必停（`engine/live_stop.py` 的 `BRAKE_MAX`，只能更紧）。所有组都带着它，包括对照。
- 产品按钱包余额定仓位，所以"小仓位"就是放小钱包；加仓等于另起一次运行，要重做按钱包的回放证据，回撤从新的起点算。

## 3. 方法来源

- **置信序列**：[Waudby-Smith 等 2024](https://doi.org/10.1214/24-aos2408)（同行评审，读了 arXiv 2103.06476 全文相关节）。单侧界用命题 B.1；命题 2.5 与 B.2 允许均值和方差随时间变、观测有鞅式依赖，只要求略高于二阶的矩。它是渐近的，所以本实验自己核对误报率。
- 厚尾的另一种做法是 [Wang 与 Ramdas 2023](https://doi.org/10.1016/j.spa.2023.05.007) 的 Catoni 式界，要事先知道方差上界，这里没有，不用。直接给夏普做置信序列的只找到一篇未经评审的 2026 年预印本，自己写明有条件，不用。
- **自相关**：按周合计后再算界。实测 11 条线 103 个运行的开发期日收益：超额峰度中位 7.9（10%–90%：1.9–38.5），一阶自相关中位 0.02，周收益的积分自相关时间中位 1.0。
- **仓位**：参数不确定时应缩小下注（[Baker 与 McHale 2013](https://doi.org/10.1287/deca.2013.0271)，只读了摘要）；忽略自相关的止损会停掉过多有本事的人（[Bailey 与 López de Prado 2015](https://doi.org/10.21314/jor.2015.317)，只读了摘要）。
- **上线后变差**：215 个投行策略上线后夏普中位降 73%（[Suhonen 等 2017](https://doi.org/10.3905/jpm.2017.43.2.090)，只读了摘要）。用作悲观情形。

## 4. 做法

三种安排，各有 5% 与 20% 两档错误率；后两种再各有"第一段用 Paper"的版本。

| 组 | 第一段 | 何时加到全额 | 何时停 |
|---|---|---|---|
| `full`（对照） | 全额 | — | 只有 15% 回撤 |
| `stop` | 全额 | — | 夏普上界低于 0.5 |
| `cs`（issue 的提议） | 25% | 夏普下界高于 0 | 同上 |
| `ramp`（按日历） | 25% | 满 26 周且累计收益为正；否则每 4 周再看 | 同上 |
| `csP`、`rampP` | Paper，0 真钱 | 同 `cs`、`ramp` | 同上 |

- 每周看一次，满 12 周才开始判；界在第 52 周附近最紧。停了就不再开。Paper 阶段没有回撤停止。
- 第一段用别的比例不用另跑：时间表与比例无关，盈亏在 Paper（0）与全额之间按比例变化。
- Paper 成交偏乐观，产品只说了方向。所以另报 Paper 多显示 0.5 夏普的版本；0.5 是假设。

**收益**：从上面 103 个运行的开发期日收益（去掉均值、统一方差）里按 20 天一块重抽，加上设定的真实夏普。盈亏是占"打算投入的全额"的百分比，不复利，成本已含在夏普里。

**格子**：真实夏普 −1、−0.5、0、0.5、1、1.5、2、3 × 年波动 15%、30%，各 20,000 个候选，两年。另报：没有 15% 回撤停止；本事在半年后消失（1.5 变 −0.5）；四年；四年里界的误报率。

**总体**：470 个向量 × 14 条线 × 每处 20 条，取通过关线的候选，用它们的真实夏普和波动。另报两种悲观情形：真实夏普打 73% 的折扣；整体减 1。历史范围取各向量均值的 2.5%–97.5%。

**小账户**：Binance 每单最低 5 USDT（今天 517 个合约里 511 个；5 个是 20，BTC 是 50）。20 个合约、权重不等，低于最低额的不成交。按"全额时平均一单是最低额的 1、5、25 倍"三档报告。

## 5. 报什么，怎样读

1. 界是否可靠：四年误报率应不超过 5% 与 20%。超过就写明，那一档不作结论。
2. 每组在真实夏普 −0.5 与 1.5 上的两年平均盈亏、最差 5%、到全额的时间、错停比例。
3. **选择力**：同一组里，1.5 的平均仓位 ÷ −0.5 的平均仓位，再除以对照的同一比值。等于 1 就是"只不过投得少"，一直用小仓位也一样。两个种子都 ≥ 1.1，才说这种安排能分辨好坏。
4. **划算的分界**：候选里没有本事（−0.5）的要占多少，少亏的才抵得过真候选（1.5）少赚的。
5. 总体上的净差。

用一个没见过结论的新子 Agent 反驳。

## 6. 预测（看结果之前）

- `cs` 两年内很少加到全额（1.5 时不到三成），实际上是长期 25% 仓位；选择力约 1.1–1.3。
- 5% 档的停止规则几乎不触发，15% 回撤先停。
- `ramp` 让真候选少赚约三成，坏候选少亏约四成。
- 总体上没有本事的候选占比低（约 3%），所有分阶段安排的净差都为负；悲观情形下变号。

## 7. 局限（事先写明）

世界里留出期与上线后的真实夏普相同，除非另写；真实的退化多大不知道。一次只看一个候选，不看几个候选分钱。盈亏平均值看不见人对亏损的承受力，所以同时报最差 5%。

## 8. 脚本

只用编造的收益冒过烟：极好的候选很快到全额，极差的被停，盈亏与手算一致。

shape.py sha256 `4b534eb7b94c917c5a2d6d061c07696902d1347cab38645b8a97eaf1b34e7ba2`

<details><summary>shape.py</summary>

```python
"""Pooled shape of past research runs' DEVELOPMENT daily returns (never holdout): one run per line and rule version; aggregates only. Also saves demeaned, unit-variance paths for the block bootstrap."""
import csv,sys,numpy as np
from collections import defaultdict
from datetime import datetime,timezone
csv.field_size_limit(10**9); D="/private/tmp/euler-rule-a2-20261223/data"; O=sys.argv[1]
ns=lambda s: datetime.fromisoformat(s.replace("Z","+00:00")[:10]).replace(tzinfo=timezone.utc).timestamp()*1e9
P=[]; meta=[]
for g in("v04","v05","v06","v07","v08"):
    rd=lambda n:list(csv.DictReader(open(f"{D}/{g}.{n}.csv")))
    L={l["line_id"]:l for l in rd("lines")}; T={}; 
    for t in rd("trials"):
        if t["purpose"]=="research" and t["line_id"] in L: T[t["trial_id"]]=t
    R=defaultdict(list)
    for r in rd("ret"):
        t=T.get(r["trial_id"])
        if t is None: continue
        l=L[t["line_id"]]; x=int(r["ts_event_ns"])
        if max(ns(t["s"]),ns(l["dev_start"]))<=x<min(ns(t["e"]),ns(l["dev_end"])): R[r["trial_id"]].append((x,float(r["native_return"])))
    seen=defaultdict(int)
    for k,v in R.items():
        a=np.array([q for _,q in sorted(v)]); c=(g,T[k]["line_id"])
        if len(a)>=700 and a.std()>0 and (a!=0).mean()>.5 and seen[c]<12: seen[c]+=1; P.append((a-a.mean())/a.std()); meta.append((c,a.std()*365**.5))
def acf(z,k): return (z[k:]*z[:-k]).mean()
def geyer(z):
    s=1.;k=1
    while k+1<len(z)//3:
        q=acf(z,k)+acf(z,k+1)
        if q<=0: break
        s+=2*q; k+=2
    return s
q=lambda x: np.quantile(x,[.1,.5,.9]).round(2).tolist()
print("runs",len(P),"lines",len({m[0] for m in meta}))
print("excess kurtosis",q([(z**4).mean()-3 for z in P]),"skew",q([(z**3).mean() for z in P]))
print("acf1",q([acf(z,1) for z in P]),"tau_int daily",q([geyer(z) for z in P]),"tau weekly",q([geyer((lambda w:(w-w.mean())/w.std())(z[:len(z)//7*7].reshape(-1,7).sum(1))) for z in P]))
print("acf1 of squares",q([np.corrcoef(z[1:]**2,z[:-1]**2)[0,1] for z in P]),"annual vol",q([m[1] for m in meta]))
_,ix=np.unique([str(m[0]) for m in meta],return_inverse=True)
np.savez(O,z=np.concatenate(P),n=[len(z) for z in P],line=ix)
```

</details>

world.py sha256 `acb15d34cc9f51f87d81ad9ced80367ea51670d7382349bc48eaccf55e03cd03`

<details><summary>world.py</summary>

```python
"""Candidates that pass today's closing rule in the newest calibrated world (plat3_sim mode "real", 470 vectors x 14 past lines). Saves, for every simulated
line that ends with a recommendation: vector, line, true out-of-sample Sharpe, line volatility.  usage: world.py PER PART PARTS OUT"""
import sys,numpy as np; sys.path.insert(0,"world")
import plat3_sim as P
S,G,Q=P.S,P.G,P.Q; S.NAMES=G.S.NAMES; per,part,parts,out=int(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3]),sys.argv[4]
H,rho,A=P.setup("w"); rows=[]
for i,v in enumerate(A):
    if i%parts!=part: continue
    p=S.params(v,H,rho)
    for j,l in enumerate(H):
        L=P.walk(l,p,per,[202612275,i,j],"real"); k=Q.close(L,L["act"]); t=Q.value(L,k)[2]; q=k>=0; rows.append(np.stack([np.full(q.sum(),i),np.full(q.sum(),j),t[q],np.full(q.sum(),l["vol"])],1))
np.savez(out,x=np.concatenate(rows),lines=per*len(H)*len([i for i in range(len(A)) if i%parts==part]),vectors=len(A))
```

</details>

stage.py sha256 `ade076c4b22e5bca8c4caf72d0f48649316ee92f84c43ba557e916552954476b`

<details><summary>stage.py</summary>

```python
"""#5301: staged size after Live admission, on simulated candidates. P&L is in % of the intended full capital, not compounded.
usage: stage.py cells SEED OUT | small SEED OUT | world SEED OUT | smoke"""
import sys,math,json,glob,numpy as np
Y=365; DAYS=728; F0=.25; HURDLE=.5; WAIT=26; BURN=12; BLOCK=20; BRAKE=.15; TSTAR=52
def paths(rng,C,days,B):
    """C standardized forward paths: a past line at random, one of its runs, circular blocks of BLOCK days of its demeaned development returns."""
    z,n,line=B["z"],B["n"],B["line"]; at=np.concatenate([[0],np.cumsum(n)[:-1]]); m=line.max()+1; by=[np.flatnonzero(line==a) for a in range(m)]; l=rng.integers(0,m,C)
    r=np.array([by[a][rng.integers(len(by[a]))] for a in l]); K=-(-days//BLOCK); s=(rng.random((C,K))*n[r][:,None]).astype(int); ix=(s[:,:,None]+np.arange(BLOCK)).reshape(C,-1)[:,:days]%n[r][:,None]
    return z[at[r][:,None]+ix].astype("f4")
def half(t,sd,a):
    """One-sided Gaussian-mixture asymptotic confidence sequence (Waudby-Smith et al. 2024, Prop. B.1), tightest near TSTAR weeks."""
    r2=(-2*math.log(2*a)+math.log(-2*math.log(2*a)+1))/TSTAR; return sd*np.sqrt(2*(t*r2+1)/(t*t*r2)*np.log1p(np.sqrt(t*r2+1)/(2*a)))
# name: (first size, step rule, level, Sharpe added to what Paper shows)
ARMS={"full":(1.,None,None,0),"stop5":(1.,None,.05,0),"stop20":(1.,None,.2,0),"cs5":(F0,"cs",.05,0),"cs20":(F0,"cs",.2,0),"ramp5":(F0,"ramp",.05,0),"ramp20":(F0,"ramp",.2,0),
      "cs5P":(0.,"cs",.05,0),"cs20P":(0.,"cs",.2,0),"ramp5P":(0.,"ramp",.05,0),"ramp20P":(0.,"ramp",.2,0),"ramp20P+":(0.,"ramp",.2,.5),"cs20P+":(0.,"cs",.2,.5)}
def run(z,S,vol,arm,brake=BRAKE,book=None):
    """S: [C] or [C, days] true Sharpe. book: (mean share, risk share) traded at each size {F0, 1}, or None. Returns per candidate: P&L %, mean size, week of full size (-1), stopped by the rule, by the brake."""
    f0,step,a,bias=ARMS[arm]; C,D=z.shape; S=np.broadcast_to(S[:,None] if S.ndim==1 else S,(C,D)); u=(z+S/math.sqrt(Y))/math.sqrt(Y); v=np.broadcast_to(vol,(C,))
    full=np.full(C,f0==1); wk=np.where(full,0,-1); on=np.ones(C,bool); ru,br=np.zeros(C,bool),np.zeros(C,bool); pnl,size=np.zeros(C),np.zeros(C); e,pk=np.ones(C),np.ones(C); s1,s2,n=np.zeros(C),np.zeros(C),np.zeros(C)
    for w in range(D//7):
        f=np.where(full,1.,f0); week=np.zeros(C)
        if book is None: m=k=np.ones(C)
        else: m,k=(np.where(full|(f0==0),book[1][i],book[F0][i]) for i in(0,1))      # Paper trades the intended book
        for d in range(w*7,w*7+7):
            x=(k*z[:,d]+m*S[:,d]/math.sqrt(Y))/math.sqrt(Y); g=on.copy(); r=x*v; pnl+=g*f*r; size+=g*f*(m if book is not None else 1); week+=x+(~full&(f0==0))*bias/Y
            live=g&(f>0); e=np.where(live,e+r,e); pk=np.maximum(pk,e)
            if brake: hit=live&(e<=pk*(1-brake)); br|=hit; on&=~hit
        traded=k>0; s1+=on*traded*week; s2+=on*traded*week**2; n+=on*traded; ok=on&(n>=BURN); nn=np.maximum(n,2); mu=s1/nn; sd=np.sqrt(np.maximum(s2/nn-mu**2,1e-12))
        if a is None: continue
        h=half(nn,sd,a); out=ok&(mu+h<HURDLE*sd*math.sqrt(7/Y)); ru|=out; on&=~out
        if step:
            up=on&ok&~full&((mu-h>0) if step=="cs" else (n>=WAIT)&((n-WAIT)%4==0)&(mu>0)); full|=up; wk[up]=w+1; e=np.where(up,1.,e); pk=np.where(up,1.,pk)
    return np.stack([100*pnl,size/D,wk,ru,br],1)
def summary(x):
    p,s,w,ru,br=x.T; reach=lambda k:float(((w>=0)&(w<=k)).mean()); d=dict(pnl=p.mean(),se=p.std()/len(p)**.5,med=np.median(p),q05=np.quantile(p,.05),size=s.mean(),full26=reach(26),full52=reach(52),full104=reach(104),rule=ru.mean(),brake=br.mean()); return {k:round(float(v),4) for k,v in d.items()}
def cells(seed,B,C=20000):
    out={}; g=lambda *k:np.random.default_rng([seed,*k])
    for S in(-1,-.5,0,.5,1,1.5,2,3):
        z=paths(g(1),C,DAYS,B)
        for vol in(.15,.3):
            for br in(BRAKE,None) if S in(-.5,1.5) else (BRAKE,): out[f"S={S} vol={vol}"+("" if br else " nobrake")]={a:summary(run(z,np.full(C,float(S)),vol,a,br)) for a in ARMS}
    z=paths(g(2),C,DAYS,B); t=np.arange(DAYS)
    for S,n in((1.5,"dies"),): out["S=1.5 for 26 weeks then -0.5 vol=0.15"]={a:summary(run(z,np.broadcast_to(np.where(t<182,1.5,-.5),(C,DAYS)),.15,a)) for a in ARMS}
    z=paths(g(3),C//2,DAYS*2,B)
    for S in(-.5,1.5): out[f"S={S} vol=0.15 four years"]={a:summary(run(z,np.full(C//2,S),.15,a)) for a in ARMS}
    z=paths(g(4),C//2,DAYS*2,B)                                    # is the bound valid on these returns: how often does it ever err in four years, without the brake
    for S,k in((0.,2),(.5,3)): out[f"validity S={S}"]={a:summary(run(z,np.full(C//2,S),.15,a,None)) for a in("stop5","stop20","cs5","cs20")}
    return out
def small(seed,B,C=20000,N=20):
    out={}; rng=np.random.default_rng([seed,5]); w=np.exp(.7*rng.standard_normal((C,N))); w/=w.sum(1,keepdims=True); tot=(w**2).sum(1)
    for k in(1,5,25):                                              # the average order at full size, in units of the venue's minimum
        bk={f:(np.where(w*N*k*f>=1,w,0).sum(1),np.sqrt((np.where(w*N*k*f>=1,w,0)**2).sum(1)/tot)) for f in(F0,1)}
        for S in(-.5,1.5):
            z=paths(np.random.default_rng([seed,6]),C,DAYS,B); r={a:summary(run(z,np.full(C,S),.15,a,book=bk)) for a in("full","cs20","ramp20","cs20P","ramp20P")}; out[f"k={k} S={S}"]=dict(r,traded={str(f):round(float(bk[f][0].mean()),3) for f in bk},none={str(f):round(float((bk[f][0]==0).mean()),3) for f in bk})
    return out
def world(seed,B):
    d=[np.load(f) for f in sorted(glob.glob("cand_*.npz"))]; x=np.concatenate([q["x"] for q in d]); lines=sum(int(q["lines"]) for q in d); i=x[:,0].astype(int); S=x[:,2]; V=int(d[0]["vectors"]); rng=np.random.default_rng([seed,7]); cl=np.digitize(S,[1e-12,.5,1,1.5]); per=lines/V
    lab=["<=0","0-0.5","0.5-1","1-1.5",">=1.5"]; share=np.stack([np.bincount(i,cl==c,V)/np.maximum(np.bincount(i,minlength=V),1) for c in range(5)],1); out=dict(lines=lines,rec=len(x)/lines,share={l:[round(float((cl==c).mean()),4),*np.quantile(share[:,c],[.025,.975]).round(4).tolist()] for c,l in enumerate(lab)},quant=np.quantile(S,[.05,.25,.5,.75,.95]).round(3).tolist())
    for name,shift in(("as calibrated",lambda s:s),("true Sharpe cut by 73%",lambda s:np.where(s>0,.27*s,s)),("true Sharpe less 1",lambda s:s-1)):
        T=shift(S); res={}; z=paths(np.random.default_rng([seed,8]),len(S),DAYS,B); base=None
        for a in ARMS:
            r=run(z,T,x[:,3],a); m=summary(r); m["pnl_le0"]=float(r[T<=0,0].sum()/len(T)); base=r[:,0] if a=="full" else base; q=r[:,0]-base; vm=np.bincount(i,q,V)/np.maximum(np.bincount(i,minlength=V),1); m["diff"]=float(q.mean()); m["diff_range"]=np.quantile(vm,[.025,.975]).round(3).tolist(); res[a]=m
        out[name]=dict(le0=float((T<=0).mean()),lt05=float((T<.5).mean()),arms=res)
    return out
if __name__=="__main__":
    B=dict(np.load("paths.npz"))
    if sys.argv[1]=="smoke":
        rng=np.random.default_rng(0); B=dict(z=rng.standard_t(5,4000)/math.sqrt(5/3),n=np.array([2000,2000]),line=np.array([0,1])); z=paths(rng,400,DAYS,B); x=run(z,np.full(400,40.),.15,"cs5"); print("huge edge: full size soon",summary(x)); x=run(z,np.full(400,-40.),.15,"cs5",None); print("huge loss: rule stops",summary(x)); f=run(z,np.full(400,1.),.15,"full",None); print("linear: ",abs(f[:,0]-100*.15*(z.sum(1)+DAYS/math.sqrt(Y))/math.sqrt(Y)).max()); one={a:(np.ones(400),np.ones(400)) for a in(F0,1)}; print("whole book equals no book",abs(run(z,np.full(400,1.),.15,"ramp20",book=one)-run(z,np.full(400,1.),.15,"ramp20")).max()); print(half(np.array([12.,52,104]),1.,.05))
    else: json.dump(dict(cells=cells,small=small,world=world)[sys.argv[1]](int(sys.argv[2]),B),open(sys.argv[3],"w"),indent=1)
```

</details>
