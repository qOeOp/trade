# 跨谱系取样与"大胆想法"：线间差别能不能从已存的运行估出来（#5160，2027-01-01）

状态：**现在不登记。** 线间差别没能缩小到够做决定，快线也不够：现有 9 条，约需 11 到 18 条。只读，没有回放，没有调用模型，不对两条规则下结论。第 1 到 3 节写于读取任何对照差之前（提交 `7ddfd5c3f`），之后没改；结果在第 4 节起。
关联 [#5352](https://github.com/qOeOp/trade/issues/5352)、[#5160](https://github.com/qOeOp/trade/issues/5160)；前几次尝试见[记录](cross-lineage-bold-idea-experiment-20261223.zh.md)。

## 1. 问题

效果在各线之间的标准差（下称线间差别）决定要几条线。预备试验给的 95% 区间是 [0.00, 0.85]。能不能用已存的运行把它缩小到够做决定？

**已经看过**：前几次尝试的结果；各线的平均回放时间；各线登记数。没有看过下面任何对照的差或线间差别。
**事先就知道的限制**：两条规则没有在已存的运行里用过，所以它们自己的线间差别估不出来。能估的只是别的"改法对照"的线间差别，拿来当参照。

## 2. 估计

- **数据**：v0.5 到 v0.9 各线登记的开发期运行，通过的，父策略在同一条线里也有通过的运行。v0.4 的线现在的工具读不到，不含。
- **读数**：提议的开发期夏普减父策略的开发期夏普，两者取共同的日子，按 365 天年化。每次登记只取第一个运行。
- **对照**（三个，不再加）：
  - A 改规则对只改常数（源码去掉说明和名称，只差数字的算只改常数）；
  - B 首次碰到某项职责对重做（登记的 `duties` 里有没有本线以前没碰过的；没有这个字段的登记不算）；
  - C 随机对半分，重复 200 次。真实线间差别是 0，用来检查方法。
- **每条线**：两组均值之差和它的标准误（两组方差不等），每组至少 5 个，否则该线不用。
- **线间差别**：点估计用 DerSimonian–Laird，95% 区间用 Q-profile。分快线和全部线各报一次。
- **换到留出期**：乘 0.523 ÷ 0.749（预备试验里两组之差在留出期与开发期的标准差之比）。这一步是假设。

## 3. 功效与决定

功效按每条线均值做 t 检验：线数 K，每线 n 对，一对的标准差 0.523（上端 0.826），效果 0.20，水平 5% ÷ 2^(j−1)。j 按验收规则数，并在结果里写明怎么数的。

- 线间差别取 A、B 区间上端里较大的一个，功效仍 ≥ 80%：写登记方案，交协调会话。
- 否则写明点估计和上端各需要几条线，按各代新增快线的速度要多久，并比较别的单位或办法。

看到结果后不改本节。脚本只修到能按本文运行，改动逐条记下。

## 4. 结果

462 个提议，16 条线。**先更正一个数**：快线（一次回放约 1 到 3 分钟）不是 6 条，是 9 条：v0.4 三条，v0.5 三条，v0.8 一条，v0.9 两条（5、8 号）。其中 3 条是各自账本的第一条线（v0.4 `price-action-trend-second-entry`、v0.5 `15m-vol-breakout`、v0.8 `liq-funding-dislocation`），以前没进样本框，因为当时没有别的线可取样。所以：

- "大胆想法"可用 9 条；
- 跨谱系取样只有 6 条，除非改成可以从别的账本取样。

能读到数据的是 v0.5 到 v0.9 的 6 条。

**按第 2 节，开发期，换算到留出期：**

| 对照 | 线 | 线间差别 | 95% 区间 |
|---|---|---|---|
| A 改规则对只改常数 | 快线 6 条 | 0.00 | [0.00, 0.15] |
| A | 全部 8 条 | 0.00 | [0.00, 0.10] |
| B 首次碰对重做 | 快线 6 条 | 0.00 | [0.00, 0.39] |
| B | 全部 15 条 | 0.00 | [0.00, 0.17] |

检查：随机对半分时，区间下端高于 0 的占 3% 左右，正常应约 2.5%。

**事后补的，直接用留出期。** 看到上表之后才发现，这些线存了大量留出期运行，不必换算。没有读还开着的 v0.9 的 6 号线。用到的 v0.8 的 2、4 号线在那本账本里没有关线记录，但账本已停用，这些留出期运行当时就已做过并存下，这里没有新读任何线的留出期。

| 对照 | 线 | 线间差别 | 95% 区间 |
|---|---|---|---|
| A | 快线 6 条 | 0.12 | [0.00, 0.48] |
| B | 快线 6 条 | 0.00 | [0.00, 0.79] |
| B | 9 条 | 0.00 | [0.00, 0.33] |

- **均值也打印了，照实写出**：B 的均值在开发期是 +0.159（标准误 0.047），留出期 +0.150（0.097）；A 在留出期 -0.029（0.082）。B 就是第一次尝试用过的代理对照，没有控制提议的先后；第一次尝试已发现看上去的好处大部分来自先后。它不是两条规则的效果，不作为证据。
- **换算那一步偏乐观**：直接量出来的区间比换算的宽。以留出期的为准。
- **一对的离散度定住了**：同一父策略的两个提议，留出期夏普差的标准差是 0.48（快线，自由度 103），与预备试验的 0.523 一致。只看两个都改规则的兄弟提议是 0.57（自由度 44，复核所算）。所以功效用约 0.5，不再用预备的上端 0.826；这是看到数据后定的，偏离第 3 节，但只会让功效显得更高，不改变结论。各线不同，0.23 到 0.78。

## 5. 功效

**水平**按验收规则是 5% ÷ s ÷ 2^(j−1)。j = 2：第一次尝试停在与结果有关的代理读数上，算一次；两次模拟停在拟合上，预备和快线设计没有算两组之差的均值，不算；本文没有两组可比，也不算。只登记一条规则时 s = 1，水平 2.5%；两条一起登记时 s = 2，水平 1.25%。

每线 20 对，一对的标准差 0.523，效果 0.20：

| 线间差别 | 6 条 | 8 条 | 80% 功效要几条 |
|---|---|---|---|
| 0 | 0.80 | 0.95 | 6 |
| 0.10 | 0.56 | 0.77 | 9 |
| 0.20 | 0.26 | 0.41 | 16 |
| 0.30 | 0.14 | 0.22 | 28 |
| 0.40 | 0.09 | 0.13 | 44 |

上表水平 2.5%。按第 3 节的规则，上端至少是 0.17，8、9 条快线的功效都到不了 80%，**所以不登记**。取哪一个上端都是这个结论。

**把不确定性平均进去**（事后算的）。真有 0.20 的效果时，夏普差的区间下端高于 0 的机会。似然取 A 的 6 条线和 B 的 9 条线（其中 3 条慢线）的留出期，各占一半；一对的标准差 0.51，每线 20 对。**这是上限，不是 PASS 的机会**：验收规则还要求 P 不变差、每个格子都过，复核的示意模拟里，8 条线时加上 P 一项就从 0.70 降到 0.41 到 0.60。

| 对线间差别的先验 | 6 条 | 9 条 | 9 条加 4 条慢线 | 13 条 | 20 条 | 到 80% 要几条（两条规则一起登记） |
|---|---|---|---|---|---|---|
| 0 到 1 均匀 | 0.44 | 0.64 | 0.71 | 0.77 | 0.87 | 15（18） |
| 0 到 0.5 均匀 | 0.45 | 0.65 | 0.73 | 0.79 | 0.89 | 14（18） |
| 半正态 0.2 | 0.53 | 0.76 | 0.82 | 0.88 | 0.95 | 11（13） |
| 对数均匀 0.01 到 1 | 0.65 | 0.85 | 0.88 | 0.93 | 0.97 | 8（10） |

最后一行先验几乎认定差别接近 0，不据它登记。

## 6. 还差多少，要多久

- **约 11 到 18 条快线**才有八成机会，看先验和登记几条规则。"大胆想法"还差 2 到 9 条；跨谱系取样若不改取样办法，还差 5 到 12 条。
- 2026-11-23 到今天约 5.6 周新开 6 条快线，每周约 1.1 条；但 3 条在头两天开的，之后每周只有约 0.6 条。所以"大胆想法"要再等 **约 2 到 15 周**，很不准。线还要先关掉，留出期才能用；以后开的线未必是快线。

## 7. 能不能绕过去

| 办法 | 判断 |
|---|---|
| 每线多做几对，或同一时刻重复写 | 不够。8 条线每线由 20 对加到 40 对，机会只由 0.59 到 0.65；而且 v0.4 两条 15 分钟线只有 19 和 16 次登记，20 对就要重复用时刻 |
| 换更小的单位（合约、月份、时刻） | 不行。同一条线里的提议共享方向和父策略，当成独立会把没有效果的改动判为有效 |
| 只对现有的线下结论 | 能得出数，但不能推广到新线，不足以改流程 |
| **纳入慢线，只回放留出期** | 现成里最有用，还不够。读数只要留出期。能用的慢线有 4 条（v0.8 三条、v0.9 的 7 号），一次留出期平均约 3 到 5 小时，最长 7.2 小时。每线 6 个时刻、三组约 250 小时，两个并行约 5 天，机会由 0.64 到 0.71（均匀先验） |
| **有意多开几条新方向的快线** | 能缩短等待，回放只要几分钟。但为实验挑的线要先说明能代表平常的研究，还会占研究时间，由所有者定 |
| 每关一条线就看一次，分批判定 | 能早停，但验收规则没有规定中途看数怎么算，要先改规则 |
| 慢线改用小合约池 | 没有验证。可能把慢线变快，但问题变成"小池子里的同一策略"；要先跑几次才知道，这次不许新跑 |

**下次重算的条件**：可用的快线到 13 条，或到 11 条并愿意加慢线。到时用下面的脚本重算，再预注册。第 3 节按区间上端决定，条数再多一些也很难满足；要不要改用上面"平均进去的机会"，由下次的预注册在算之前定，本次不改；先只做"大胆想法"。预备的工作目录里文件已被系统清掉（行情副本、提示、逐对结果），要按预备文档里的原文重建；v0.4 的数据要从 DoltHub 取。

## 8. 局限

- 线间差别来自别的改法对照，两条规则自己的可能更大或更小。
- 同一父策略的提议互相有关，各线内相邻的差相关在 -0.54 到 +0.34 之间，每条线的标准误因此只是大概。
- 各线并不都独立：资金费率有 4 条线，v0.4 的两条 15 分钟线是同一策略的两个版本。真正的条数更少，上面的机会偏乐观。
- A 的一组在 `liq-funding-dislocation` 只有 5 个，B 在两条快线上只有 5 和 8 个，标准误本身很粗。
- 兄弟提议里有只改常数的，离散度可能略低于两个新提议之差。
- 留出期都是同一段时间，各线受同一行情影响，这里没有分开。

## 9. 脚本与取数

与第 1 到 3 节的不同：职责字段的名字是 `changed_duties`，不是 `duties`；开头多余的一行 scipy 导入去掉了；复核后把 `spread.py` 改成不依赖别的脚本，重跑结果逐字节相同。`hold.py` 和 `assur.py` 是事后加的。

取数都是只读查询，`python -m cli.main ledger sql [--line v0.5] "…"`，现行账本用 v0.9.11 的代码：

```sql
-- trials
SELECT t.trial_id,t.line_id,t.purpose,t.source_sha256 c,t.research_registration_id reg,r.status,t.created_at,t.trade_start s,t.trade_end e FROM trial t JOIN run r ON r.trial_id=t.trial_id WHERE t.purpose='research';
-- lines
SELECT line_id,name,dev_start,dev_end,created_at FROM research_line;
-- regs
SELECT registration_id,line_id,created_at,JSON_EXTRACT(body,'$.changed_duties') duties FROM research_registration;
-- cands
SELECT source_sha256 c,parent_source_sha256 parent,strategy_id,revision,difference,TO_BASE64(source) b64 FROM candidate;
-- ret<line>
SELECT x.trial_id,x.ts_event_ns,x.native_return FROM run_return x JOIN trial t ON t.trial_id=x.trial_id WHERE t.purpose='research' AND t.line_id=<line>;
-- hold<line>
SELECT t.trial_id,t.source_sha256,t.created_at,x.ts_event_ns,x.native_return FROM trial t JOIN run r ON r.trial_id=t.trial_id JOIN run_return x ON x.trial_id=t.trial_id WHERE t.purpose='history' AND r.status='passed' AND t.line_id=<line> AND DATE(t.trade_start)='2024-10-01' AND DATE(t.trade_end)='2026-10-01';
```

<details><summary>spread.py</summary>

```python
"""Between-line spread of paired contrasts in stored development runs. Usage: spread.py <archive json dir> <v0.9 json dir>"""
import sys,json,base64,os,re,collections,statistics
import numpy as np
import ast
S,V=sys.argv[1:3]
class M(ast.NodeTransformer):
    def __init__(s): s.v=[]
    def visit_UnaryOp(s,n):
        if isinstance(n.op,ast.USub) and isinstance(n.operand,ast.Constant) and isinstance(n.operand.value,(int,float)): s.v.append(-n.operand.value); return ast.Name("N",ast.Load())
        return s.generic_visit(n)
    def visit_Constant(s,n):
        if isinstance(n.value,bool) or n.value is None: return n
        if isinstance(n.value,(int,float)): s.v.append(n.value); return ast.Name("N",ast.Load())
        if isinstance(n.value,str):
            try: float(n.value); s.v.append(float(n.value)); return ast.Name("N",ast.Load())
            except ValueError: pass
        if isinstance(n.value,str) and (len(n.value)>40 or any(c.isdigit() for c in n.value)): return ast.Constant("S")
        return n
def shape(b):
    t=ast.parse(b)
    for n in ast.walk(t):
        b_=getattr(n,"body",None)
        if isinstance(b_,list):
            n.body=[x for x in b_ if not(isinstance(x,ast.Expr) and isinstance(x.value,ast.Constant) and isinstance(x.value.value,str))] or [ast.Pass()]
            for x in n.body:
                if isinstance(x,ast.ClassDef): pass
    m=M(); t=m.visit(t); return ast.dump(t),m.v
def diff(a,b):
    if a[0]!=b[0] or len(a[1])!=len(b[1]): return None
    return {(x,y) for x,y in zip(a[1],b[1]) if x!=y}
FAST={("v0.5",1),("v0.5",2),("v0.5",3),("v0.8",1),("v0.9",5),("v0.9",8)}
def tab(d,f): d=json.load(open(f"{d}/{f}.json")); return [dict(zip(d["columns"],r)) for r in d["rows"]]
def gens():
    for v in ("v0.5","v0.6","v0.7","v0.8"):
        yield v,{r["line_id"]:r["name"] for r in tab(S,v+".lines")},tab(S,v+".trials"),tab(S,v+".regs"),tab(S,v+".cands"),lambda l,v=v:tab(S,f"{v}.ret{l}")
    nm={4:"cs-lottery-reversal-pool",5:"pa-intraday-session-momentum",6:"cs-wick-clv-structure",7:"cs-range-anchor-breakout",8:"hf-orderflow-imbalance"}
    yield "v0.9",nm,[r for r in tab(V,"trials") if r["purpose"]=="research"],tab(V,"regs"),tab(V,"cands"),lambda l:tab(V,f"ret{l}")
def sh(a,b):
    d=sorted(a.keys()&b.keys())
    if len(d)<200: return None
    f=lambda r:(lambda x:x.mean()/x.std(ddof=1)*365**.5 if x.std()>0 else None)(np.array([r[k] for k in d]))
    return f(a),f(b)
P=[]
for v,nm,T,R,C,ret in gens():
    src={c["c"]:base64.b64decode(c["b64"]) for c in C}; par={c["c"]:c["parent"] for c in C}; duty={r["registration_id"]:json.loads(r["duties"]) if isinstance(r["duties"],str) else r["duties"] for r in R}
    sc={}
    def s_(c):
        if c not in sc: sc[c]=shape(src[c])
        return sc[c]
    for l in nm:
        x=collections.defaultdict(dict)
        for r in ret(l): x[r["trial_id"]][int(r["ts_event_ns"])]=float(r["native_return"])
        rs=sorted((r["registration_id"] for r in R if r["line_id"]==l)); seen=set(); nov={}
        for g in rs:
            d=duty.get(g)
            if d is not None: nov[g]=bool(set(d)-seen) if d else None; seen|=set(d)
        t_=sorted((r for r in T if r["line_id"]==l and r["status"]=="passed" and x.get(r["trial_id"])),key=lambda r:r["trial_id"]); first={}
        for r in t_: first.setdefault(r["c"],r["trial_id"])
        done=set()
        for r in t_:
            if r["reg"] in done: continue
            done.add(r["reg"]); p=par.get(r["c"])
            if p not in first or p==r["c"]: continue
            y=sh(x[r["trial_id"]],x[first[p]])
            if not y or None in y: continue
            d=diff(s_(p),s_(r["c"])); P.append((v,l,nm[l],r["reg"],y[0]-y[1],d is None,nov.get(r["reg"]),y[1]))
json.dump(P,open(S+"/pairs.json","w"))
```

</details>

<details><summary>hold.py</summary>

```python
"""Same contrasts on stored holdout runs, and the spread of two proposals from one parent. Usage: hold.py <archive json dir> <v0.9 json dir>  (needs spread.py's pairs.json)"""
import sys,json,collections
import numpy as np
S,V=sys.argv[1:3]; tab=lambda d,f:(lambda d:[dict(zip(d["columns"],r)) for r in d["rows"]])(json.load(open(f"{d}/{f}.json")))
P=json.load(open(S+"/pairs.json")); L={"v0.5":(1,2,3),"v0.6":(1,),"v0.8":(1,2,3,4,5),"v0.9":(5,7,8)}; out=[]; sib={}
for v,ls in L.items():
    T=tab(V,"trials") if v=="v0.9" else tab(S,v+".trials"); C=tab(V,"cands") if v=="v0.9" else tab(S,v+".cands"); par={c["c"]:c["parent"] for c in C}
    for l in ls:
        x=collections.defaultdict(dict); c={}
        for r in tab(S,f"{v}.hold{l}"): x[r["trial_id"]][int(r["ts_event_ns"])]=float(r["native_return"]); c[r["trial_id"]]=r["source_sha256"]
        first={}
        for i in sorted(x): first.setdefault(c[i],i)
        def sh(i,j=None):
            d=sorted(x[i].keys()&x[j].keys()) if j else sorted(x[i]); a=np.array([x[i][k] for k in d]); return a.mean()/a.std(ddof=1)*365**.5 if len(d)>200 and a.std()>0 else None
        reg={}
        for r in sorted((r for r in T if r["line_id"]==l and r["purpose"]=="research"),key=lambda r:r["trial_id"]): reg.setdefault(r["reg"],r["c"])
        kids=collections.defaultdict(list)
        for p in P:
            if p[0]==v and p[1]==l:
                k=reg.get(p[3])
                q=par.get(k)
                if k in first and q in first and sh(first[k],first[q]) is not None and sh(first[q],first[k]) is not None: out.append([v,l,p[2],p[3],sh(first[k],first[q])-sh(first[q],first[k]),p[5],p[6]])
                if k in first and q and sh(first[k]) is not None: kids[q].append(sh(first[k]))
        g=[np.array(z) for z in kids.values() if len(z)>1]; ss=sum(((z-z.mean())**2).sum() for z in g); df=sum(len(z)-1 for z in g)
        sib[(v,l)]=(df,(2*ss/df)**.5 if df else None); print(v,l,"holdout runs",len(first),"parent-child pairs",sum(o[0]==v and o[1]==l for o in out),"| siblings df",df,"pair sd %s"%("%.3f"%sib[(v,l)][1] if df else None))
FAST={("v0.5",1),("v0.5",2),("v0.5",3),("v0.8",1),("v0.9",5),("v0.9",8)}
for n,ks in (("fast",[k for k in sib if k in FAST and sib[k][0]]),("all",[k for k in sib if sib[k][0]])):
    df=sum(sib[k][0] for k in ks); print(n,"pooled pair sd %.3f on df %d; median over lines %.3f"%((sum(sib[k][0]*sib[k][1]**2 for k in ks)/df)**.5,df,np.median([sib[k][1] for k in ks])))
json.dump(out,open(S+"/hold_pairs.json","w"))
```

</details>

<details><summary>est.py</summary>

```python
"""Between-line spread of three contrasts, and power by number of lines. Usage: est.py <pairs.json>"""
import json,sys,collections
import numpy as np
from scipy import stats,optimize
P=json.load(open(sys.argv[1])); FAST={("v0.5",1),("v0.5",2),("v0.5",3),("v0.8",1),("v0.9",5),("v0.9",8)}; H=.523/.749; rng=np.random.default_rng(20270101)
def lines(lab,only=None):
    o=[]; g=collections.defaultdict(lambda:([],[]))
    for p in P:
        z=lab(p)
        if z is not None and (only is None or (p[0],p[1]) in only): g[(p[0],p[1],p[2])][int(z)].append(p[4])
    for k,(b,a) in sorted(g.items()):
        if min(len(a),len(b))>=5: o.append((k,np.mean(a)-np.mean(b),(np.var(a,ddof=1)/len(a)+np.var(b,ddof=1)/len(b))**.5,len(a),len(b)))
    return o
def spread(y,s):
    y,s=np.array(y),np.array(s); k=len(y)
    def Q(t2): w=1/(s**2+t2); m=(w*y).sum()/w.sum(); return (w*(y-m)**2).sum()
    w=1/s**2; dl=max(0,(Q(0)-k+1)/(w.sum()-(w**2).sum()/w.sum()))
    def root(c): return 0. if Q(0)<=c else optimize.brentq(lambda t:Q(t)-c,0,1e4)**.5
    w=1/(s**2+dl); return dl**.5,root(stats.chi2.ppf(.975,k-1)),root(stats.chi2.ppf(.025,k-1)),(w*y).sum()/w.sum(),w.sum()**-.5,Q(0),1-stats.chi2.cdf(Q(0),k-1)
A=lambda p:p[5]; B=lambda p:p[6]
for nm,lab in (("A rule vs constants",A),("B first-touch vs rework",B)):
    for sc,only in (("fast",FAST),("all",None)):
        o=lines(lab,only)
        if sc=="all":
            for k,d,s,a,b in o: print("   %-5s %-30s %+.3f se %.3f n %d/%d%s"%(k[0],k[2],d,s,a,b," fast" if k[:2] in FAST else ""))
        if len(o)<2: print(nm,sc,"lines",len(o)); continue
        r=spread([x[1] for x in o],[x[2] for x in o]); print("%s | %s lines %d | tau dev %.3f [%.3f, %.3f] | holdout scale %.3f [%.3f, %.3f] | mean %+.3f se %.3f | Q %.1f p %.3f"%(nm,sc,len(o),*r[:3],*(H*x for x in r[:3]),*r[3:]))
for sc,only in (("fast",FAST),("all",None)):
    T=[]; hi=[]
    for _ in range(200):
        z=[]; idx=collections.defaultdict(list)
        for i,p in enumerate(P): idx[(p[0],p[1])].append(i)
        lab={}
        for v in idx.values():
            for n,i in enumerate(rng.permutation(v)): lab[i]=n%2
        ids={id(p):i for i,p in enumerate(P)}; o=lines(lambda p:lab[ids[id(p)]],only); r=spread([x[1] for x in o],[x[2] for x in o]); T.append(r[:3])
    T=np.array(T); print("C random halves",sc,"tau point median %.3f, share 0: %.2f; lower end above 0: %.3f; upper end median %.3f (holdout %.3f)"%(np.median(T[:,0]),(T[:,0]==0).mean(),(T[:,1]>0).mean(),np.median(T[:,2]),H*np.median(T[:,2])))
def power(K,n,sig,tau,a,d=.2): se=((tau**2+sig**2/n)/K)**.5; c=stats.t.ppf(1-a/2,K-1); return 1-stats.nct.cdf(c,K-1,d/se)
def need(n,sig,tau,a): return next((K for K in range(3,400) if power(K,n,sig,tau,a)>=.8),None)
for j in (1,2,3):
    a=.05/2**(j-1)
    for sig in (.523,.826):
        print("j",j,"pair sd",sig,"n 20 a line | power at 6, 8 lines / lines needed, by tau:","  ".join("%.2f: %.2f %.2f / %s"%(t,power(6,20,sig,t,a),power(8,20,sig,t,a),need(20,sig,t,a)) for t in (0,.05,.1,.15,.2,.3,.4,.5)))
```

</details>

<details><summary>assur.py</summary>

```python
"""Chance of a verdict averaged over what the stored contrasts say of the between-line spread. Usage: assur.py <pairs.json> <hold_pairs.json>"""
import json,sys,collections
import numpy as np
from scipy import stats
r=np.random.default_rng(51601); G=np.linspace(0,1,101)
def lines(P,c):
    g=collections.defaultdict(lambda:([],[])); 
    for p in P:
        if p[c] is not None: g[(p[0],p[1])][int(p[c])].append(p[4])
    o=[(np.mean(a)-np.mean(b),np.var(a,ddof=1)/len(a)+np.var(b,ddof=1)/len(b)) for b,a in g.values() if min(len(a),len(b))>=5]; return np.array(o).T
def like(y,v):
    L=[]
    for t in G: w=1/(v+t*t); m=(w*y).sum()/w.sum(); L.append(.5*np.log(w).sum()-.5*np.log(w.sum())-.5*(w*(y-m)**2).sum())
    L=np.exp(np.array(L)-max(L)); return L/L.sum()
S=json.load(open(sys.argv[2])); W={"A holdout":like(*lines(S,5)),"B holdout":like(*lines(S,6))}
W["A and B equally"]=(W["A holdout"]+W["B holdout"])/2
for k,w in W.items(): c=w.cumsum(); print(k,"median spread %.2f, 80%% point %.2f, 95%% point %.2f, P(<=0.10) %.2f, P(<=0.20) %.2f"%(*[G[np.searchsorted(c,q)] for q in(.5,.8,.95)],w[G<=.1001].sum(),w[G<=.2001].sum()))
def pw(ns,sig,tau,a,d=.2,R=8000):
    ns=np.array(ns); K=len(ns); y=d+r.standard_normal((R,K))*np.sqrt(tau**2+sig**2/ns); t=y.mean(1)/(y.std(1,ddof=1)/K**.5); return (t>stats.t.ppf(1-a/2,K-1)).mean()
pri={"uniform 0-1":G*0+1,"uniform 0-0.5":(G<=.5)*1.,"half-normal 0.2":np.exp(-.5*(G/.2)**2),"log-uniform 0.01-1":np.where(G>0,1/np.maximum(G,.01),0)}
for a in (.025,.0125,.00625):
    C={K:np.array([pw([20]*K,.51,t,a) for t in G[::4]]) for K in (6,8,9,10,11,12,13,14,15,16,18,20,22,25,30)}; C["9 fast + 4 slow x6"]=np.array([pw([20]*9+[6]*4,.51,t,a) for t in G[::4]])
    for n,q in pri.items():
        w=sum((x*q)/(x*q).sum() for x in (W["A holdout"],W["B holdout"]))/2; z={k:np.interp(G,G[::4],v).dot(w) for k,v in C.items()}
        print("level %.3f%% %-20s"%(100*a,n)," ".join("%s: %.2f"%(k,z[k]) for k in (6,9,13,20,"9 fast + 4 slow x6")),"| lines for 0.80:",next((k for k in C if isinstance(k,int) and z[k]>=.8),">30"))
```

</details>
