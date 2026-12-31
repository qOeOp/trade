# 研究中途要不要跑邻点：先读账本，不做实验（2027-01-01）

状态：**不登记、不跑，产品和技能不改。** 模型假设的"今天"不是账本里的今天。关联 [#5352](https://github.com/qOeOp/trade/issues/5352)、[#6235](https://github.com/qOeOp/trade/issues/6235)。
来源：[开发期门槛实验](development-threshold-20261231.zh.md)的事后线索——模型里中途完全不跑邻点，U 升 0.052；那里写明登记之前先从账本核对 Agent 实际怎么走。

## 1. 账本里实际怎样

只读现行账本（提交 `s9tfoto0ggjh5uhh685i98oci4fjdu0o`，v0.9 的 5 条线，173 个运行）和存档的 6 条线（v0.4、v0.8，210 个运行；模型就是用这 6 条校准的，v0.5 到 v0.7 的线没有读）。**邻点**：同一条线里，源码去掉说明和名称后只差一个数字常数的另一个运行。**过门槛**：按登记次序，用产品的函数重算当时的开发期门槛。

| | 账本，11 条线 | v0.9，5 条线 | 旧的 6 条线 | 模型的"今天" |
|---|---|---|---|---|
| 过门槛的新最好者（上限，见第 5 节） | 77 | 42 | 35 | — |
| 其中后来有至少 4 个邻点（算一圈） | **6** | 5 | 1 | 每个单点都立刻跑，直到上限 |
| 每线圈数 | 0.55 | 1.0 | 0.17 | 2.47 |
| 跑在它之后的邻点占全部运行 | 14% | 24% | 6% | 41% |
| 与此前任一过门槛的运行只差一个常数 | 26% | 24% | 28% | 没有量 |

- 只有严格的新最好者能当圈的中心。放宽到任何过门槛的运行，`liq-funding-dislocation` 还有 4 个运行后来有 5 到 7 个邻点，多半与同一批调参重复。
- **多数新最好者之后直接改规则**：77 个里 62 个的下一个运行建在它自己上面，9 个建在它的邻点上，4 个建在别处，2 个是线的最后一次。
- **6 圈之后**：建在中心的 2 圈，建在邻点上的 2 圈，两者都有的 1 圈，1 圈之后线就结束了。
- **圈没全过时也没有退回。** Agent 当时的推荐记录写明：`pa-intraday-session-momentum@13` 的 6 个邻点只过 4 个，`hf-orderflow-imbalance@21` 的 9 个点只过 6 个，两次都留在中心或邻点上继续。模型里这种情况会退回更早的最好者。圈以外有 3 次是新最好者之后改建在更早的版本上（`cs-wick-clv-structure`、`liq-funding-dislocation`、`cs-funding-carry-v08` 各 1 次）。
- **推荐很少靠邻点选出来**：v0.9 推荐过 45 个不同候选，3 个是某个过门槛新最好者的邻点，都在 `hf-orderflow-imbalance`。
- 圈集中在 3 条线：`pa-intraday-session-momentum` 3 圈，`hf-orderflow-imbalance` 2 圈，`liq-funding-dislocation` 1 圈。

核对：v0.9 里改动说明提到邻点、平台、网格或调参的 35 个运行，30 个被判为只差一个常数。第一版脚本漏了写成字符串的常数，`pa-intraday-session-momentum` 由 0 个邻点改为 18 个；上面是改正后的数。

## 2. 为什么不做实验

1. **没有哪条规则要求每个新最好者都跑一圈。** 技能只要求候选在平台上才算过开发期门槛。这条规则会促使 Agent 过门槛后去跑（v0.9 的记录里有两次这样写），但实际很少在中途跑满。"中途不跑"与现状的差别远小于模型里的差别。
2. **模型的基准不对。** 它的好处来自去掉每线 2.47 圈和"不成立就退回"；账本每线 0.55 圈，两次没全过都没有退回。所以 +0.052 不能搬到现状上，搬过来是多少也没有根据推算。
3. **现有向量判不了 PASS。** 同一问题算过或因相关读数停下的有三次：#6235 的两次，和门槛实验里的事后比较。下一次 j = 4，一个设定要 800 个不同向量，现有 731 个；而模型还要先改，得重新拟合。

**与 #6235 不一致的原因，部分清楚**：两个模型都假设每个过门槛的新最好者跑一圈，都不是账本的做法；它们在关线是否要求平台、改规则的大小上又不同。没有再拆是哪一条造成的，因为两个基准都不对。

**什么时候再做**：要把"多久跑一圈、跑完怎么走"写成模型参数，并把上表的圈数、占比和去向放进校准读数；还要有更多跑过整圈的线（现在 3 条）。到时问题应改成"要不要多跑"，而不是"要不要不跑"。

## 3. 对门槛实验的影响

[那次实验](development-threshold-20261231.zh.md)的 `t50` 也是这个基准，所以它总体上的好处（几乎全来自路径）不能说明账本里的研究会变好。它的建议不变：运行集合不变时，提高门槛不会让 P 上升。

## 4. #5352 其余各项（2027-01-01）

v0.9 新增：5 条有运行的线，3 条已关；172 次登记，55 条推荐，1 次改变方向，30 条离线读数。各代合计已关 11 条线。

**查过的各项里，现在够重做的：没有。**

| 项 | 要多少 | 现在 | 判断 |
|---|---|---|---|
| 跨谱系取样、"大胆想法"（#5160） | 便宜回放的线够多 | 快线 4 条，加上 v0.9 的 5、8 号为 6 条（平均每次 186、61 秒） | **最接近。** 0.20 的差别，线间差异 0.10 时功效上限由 0.75 升到 0.97；0.20 时 0.51，0.30 时 0.26。线间差异仍没量准（0 到 0.85），所以还不登记；快线到 10 条时再算 |
| 引用追查（#5328 A） | 约 85 个独立论文组 | v0.9 的 172 次登记只引 17 篇、13 种组合；以前最多 76 种组合，未去掉互相重叠的 | 等。新登记多半引同样的论文，涨得很慢 |
| 融合表、分格存档（#5206） | 约 42 例 | 以前最多 12，v0.9 至多加 1 | 等 |
| 事后最优离场作停线信号（#4287） | 20 条已关的线 | 11 | 等，最快到 |
| 教训索引（#5155、#4287） | 约 60 条有留出期读数的线 | 以前 12，加 3 | 等 |
| 收盘门槛回头检验 | 约 210 条已关的线 | 11 | 等，按年计 |
| 归因里的反后见之明（#5155） | 作者模型已知、材料可还原的归因记录 | 没有查 | 等 |
| 源码缺陷探测器 | 新的真实缺陷 | 没有查 | 等 |
| 回放前先筛信号（#5141 等） | 至少 38 对变体、3 类线 | 30 条离线读数一共只记了 4 个变体，没有一条写 IC | 等；没有人这样做研究，数据不会自己长出来 |
| 先写草稿再走流程（#5149）；信号与执行分开写（#5159） | 预算 | 没有变 | 不是数据问题，等所有者给预算 |

**可以从表里去掉的，都是论证，不是实验结果，等所有者定：**

| 项 | 理由 |
|---|---|
| 仓位实验前先看回撤窗口的有效观测数（#5149） | 与 N_eff 同一类读数。所有者说「N_eff到此为止吧」指的是 `tau_int` 那一项，推到这里是我的推断 |
| 三种立场的风险评审（TradingAgents） | 与经济红队相近，红队 2026-12-19 已 FAIL；做法不同，只是相近 |
| 由模型打简洁分、丢掉复杂候选（AlphaEvolve） | 会放松拒绝，且没有结果指标可判 |
| 旧选择机制（#5177 第 9A 节）中与 20%/15% 用户目标比较的部分 | 这个基准 2026-12-20 已取消。同一行里的父策略选择、走步检验、开线时写停止条件、MinTRL 等不受影响，照旧等更多已关的线 |

**照旧等待，不建议去掉**：回放与 Paper 的排名是否一致（#4287）。所有者 2026-12-23 定了留着，数据在所有者的部署里会慢慢有。

## 5. 局限

- 邻点按源码只差一个常数认定。一次改两个常数的，或顺带改了代码的邻点不算；`cs-range-anchor-breakout` 两次只有两个邻点的小网格也没有算成一圈。
- **过门槛的次数偏高。** 门槛只算线自己通过的运行，没有算别的线的重叠运行，所以比产品当时的门槛低。v0.9 的 42 个里至少 9 个，当时的推荐记录写着没过（`development_passes` 为 false），`hf-orderflow-imbalance` 的第一圈也在其中。"至少 4 个邻点"也不看这几个点是不是一起登记的。这两点都使实际的圈更少，不改变结论。
- Agent 不用运行也能判断邻点（例如离线读数），这里看不到。
- 各代次账本、技能版本不同；平台规则 2026-12-01 才有，v0.4 的线早于它。

<details><summary>facts.py</summary>

```python
"""How agents use neighbourhoods. A run B is a neighbour of an earlier run A of its line when their sources differ in one numeric constant only."""
import ast,base64,csv,json,math,statistics,sys,os
from collections import defaultdict
from datetime import datetime,timezone
import numpy as np
from report import correlation,measures
csv.field_size_limit(10**9); N,P,P8=sys.argv[1:4]   # v0.9 query results; the six older lines' trials, returns and history.json; their candidates
ts=lambda s:datetime.fromisoformat(s.strip()[:10]).replace(tzinfo=timezone.utc).timestamp()*1e9
G=.5772156649015329; ND=statistics.NormalDist()
floor=lambda v,n:0. if not n or n<=1 else math.sqrt(v*365)*max(0,(1-G)*ND.inv_cdf(1-1/n)+G*ND.inv_cdf(1-1/(n*math.e)))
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
def table(f): d=json.load(open(f"{N}/{f}.json")); return [dict(zip(d["columns"],r)) for r in d["rows"]]
lines=[]
src={r["c"]:base64.b64decode(r["b64"]) for r in table("cands")}; par={r["c"]:r["parent"] for r in table("cands")}; judg=table("judg"); T=table("trials"); nm={4:"cs-lottery-reversal-pool",5:"pa-intraday-session-mom",6:"cs-wick-clv-structure",7:"cs-range-anchor-breakout",8:"hf-orderflow-imbalance"}
for l in nm:
    ret=defaultdict(dict)
    for r in table(f"ret{l}"): ret[r["trial_id"]][int(r["ts_event_ns"])]=float(r["native_return"])
    lines.append(("v09",l,nm[l],[t for t in T if t["line_id"]==l and t["status"]=="passed"],ret,src,par,[j["c"] for j in judg if j["line_id"]==l and j["kind"]=="recommendation" and j["role"]=="recommended" and j["c"]]))
for g in("v04","v08"):
    rd=lambda n,d=P:list(csv.DictReader(open(f"{d}/{g}.{n}.csv"))); C=rd("cands",P8); s_={r["c"]:base64.b64decode(r["b64"]) for r in C}; p_={r["c"]:r["parent"] for r in C}; ret=defaultdict(dict)
    for r in rd("ret"): ret[r["trial_id"]][int(r["ts_event_ns"])]=float(r["native_return"])
    names={x["name"] for x in json.load(open(f"{P}/history.json"))}; tr=rd("trials")
    for l in rd("lines"):
        if l["name"] in names: lines.append((g,l["line_id"],l["name"],[t for t in tr if t["line_id"]==l["line_id"] and t["purpose"]=="research"],ret,s_,p_,[]))
rows=[]; allev=[]; RINGS=[]; USED=[]; REC=[]; BACK=[]; WIDE=[]; NB2=[]
for g,l,name,trs,ret,s_,p_,rec in lines:
    R=[]
    for t in trs:
        x={k:v for k,v in sorted(ret[t["trial_id"]].items()) if ts(t["s"])<=k<ts(t["e"])}; sr=measures.sharpe_365(list(x.values())) if len(x)>2 else None
        if sr is None: continue
        try: sh=shape(s_[t["c"]])
        except SyntaxError: sh=("?",[])
        R.append(dict(c=t["c"],reg=t["reg"],x=x,sr=sr,sh=sh))
    regs=defaultdict(list)
    for i,r in enumerate(R): regs[r["reg"]].append(i)
    near=[[j for j in range(i) if (d:=diff(R[j]["sh"],R[i]["sh"])) is not None and len(d)==1] for i in range(len(R))]
    tune=[any((d:=diff(R[j]["sh"],R[i]["sh"])) is not None and 0<len(d) for j in range(i)) for i in range(len(R))]
    ends=[i for i in range(len(R)) if i+1==len(R) or R[i+1]["reg"]!=R[i]["reg"]]; bar={}
    for i in ends:
        q=correlation.mean_squared_correlation([r["x"] for r in R[:i+1]]) if i else None; n=correlation.effective_trials(q,i+1); v=statistics.variance([r["sr"]/365**.5 for r in R[:i+1]]) if i else 0; bar[i]=floor(v,n)
    best=-9; ev=[]
    for a,i in enumerate(ends):
        g0=ends[a-1]+1 if a else 0; k=max(range(g0,i+1),key=lambda j:R[j]["sr"])
        if R[k]["sr"]<=best: continue
        best=R[k]["sr"]; nb=[j for j in range(len(R)) if j!=k and (d:=diff(R[k]["sh"],R[j]["sh"])) is not None and len(d)==1]
        later=[j for j in nb if j>k]; nxt=i+1
        def role(j):
            if j>=len(R): return "end"
            p=p_.get(R[j]["c"]); return "on the best" if p==R[k]["c"] else "on a neighbour" if p in {R[m]["c"] for m in nb} else "elsewhere"
        two={}
        for j in nb:
            (x0,y0),=diff(R[k]["sh"],R[j]["sh"]); two.setdefault(x0,set()).add(y0>x0)
        run10=[j for j in later if j<=i+7]
        ev.append(dict(line=name,k=k,passes=i>0 and R[k]["sr"]>=bar[i],first=i==0,nb=len(nb),later7=len(run10),both=sum(len(z)==2 for z in two.values()),next=role(nxt),nbr_itself=bool(near[k])))
    recs=[r for r in dict.fromkeys(rec)]; ix={r["c"]:i for i,r in enumerate(R)}
    P0=[e["k"] for e in ev]; P_=[e["k"] for e in ev if e["passes"] and not e["first"]]; after=set(); picked=set()
    for k in P_:
        z=[j for j in range(k+1,len(R)) if (d:=diff(R[k]["sh"],R[j]["sh"])) is not None and len(d)==1]; after|=set(z); end=max([i for i in ends if R[i]["reg"]==R[k]["reg"]])
        if len(z)>=4:
            sides=defaultdict(set)
            for j in z: (x0,y0),=diff(R[k]["sh"],R[j]["sh"]); sides[x0].add(y0>x0)
            B=bar[ends[-1]]; now=bar[next(i for i in ends if i>=max(z))]; ok=sum(R[j]["sr"]>=now for j in z); kids=[j for j in range(max(z)+1,len(R)) if p_.get(R[j]["c"]) in {R[m]["c"] for m in [k,*z]}]; higher=max(R[j]["sr"] for j in z)>R[k]["sr"]
            nx=[("centre" if p_.get(R[j]["c"])==R[k]["c"] else "neighbour") for j in kids]; RINGS.append((g,name,"run",k+1,"of",len(R),"neighbours",len(z),"span",min(z)+1,max(z)+1,"constants with both sides",sum(len(q)==2 for q in sides.values()),"pass the bar then",ok,"a neighbour higher",higher,"later runs built on",nx))
    pos=defaultdict(list)
    for i,r in enumerate(R): pos[r["c"]].append(i)
    first=lambda i: bar[next(e for e in ends if e>=i)]
    for k in P_:
        old={R[m]["c"] for m in P0 if m<k}; end=max(i for i in ends if R[i]["reg"]==R[k]["reg"])
        for j in range(end+1,min(end+3,len(R))):
            if p_.get(R[j]["c"]) in old and p_.get(R[j]["c"])!=R[k]["c"]: BACK.append((name,"best run",k+1,"then run",j+1,"built on run",pos[p_[R[j]["c"]]][0]+1))
    for k in range(1,len(R)):
        z=[j for j in range(k+1,len(R)) if (d:=diff(R[k]["sh"],R[j]["sh"])) is not None and len(d)==1]
        if R[k]["sr"]>=first(k) and len(z)>=4: WIDE.append((g,name,k+1,len(z),"new best" if k in P_ else "not a new best"))
    NB2.append((g,len(R),sum(any(R[j]["sr"]>=first(j) for j in near[i] if j) for i in range(len(R)))))
    USED.append((g,name,len(R),len(P_),len(after)))
    if g=="v09": REC.append((name,len([c for c in recs if c in ix]),sum(1 for c in recs if c in ix and ix[c] in after)))
    allev+=[dict(e,gen=g) for e in ev]; mg=[len(z) for z in regs.values() if len(z)>1]
    rec_nb=sum(1 for c in recs if c in ix and near[ix[c]]); rec_both=0
    for c in recs:
        if c not in ix: continue
        z=defaultdict(set)
        for j in range(len(R)):
            d=diff(R[ix[c]]["sh"],R[j]["sh"])
            if d is not None and len(d)==1: (a_,b_),=d; z[a_].add(b_>a_)
        rec_both+=any(len(q)==2 for q in z.values())
    print(f"{g} {name:26s} runs {len(R):3d} regs {len(regs):3d} batches>1 {len(mg)} (runs in them {sum(mg)}) | one-constant neighbour of an earlier run {sum(map(bool,near)):3d}  any constants-only change {sum(tune):3d} | new bests {len(ev)} pass gate {sum(e['passes'] for e in ev)} | recommended {len(recs)} in runs {sum(c in ix for c in recs)} one-constant step from earlier {rec_nb} with both sides of a constant run {rec_both}")
json.dump(allev,open(f"{N}/events.json","w"))
print()
for gen in ("v09","v04+v08"):
    for p in (True,False):
        E=[e for e in allev if (e["gen"]=="v09")==(gen=="v09") and e["passes"]==p and not e["first"]]
        if E:
            c=defaultdict(int)
            for e in E: c[e["next"]]+=1
            print(gen,"new best passes the gate" if p else "new best below the gate",len(E),"| at least 1 neighbour among next 7 runs",sum(e["later7"]>0 for e in E),"mean",round(np.mean([e["later7"] for e in E]),2),"| at least 2:",sum(e["later7"]>1 for e in E),"| ever a constant with both sides:",sum(e["both"]>0 for e in E),"| next run built",dict(c),"| itself a neighbour of an earlier run",sum(e["nbr_itself"] for e in E))

print(); [print(*r) for r in RINGS]
print("runs after a passing new best that are its neighbours, by line:",[(u[1][:14],u[4],u[2]) for u in USED]); 
for n,s in (("v09",[u for u in USED if u[0]=="v09"]),("all",USED)): print(n,"lines",len(s),"runs",sum(u[2] for u in s),"passing new bests",sum(u[3] for u in s),"neighbour runs",sum(u[4] for u in s),"share %.3f"%(sum(u[4] for u in s)/sum(u[2] for u in s)),"rings of six per line %.2f"%(sum(u[4] for u in s)/6/len(s)))
print("recommended candidates that are a neighbour of a passing new best:",REC)
print("within two runs, built on an earlier best:"); [print("  ",*b) for b in BACK]
print("any passing run with four or more later neighbours:"); [print("  ",*w) for w in WIDE]
for n,s in (("v09",[u for u in NB2 if u[0]=="v09"]),("older",[u for u in NB2 if u[0]!="v09"]),("all",NB2)): print(n,"runs one constant from any earlier passing run",sum(u[2] for u in s),"of",sum(u[1] for u in s))
for n,s in (("older",[u for u in USED if u[0]!="v09"]),): print(n,"neighbour runs after a passing new best",sum(u[4] for u in s),"of",sum(u[2] for u in s))
```

</details>
