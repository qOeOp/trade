# 平台可以由哪些运行组成：预登记（#6449，2026-12-27）

状态：**预登记。** 正式比较之前写定并推送，第 1–6 节之后不改。变更类别 S4，按[规则 A](../../.agents/skills/product-doctor/references/experiment-acceptance.md)（2026-12-26 重写后）判。只做实验，不改技能。
所有者：「你的任务是想办法处理issue并关闭 不能因为麻烦或者有其他阻塞就直接不尝试」「功效不够的也是深挖 功效不够就像rd一样继续探索」。

## 1. 问题

`research-round` 要求候选过开发期门槛时有平台：**一个**登记过的网格里装着它和它的全部邻点（每个调过的常数上下各一步），全部通过。产品的网格最多 5 点，跑过的候选又不能再登记。所以调了三个以上常数，或自己先跑过的候选，永远拿不出平台。v0.4 与 v0.8 的 6 条线里，14 个调过参的核心有 5 个调了三个以上常数，14 个的运行都来自两次以上的登记。

候选改法分两部分，各算一个设定（s = 2，第一次尝试，水平 2.5%，要 200 个不同向量，现有 470 个）：

- **A**：平台 = 候选已有的运行 + 来自任何登记的邻点；邻点网格**仍算**调参次数（每个核心最多两次）。
- **B**：在 A 之上，邻点网格**不算**调参次数。

## 2. 三组做法（`plat_sim.py`）

三组用同一串随机数。候选调过三个常数，一圈邻点 6 个运行，一步是试过范围的一半，与[此前的网格实验](closing-candidates-experiment-20261224.zh.md)相同。

| 组 | 做法 |
|---|---|
| `cur` | 照字面：单独先跑的候选拿不出平台，不能推荐；只有线自己的调参网格可以。仍在它上面继续改 |
| `count` | 新最好者过门槛就跑一圈邻点（5 + 1，两次登记，正好用完上限）；成立才算过门槛，并从更高的邻点继续改。每个核心一圈；自己有调参网格的核心不再跑 |
| `free` | 同上，但更高的邻点可以再跑它自己的一圈，成立且更高就继续走，直到不再更高、邻点不成立或预算用完；已跑过的点不重跑 |

- A = `count` − `cur`；B = `free` − `count`。`free` − `cur` 只报告。
- **`cur` 对现行规则偏宽**：账本里线自己的调参网格多半也跨了几次登记，照字面同样不算，这里仍算它成立。实际的 Agent 常把一圈拆成几次登记并当作通过，那就是 `count`。
- 只调一两个常数的候选，现行规则可以换一个稍偏的新中心重跑 5 点，两组只差约一个运行，本实验不测。真实的线里只有一部分候选受影响，总体差要按那个比例缩小，正负不变。
- **B 要防的害处**：不计次数等于放开爬坡，可能挑中只在开发期存在的尖峰。模型里有这个作用：曲面只有 `phi_g` 的份额延续到样本外，格子里取 0.3 与 0.9。

## 3. 总体与格子

- **模型与向量**：`grid_sim.py`（sha256 `c9420b6c…`）、`ready_sim.py`（`44910056…`）、`euler_sim.py`（`80ac5b18…`），与登记时逐字节相同；470 个校准通过的向量。
- **线的结构**：原来的 14 条里，本机存档只剩 v0.4 的 1 条和 v0.8 的 5 条（210 个运行）；v0.5–v0.7 的副本已被清理。只取网格形状、窗口长度、波动和否决年数；**没有抽取或读任何留出期收益**（`measure.py`）。
- **替代总体先验收**：在这 6 条线上重跑旧实验的"今天"与 `save`、`reuse`（结果早已公布，不是这次的比较）。"今天"的 U 与 P 要在公布值 0.0602、0.0638 的 1/1.5 到 1.5 倍之内，且 `save` 的 ΔU < 0。不满足，整个实验 **INCONCLUSIVE**。
- 总体：470 个向量 × 6 条线 × 每处 40 条，约 11 万条线。32 格同旧实验，每格 8,000 条线。

## 4. 判决

规则 A 原文，L = 0.02，w = 0.02，a = 2.5%。`judge` 打印三条、范围、噪声占比、每个估计为负的格子。预期 g：旧实验同一总体上 ±0.026 的范围，折算约 0.03。

- A 是 PASS：给出最小文字改动，草稿 PR。B 是 PASS：再加"不计次数"。B 不是 PASS：保留"计入上限"。
- 格子标准误按每条线差的标准差 0.3 至 0.5 估，约 0.003 至 0.006；真差 0 的格子不会误越 −0.02，真差约 −0.01 的格子可能越。若 INCONCLUSIVE 只因这一条，用新种子给那些格子各 200,000 条线再判一次（事先写定，只此一次，算同一次尝试；结论以加大的为准）。
- 一个 FAIL 或 INCONCLUSIVE 照报，不挑设定。

