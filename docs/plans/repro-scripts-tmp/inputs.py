"""Distinct stored inputs: (generation, export hash) with the window, contracts, tracks, builds and run counts."""
import sys,json; sys.path.insert(0,"/tmp/repro-7-20261225/scripts"); from q import q,G
from concurrent.futures import ThreadPoolExecutor as T
def one(g):
    I={}
    for t in q(g,"SELECT t.trial_id,t.purpose,t.line_id,t.export_sha256 x,t.build_revision b,t.image_ref im,t.market_day d,t.universe_rule u,t.lifecycle_bundle lb,t.input_start i,t.trade_start s,t.trade_end e,t.runner_argv a,t.created_at c,r.status st FROM trial t LEFT JOIN run r USING(trial_id)"):
        a=t["a"]; a=json.loads(a) if isinstance(a,str) else a
        def val(k): return a[a.index(k)+1] if k in a else None
        S=[]
        if "--symbols" in a:
            for z in a[a.index("--symbols")+1:]:
                if z.startswith("--"): break
                S.append(z)
        k=t["x"]; e=I.setdefault(k,dict(gen=g,export=k,start=val("--start"),end=val("--end"),symbols=S,n=len(S),trades="--trades" in a,metrics="--metrics" in a,other=[z for z in a if z.startswith("--")],days=set(),builds={},bundle=set(),lines=set(),runs={},trials=[],first=t["c"],last=t["c"]))
        e["days"].add(str(t["d"])[:10]); e["builds"][t["b"]]=t["im"]; e["bundle"].add(t.get("lb")); e["lines"].add(t.get("line_id")); q_=f"{t['purpose']}/{t.get('st')}"; e["runs"][q_]=e["runs"].get(q_,0)+1; e["trials"].append(t["trial_id"]); e["first"]=min(e["first"],t["c"]); e["last"]=max(e["last"],t["c"])
    return list(I.values())
with T(6) as p: A=[x for v in p.map(one,G) for x in v]
json.dump(A,open("/tmp/repro-7-20261225/out/inputs.json","w"),default=lambda s:sorted(map(str,s)),indent=0)
A.sort(key=lambda e:(e["gen"],e["first"]))
for e in A: print(e["gen"],e["export"][:8],e["start"][:10],e["end"][:10],"n",e["n"],e["symbols"][:4] if e["n"]<9 else "","T" if e["trades"] else "","M" if e["metrics"] else "",sorted(e["days"]),sorted(map(str,e["bundle"])),"L",sorted(map(str,e["lines"])),[b[:7] for b in e["builds"]],{k:v for k,v in e["runs"].items() if k[:2] in("re","hi")} or "-",e["first"][5:16])