## 5. 预测（看结果之前）

A：U 与 P 都明显提高，PASS，因为照字面几乎没有候选能过。B：U、P 小幅提高；延续 0.3 的格子里可能变差，把握约五成。

## 6. 局限（事先写明）

A 的对照是规则的字面，不是 Agent 实际做的事；所以 A 的 PASS 说明"字面写法会丢掉真策略"，不说明今天的研究会好那么多。邻点要在同一条线、同一窗口与执行身份上跑；挑步长、漏报不成立的邻点，模拟里没有，由文字防住。用一个新的子 Agent 反驳。两个进程，`nice`。

## 7. 脚本

冒烟只用编造的线和随机向量。sha256：plat_sim.py `04d9761ddaca180cbf1752bbce705ae51a687a2b34ff7ac8cb987336684e6236`；measure.py `0b2f98bd27ebaeee2a17dd88df1f8e2c323964e8c7656ad7dcfc2e6ea48777c3`（由[旧的 measure.py](https://github.com/qOeOp/trade/blob/0f2ec4f28/docs/plans/euler-grid-rule-a-second-attempt-20261223.zh.md) 去掉留出期改成）。

<details><summary>plat_sim.py</summary>

```python
"""#6449: what a plateau may be made of. Three processes on the calibrated model of grid_sim (its change, surface and points, unchanged).
  cur    a plateau must be one registered grid (at most 5 points, its centre not run before): a candidate with three tuned constants, run on
         its own first, can never show one; only a line's own tuning grids can
  count  the neighbours may come from any registrations, each of at most 5 points and each a retune: six neighbours are two retunes, the cap,
         so one neighbourhood a core and none on a core that was tuned already
  free   the neighbours do not count: from a neighbour that reads higher the next neighbourhood follows, as far as it holds and rises
usage: plat_sim.py run W STAGE PART PARTS OUT  (STAGE population | cells);  plat_sim.py judge OUT...;  plat_sim.py known W PART PARTS OUT"""
import json,math,sys,os
os.environ.setdefault("OMP_NUM_THREADS","1"); os.environ.setdefault("OPENBLAS_NUM_THREADS","1"); os.environ.setdefault("VECLIB_MAXIMUM_THREADS","1")
import numpy as np, euler_sim as S, ready_sim as Q, grid_sim as G
SEED=202612271; MODES=("cur","count","free"); PER=40; CELL=8000; CHUNK=200; TRIES,STARS=3,10
AX=np.arange(-2,3); LAT=np.stack(np.meshgrid(AX,AX,AX,indexing="ij"),-1).reshape(-1,3); MID=62; STEP=.5
OFF=np.concatenate([np.eye(3,dtype=int),-np.eye(3,dtype=int)]); W5=np.array([25,5,1]); JUMP=OFF@W5       # the six neighbours of a lattice point
def inside(a): return (np.abs(LAT[a][...,None,:]+OFF)<=2).all((-1,-2))      # all six neighbours on the lattice

def field(p,key,i,lines,fc):
    """The tuning surface of core i of each line on the 5 x 5 x 5 lattice around its first run, given that run's own place fc. The same in every arm."""
    C=np.exp(-((AX[:,None]-AX[None])*STEP)**2/(2*p["lam"]**2)); L=np.linalg.cholesky(C+1e-8*np.eye(5)); F=fc.shape[1]
    g=np.stack([np.random.default_rng([*key,40,i,int(s)]).standard_normal((5,5,5,F),"f4") for s in lines])
    g=np.einsum("ai,bj,ck,nijkf->nabcf",L,L,L,g,optimize=True).reshape(len(lines),125,F); k=np.exp(-((LAT*STEP)**2).sum(1)/(2*p["lam"]**2))[None,:,None]
    return k*fc[:,None]+g-k*g[:,MID:MID+1]

def walk(st,p,R,key,mode):
    rng=np.random.default_rng(key); eps=st["episodes"]; nv=st["n_veto"]; nn=2+nv+S.S; T=sum(len(e["x"]) for e in eps); X=T+6*STARS; r=np.arange(R)
    se=np.concatenate([[math.sqrt(S.YEAR/st["dev_days"]),math.sqrt(S.YEAR/730)],np.ones(nv)]); hl,hs=math.sqrt(p["h"]),math.sqrt(1-p["h"])
    read,oos,sk=np.zeros((R,X,2+nv)),np.zeros((R,X)),np.random.default_rng([*key,23]).standard_normal((R,X,S.S)); nb,ep,act=np.full((R,X),-np.inf),np.full((R,X),-1),np.zeros((R,X),bool)
    lev,err,fs,zz,run=np.zeros((R,X,2)),np.zeros((R,X,nn)),np.zeros((R,X,3+nn)),np.zeros((R,X,S.S)),np.zeros((R,4)); used,ns,on,stars=np.zeros(R,int),np.zeros(R,int),np.ones(R,bool),np.zeros(R)
    at_lat=np.full((R,X),MID); slot=np.full((R,len(eps),125),-1); fld={}       # a run's place on its core's lattice; the run at each place; the surfaces drawn so far
    single=np.array([len(e["x"])==1 for e in eps]); starred=np.zeros((R,len(eps)),bool)
    L=p["m"]+p["s"]*rng.standard_normal(R); F=p["bF"]+p["sF"]*rng.standard_normal(R); bd,bo=L+F,L.copy(); be=rng.standard_normal((R,nn)); bf=rng.standard_normal((R,3+nn)); ln=rng.standard_normal((R,nn)); br=np.full(R,-np.inf)
    def put(s,slots,d,o,et,f,i,real):
        a=s[:,None]; dd,oo,ee=G.points(p,d,o,et,f); rd=np.concatenate([dd[...,None],np.repeat(oo[...,None],1+nv,2)],2)+se*ee[...,:2+nv]
        A,B=np.nonzero(real); l,t=s[A],slots[A,B]; read[l,t],oos[l,t],sk[l,t],act[l,t],fs[l,t]=rd[A,B],oo[A,B],ee[A,B,2+nv:],True,f[A,B]; ep[l,t]=i[A]; lev[l,t]=np.stack([d,o],1)[A]; err[l,t]=et[A]
        z=ee[...,2+nv:]; z=z-z.mean(2,keepdims=True); z=z/np.linalg.norm(z,axis=2,keepdims=True)*real[...,None]; zz[l,t]=z[A,B]; K=real.sum(1); used[s]+=K; c=(z@zz[s].transpose(0,2,1))**2; own=((z@z.transpose(0,2,1))**2).sum((1,2))
        run[s]+=np.stack([K,(rd[...,0]*real).sum(1),(rd[...,0]**2*real).sum(1),2*c.sum((1,2))-own],1)
    def gate(): return Q.gate_of(*run.T)
    def around(s,k):
        """The neighbours of run k of lines s that have not run yet; nb of k. Places outside the lattice are not offered (offer())."""
        i=ep[s,k]; F_=np.empty((len(s),125,3+nn))
        for u in np.unique(i):
            q=np.flatnonzero(i==u); new=[a for a in q if (s[a],u) not in fld]
            if new:
                v=field(p,key,int(u),s[new],fs[s[new],slot[s[new],u,MID]])
                for a,w in zip(new,v): fld[(s[a],u)]=w
            for a in q: F_[a]=fld[(s[a],u)]
        here=at_lat[s,k]; pl=here[:,None]+JUMP; old=slot[s[:,None],i[:,None],pl]; miss=old<0; slots=T+6*ns[s][:,None]+np.arange(6); ns[s]+=1; stars[s]+=1; starred[s,i]=True
        put(s,slots,lev[s,k,0],lev[s,k,1],err[s,k],np.take_along_axis(F_,pl[...,None],1),i,miss)
        A,B=np.nonzero(miss); at_lat[s[A],slots[A,B]]=pl[A,B]; slot[s[A],i[A],pl[A,B]]=slots[A,B]; w=np.where(miss,slots,old); x=read[s[:,None],w,0]; nb[s,k]=np.minimum(read[s,k,0],x.min(1)); return w,x
    def offer(s,k): return single[ep[s,k]]&inside(at_lat[s,k])&(ns[s]<STARS)&((mode=="free")|((at_lat[s,k]==MID)&~starred[s,ep[s,k]]))&(mode!="cur")
    at=0
    for i,e in enumerate(eps):
        K=len(e["x"]); d,o,ec=G.change(p,i,R,rng,bd,bo,be,br,nn); x=np.array(e["x"]); f=G.surface(p,x,e["flat"],rng,bf,i); on=on&(used+K<=T-(6 if mode!="cur" else 0)); s=np.flatnonzero(on)
        if len(s):
            sl=np.broadcast_to(at+np.arange(K),(len(s),K)); put(s,sl,d[s],o[s],(hl*ln+hs*ec)[s],f[s],np.full(len(s),i),np.ones((len(s),K),bool)); rd=read[s[:,None],sl,0]; q=np.arange(len(s)); b=rd.argmax(1); top=rd[q,b]; fl=gate()[s]; new=top>br[s]; ok=top>=fl; k=at+b
            if K==1: slot[s,i,MID]=at
            else: nb[s[:,None],sl]=np.minimum(rd,rd[:,S.near(x[None])[0]].min(2)); new&=~ok|(nb[s,k]>=fl)
            if K==1 and mode!="cur":
                go=np.flatnonzero(new&ok)
                go=go[offer(s[go],k[go])&(used[s[go]]+6<=T)&(ns[s[go]]<STARS-TRIES)]; first=True
                while len(go):
                    c=s[go]; w,y=around(c,k[go]); holds=nb[c,k[go]]>=gate()[c]; j=y.argmax(1); a=np.arange(len(go)); up=holds&(y[a,j]>read[c,k[go],0])
                    if first: new[go]=holds; prev=k.copy()
                    else: bad=go[~holds]; k[bad]=prev[bad]           # a neighbour that turns out a peak: back to the point it was reached from
                    prev[go]=k[go]; k[go[up]]=w[a,j][up]; first=False
                    if mode!="free": break
                    go=go[up]; go=go[offer(s[go],k[go])&(used[s[go]]+6<=T)&(ns[s[go]]<STARS-TRIES)]
            c,k=s[new],k[new]; br[c],bd[c],bo[c],be[c],bf[c]=read[c,k,0],lev[c,k,0],lev[c,k,1],ec[c],fs[c,k]
        at+=K
    mid=stars.copy(); tried=np.zeros((R,X),bool); go=np.ones(R,bool)
    for t in range(TRIES):
        fl=gate(); can=np.isfinite(nb); q=np.argwhere(act&~can&(read[...,0]>=fl[:,None])); may=np.zeros((R,X),bool)
        if len(q): may[q[:,0],q[:,1]]=offer(q[:,0],q[:,1])
        ok=act&(read[...,0]>=fl[:,None])&~tried&np.where(can,nb>=fl[:,None],may); k=np.where(ok,read[...,0],-np.inf).argmax(1); go&=ok.any(1); tried[r,k]|=go; c=np.flatnonzero(go&~np.isfinite(nb[r,k]))
        if len(c): around(c,k[c])
        go&=nb[r,k]<gate()
    out=Q.finish(st,p,R,key,read,oos,sk,nb,ep,act); out.update(mid=mid,stars=stars); return out

def job(st,p,R,key):
    """[modes, R, 7]: U, P, recommended, recommended with true Sharpe <= 0, runs, neighbourhoods, true Sharpe of the recommended (0 without)."""
    out=[]
    for m in MODES:
        L=walk(st,p,R,key,m); k=Q.close(L,L["act"]); u,q,t=Q.value(L,k); out.append(np.stack([u,q,k>=0,(k>=0)&(t<=0),L["act"].sum(1),L["stars"],t],1))
    return np.stack(out).astype("f4")

def setup(W):
    H=S.load(W); rho=float(np.mean([e["rho"] for l in H for e in l["episodes"] if len(e["x"])>1 and not e["flat"] and e["rho"] is not None])); A=np.load(f"{W}/vectors.npz")["accepted"]; return H,rho,A
def main():
    cmd=sys.argv[1]
    if cmd in("run","known"):
        S.NAMES=G.S.NAMES; W=sys.argv[2]; H,rho,A=setup(W); ps=[S.params(v,H,rho) for v in A]
        if cmd=="known":            # grid_sim's own three arms on these lines, against the published readings
            part,parts,out=int(sys.argv[3]),int(sys.argv[4]),sys.argv[5]; x=[G.job((l,p,12,[SEED,3,i,j],0,"ledger")).mean(1) for i,p in enumerate(ps) if i%parts==part for j,l in enumerate(H)]; np.savez(out,x=np.array(x)); return
        stage,part,parts,out=sys.argv[3],int(sys.argv[4]),int(sys.argv[5]),sys.argv[6]
        if stage=="population": ix=[i for i in range(len(ps)) if i%parts==part]; x=np.stack([np.stack([job(l,ps[i],PER,[SEED,1,i,j]) for j,l in enumerate(H)]) for i in ix]); np.savez_compressed(out,x=x,ix=ix)
        else:
            med={k:float(np.median(A[:,i])) for i,k in enumerate(S.NAMES)}; med["n"]=float(np.median([p["n"] for p in ps])); cs=list(Q.cells(med).items()); names=[n for c,(n,_) in enumerate(cs) if c%parts==part]
            x=np.stack([np.concatenate([job(st,p,CHUNK,[SEED,2,c,b]) for b in range(CELL//CHUNK)],1) for c,(n,(st,p)) in enumerate(cs) if c%parts==part]); np.savez_compressed(out,x=x,names=names)
    else: judge(sys.argv[2:])

def judge(files):
    """Rule A as in force: s = 2 settings (each part of the change against the process without it), first attempt."""
    pop=[np.load(f) for f in files if "pop" in f]; cel=[np.load(f) for f in files if "cell" in f]; x=np.concatenate([d["x"] for d in pop]).astype(float); c=np.concatenate([d["x"] for d in cel]).astype(float); names=np.concatenate([d["names"] for d in cel])
    V=len(x); s=2; a=.05/s; z=S.ND.inv_cdf(1-a/2); print("vectors",V,"needed",100*s,"population lines",x[:,:,0].shape[0]*x.shape[1]*x.shape[3])
    lab=["U","P","rec","noise","runs","stars","true"]; m=x.mean((0,1,3)); [print(n,dict(zip(lab,m[i].round(4)))) for i,n in enumerate(MODES)]
    for new,old,title in((1,0,"A: neighbours from any registrations (count vs cur)"),(2,1,"B: neighbours outside the cap (free vs count)"),(2,0,"both together, reported only")):
        d=x[:,:,new]-x[:,:,old]; vm=d.mean((1,2))[:,:2]; se=vm.std(0,ddof=1)/V**.5; e=vm.mean(0); nz=(d[...,:2].var(2,ddof=1).mean(1)/(d.shape[1]*d.shape[2])).mean(0); tau2=np.maximum(vm.var(0,ddof=1)-nz,0)
        rg=lambda l:np.quantile(vm,[l/2,1-l/2],axis=0); g=1.96*vm[:,0].std(ddof=1)+.84*tau2[0]**.5; r,r95=rg(a),rg(.05); cd=c[:,new]-c[:,old]; cm,cs=cd[...,:2].mean(1),cd[...,:2].std(1,ddof=1)/cd.shape[1]**.5; low=cm-z*cs
        one=e[0]-z*se[0]>0 and r[0][0]>0; two=e[1]>=0 and e[1]-z*se[1]>=-.02; three=(low>=-.02).all(); passed=V>=100*s and one and two and three
        proven=e[0]-1.96*se[0]>0 and r95[0][0]>0; fail=not passed and ((r95[1][0]<min(g,.02) and not proven) or (r95[1]<-.02).any())
        print("==",title); print(" dU %.4f [%.4f, %.4f] range [%.4f, %.4f]"%(e[0],e[0]-z*se[0],e[0]+z*se[0],*r[:,0])," dP %.4f [%.4f, %.4f] range [%.4f, %.4f]"%(e[1],e[1]-z*se[1],e[1]+z*se[1],*r[:,1])," noise share",(nz/vm.var(0,ddof=1)).round(2),"g %.4f"%g)
        print(" clauses",one,two,three,"->","PASS" if passed else "FAIL" if fail else "INCONCLUSIVE")
        for i in np.flatnonzero((cm<0).any(1)): print("   ",names[i],"dU %.4f (low %.4f) dP %.4f (low %.4f)"%(cm[i,0],low[i,0],cm[i,1],low[i,1]))
if __name__=="__main__": main()
```

</details>

<details><summary>measure.py</summary>

```python
"""Ledger history -> W/data/history.json (tuning episodes, their coordinates, the calibration readings' inputs) and
W/data/cross.json (correlation of the runs of two lines, development and holdout).
Usage (repository root): uv run --frozen python measure.py W GEN [GEN ...]   (reads W/data/GEN.{lines,trials,ret,cands}.csv)"""
import ast, base64, csv, json, math, sys
from collections import defaultdict
from datetime import datetime, timezone
import numpy as np
from report import iteration

csv.field_size_limit(10**9)
W, GENS = sys.argv[1], sys.argv[2:]
rd = lambda g, n: list(csv.DictReader(open(f"{W}/data/{g}.{n}.csv")))
day = lambda s: datetime.fromisoformat(s.strip()[:10]).replace(tzinfo=timezone.utc)
sr = lambda x: float(np.mean(x) / np.std(x, ddof=1) * math.sqrt(365)) if len(x) > 2 and np.std(x) > 0 else None
SAME = 0.999   # an episode whose runs' mean daily-return correlation is at least this only rescales one path


class Numbers(ast.NodeTransformer):
    """The number literals of a source in tree order (docstrings dropped as rules_of drops them)."""
    def __init__(self): self.out = []
    def visit_Constant(self, n):
        if isinstance(n.value, (int, float)) and not isinstance(n.value, bool): self.out.append(float(n.value))
        elif isinstance(n.value, str) and iteration._SPELLED.fullmatch(n.value.strip()): self.out.append(float(n.value))
        return n


def numbers(src):
    tree = ast.parse(src)
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and body \
                and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
            node.body = body[1:] or [ast.Pass()]
    v = Numbers(); v.visit(tree); return v.out


def coords(vectors):
    """Tuned constants scaled to [0, 1] (log scale when all positive and max/min >= 4); collinear columns once."""
    if len({len(v) for v in vectors}) != 1: return None
    M = np.array(vectors); cols = []
    for j in range(M.shape[1]):
        x = M[:, j]
        if x.max() == x.min(): continue
        if x.min() > 0 and x.max() / x.min() >= 4: x = np.log(x)
        u = (x - x.min()) / (x.max() - x.min())
        if not any(np.allclose(u, c, atol=0.02) or np.allclose(1 - u, c, atol=0.02) for c in cols): cols.append(u)
    return np.array(cols).T if cols else np.zeros((len(vectors), 1))


def shared(runs):
    """One line's runs {day: return}, each standardized over its own window: their daily mean and the window's days."""
    z = defaultdict(float)
    for r in runs:
        v = np.array(list(r.values())); s = v.std()
        for d, q in r.items(): z[d // 86_400_000_000_000] += (q - v.mean()) / s / len(runs)
    return z, float(np.mean([len(r) for r in runs])) if runs else 1.0


def cross(lines):
    """Mean correlation of the Sharpe errors of a run of line i and one of line j: the sum of the products of their
    standardized returns on common days over sqrt(days_i days_j); days outside the overlap contribute nothing."""
    return [[1.0 if i == j else sum(a[d] * b[d] for d in a.keys() & b.keys()) / math.sqrt(na * nb) for j, (b, nb) in enumerate(lines)] for i, (a, na) in enumerate(lines)]


out, devs, holds = [], [], []
for g in GENS:
    cands = {c["c"]: c for c in rd(g, "cands")}
    src = lambda c: base64.b64decode(cands[c]["b64"])
    rules = {}
    def rule(c):
        if c not in rules:
            try: rules[c] = iteration.rules_of(src(c))
            except SyntaxError: rules[c] = c
        return rules[c]
    def core(c):
        while c in cands and cands[c]["parent"] in cands and rule(cands[c]["parent"]) == rule(c): c = cands[c]["parent"]
        return c
    ret = defaultdict(list)
    for r in rd(g, "ret"): ret[r["trial_id"]].append((int(r["ts_event_ns"]), float(r["native_return"])))
    trials = rd(g, "trials")
    for t in trials:
        a, b = day(t["s"]).timestamp() * 1e9, day(t["e"]).timestamp() * 1e9
        t["r"] = {ts: v for ts, v in sorted(ret[t["trial_id"]]) if a <= ts < b}
    for l in rd(g, "lines"):
        ds, de = day(l["dev_start"]), day(l["dev_end"])
        mine = [t for t in trials if t["line_id"] == l["line_id"]]
        latest = {}
        for t in mine:
            if t["purpose"] == "research" and len(t["r"]) >= 180 and sr(list(t["r"].values())) is not None: latest[t["c"]] = t
        first = {}
        for t in mine:
            if t["purpose"] == "research" and t["c"] in latest: first.setdefault(t["c"], t)
        runs = sorted(latest.values(), key=lambda t: int(first[t["c"]]["trial_id"]))
        if len(runs) < 5: continue
        hist = defaultdict(list)
        for t in mine:
            if t["purpose"] == "history": hist[t["c"]].append(t)
        eps = defaultdict(list)
        for t in runs: eps[core(t["c"])].append(t)
        line = dict(gen=g, name=l["name"], dev_days=(de - ds).days, episodes=[])
        vols, nveto, held = [], 0, []
        series = []
        for ep in eps.values():
            x = coords([numbers(src(t["c"])) for t in ep]) if len(ep) > 1 else np.zeros((1, 1))
            aligned = x is not None
            if not aligned: x = np.linspace(0, 1, len(ep))[:, None]
            e = dict(consts=int(x.shape[1]) if aligned else None, x=x.round(4).tolist(), reg=[int(first[t["c"]]["reg"] or 0) for t in ep], aligned=aligned, dev=[], hold=[], veto=[])
            for t in ep:
                v = np.array(list(t["r"].values())); e["dev"].append(sr(v)); vols.append(float(np.std(v, ddof=1) * math.sqrt(365)))
                e['hold'].append(None)          # structure only: no holdout return is extracted or read
                ys = {}
                for h in hist[t["c"]]:
                    if day(h['e']) <= ds and 360 <= (day(h['e']) - day(h['s'])).days <= 370: ys[h['s']] = 1
                nveto = max(nveto, len(ys)); e['veto'].append(True)
                series.append(t["r"])
            out_r = []
            for i in range(len(ep)):
                for j in range(i):
                    k = [d for d in ep[i]["r"] if d in ep[j]["r"]]
                    if len(k) > 30: out_r.append(float(np.corrcoef([ep[i]["r"][d] for d in k], [ep[j]["r"][d] for d in k])[0, 1]))
            e["rho"] = float(np.mean(out_r)) if out_r else None
            e["flat"] = bool(out_r) and e["rho"] >= SAME
            line["episodes"].append(e)
        ids = np.concatenate([[i] * len(e["dev"]) for i, e in enumerate(line["episodes"])])
        days = sorted(set.intersection(*[set(s) for s in series]))
        order = [t for ep in eps.values() for t in ep]
        if len(days) > 60:
            C = np.corrcoef([[t["r"][d] for d in days] for t in order])
            m = np.triu(ids[:, None] != ids[None, :], 1)
            line["rho_cross"] = float(np.nanmean(C[m])) if m.any() else None
            r2 = C[np.triu_indices(len(order), 1)] ** 2; line["msc"] = float(np.nanmean(r2 - (1 - r2) / (len(days) - 2)))
        else: line["rho_cross"], line["msc"] = None, 0.0
        line["vol"], line["n_veto"] = float(np.median(vols)), nveto
        out.append(line); devs.append(shared(series)); pass
json.dump(out, open(f"{W}/data/history.json", "w"), indent=1)
print(len(out), "lines", sum(len(e["dev"]) for l in out for e in l["episodes"]), "runs")
```

</details>

## 8. 第一次的结果：A FAIL，B INCONCLUSIVE

替代总体的先验收通过：U 0.0628、P 0.0645（公布 0.0602、0.0638），`save` ΔU −0.0288（公布 −0.0262）。

| | ΔU（97.5% 区间；历史范围） | ΔP | 判决 |
|---|---|---|---|
| A `count` − `cur` | +0.0015（−0.0005 至 +0.0036；−0.048 至 +0.047） | +0.0059 | **FAIL**：一个格子（edge 0、keep 0.9、vol 0.3、20 次改动）ΔU −0.0354，99.92% 区间上端 −0.0210，确认的损失 |
| B `free` − `count` | +0.0081（+0.0067 至 +0.0096；−0.019 至 +0.044） | +0.0104 | **INCONCLUSIVE**：历史范围跨 0；没有格子低于 −0.02 |

`judge` 漏了规则 A 里"格子确认损失就是 FAIL"这一条，只打印 INCONCLUSIVE；A 的判决按规则原文手工补算。**A 的预测错了。**

**为什么**：`count` 不只改了"什么算平台"，还规定每个新最好者都立刻跑一圈，6 个运行从改规则里扣。短线里这不合算。两件事混在一起了，而候选规则只说前一件。

## 9. 第二次的预登记（只改"什么算平台"；运行前提交，之后不改）

- **`end` 对 `cur`**：线的过程与 `cur` 逐字相同。结束时，过门槛、开发期夏普最高、还没有平台的候选补跑它的一圈邻点（两次登记，正好上限；最多试 3 个候选，每个核心一圈），成立就能推荐。这是候选规则 A 的最小用法。只有它一个设定：s = 1，第二次尝试 j = 2，水平 2.5%，要 200 个向量。
- 补跑的邻点（最多 18 个）是额外的运行，照报。**`endr` 只报告**：预留 6 个运行、只试 1 次，总数不超过线原来的运行。
- B 不再试：τ 约 0.007，平均 0.008，要约 0.016 才能过历史范围；加抽取数只能去掉噪声，去不掉 τ。
- 模型、向量、6 条线、格子、`cur`、判决规则（含格子确认损失）同前。每处 300 条线（约 85 万条），每格 20,000 条；新种子 202612272。格子的再判一次同第 4 节。
- 预期：旧实验里同一总体的 `reuse`（只在最后跑邻点）U 0.063，这次的 `cur` 0.045，所以 ΔU 约 +0.018；g 约 0.02 至 0.03。**把握约五成**：能不能过历史范围，取决于各向量的离散。
- PASS：写最小文字改动，草稿 PR。否则文字不改，写明缺什么证据。

plat2_sim.py sha256 `8096738fb7b8bf368f014e770b005eddeaef2a406fca32d9df49c9f192ebc90a`，由下面的 `mk2.py` 从第 7 节的 `plat_sim.py` 生成；冒烟只用编造的线。

<details><summary>mk2.py</summary>

```python
t=open('plat_sim.py').read()
def r(a,b,n=1):
    global t
    assert t.count(a)==n,(a,t.count(a)); t=t.replace(a,b)
r('''SEED=202612271; MODES=("cur","count","free"); PER=40; CELL=8000;''','''SEED=202612272; MODES=("cur","end","endr"); PER=300; CELL=20000;''')
r('''usage: plat_sim.py run W''','''Second attempt (plat2_sim.py): only what counts differs, not when neighbours are run.
  end    the line runs exactly as in cur; at its end the best gate-passing candidate without a plateau gets its neighbours (up to three tries, one neighbourhood a core)
  endr   the same inside the line's own runs: six are kept back, one try; reported only
usage: plat_sim.py run W''')
r('''(6 if mode!="cur" else 0)''','''(6 if mode=="endr" else 0)''')
r('''if K==1 and mode!="cur":''','''if K==1 and mode in("count","free"):''')
r('''for t in range(TRIES):''','''for t in range(1 if mode=="endr" else TRIES):''')
i=t.index('def judge(files)'); t=t[:i]+'''def judge(files):
    """Rule A as in force: s = 1 (end against cur), second attempt; a cell confirms a loss by its paired interval."""
    pop=[np.load(f) for f in files if "pop" in f]; cel=[np.load(f) for f in files if "cell" in f]; x=np.concatenate([d["x"] for d in pop]).astype(float); c=np.concatenate([d["x"] for d in cel]).astype(float); names=np.concatenate([d["names"] for d in cel])
    V=len(x); s,j=1,2; a=.05/s/2**(j-1); z=S.ND.inv_cdf(1-a/2); zc=S.ND.inv_cdf(1-.05/(2*len(c))/2); print("vectors",V,"needed",100*s*2**(j-1),"population lines",x[:,:,0].shape[0]*x.shape[1]*x.shape[3],"cells",len(c))
    lab=["U","P","rec","noise","runs","stars","true"]; m=x.mean((0,1,3)); [print(n,dict(zip(lab,m[i].round(4).tolist()))) for i,n in enumerate(MODES)]
    for new,old,title in((1,0,"end vs cur"),(2,0,"endr vs cur, reported only")):
        d=x[:,:,new]-x[:,:,old]; vm=d.mean((1,2))[:,:2]; se=vm.std(0,ddof=1)/V**.5; e=vm.mean(0); nz=(d[...,:2].var(2,ddof=1).mean(1)/(d.shape[1]*d.shape[2])).mean(0); tau2=np.maximum(vm.var(0,ddof=1)-nz,0)
        rg=lambda l:np.quantile(vm,[l/2,1-l/2],axis=0); g=1.96*vm[:,0].std(ddof=1)+.84*tau2[0]**.5; r,r95=rg(a),rg(.05); cd=c[:,new]-c[:,old]; cm,cs=cd[...,:2].mean(1),cd[...,:2].std(1,ddof=1)/cd.shape[1]**.5; low,top=cm-z*cs,cm+zc*cs
        one=e[0]-z*se[0]>0 and r[0][0]>0; two=e[1]>=0 and e[1]-z*se[1]>=-.02; three=(low>=-.02).all(); passed=V>=100*s*2**(j-1) and one and two and three
        proven=e[0]-1.96*se[0]>0 and r95[0][0]>0; fail=not passed and ((r95[1][0]<min(g,.02) and not proven) or (r95[1]<-.02).any() or (top<-.02).any())
        print("==",title); print(" dU %.4f [%.4f, %.4f] range [%.4f, %.4f]"%(e[0],e[0]-z*se[0],e[0]+z*se[0],*r[:,0])," dP %.4f [%.4f, %.4f] range [%.4f, %.4f]"%(e[1],e[1]-z*se[1],e[1]+z*se[1],*r[:,1])," noise share",(nz/vm.var(0,ddof=1)).round(2),"g %.4f"%g," 95%% range U [%.4f, %.4f]"%tuple(r95[:,0]))
        print(" clauses",bool(one),bool(two),bool(three),"->","PASS" if passed else "FAIL" if fail else "INCONCLUSIVE")
        for i in np.flatnonzero((cm<0).any(1)): print("   ",names[i],"dU %.4f (low %.4f) dP %.4f (low %.4f)"%(cm[i,0],low[i,0],cm[i,1],low[i,1]))
if __name__=="__main__": main()
'''
open('plat2_sim.py','w').write(t)
```

</details>
