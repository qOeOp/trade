"""Per closed line of v0.4/v0.5/v0.8/main: each candidate's holdout and development readings from the stored daily returns (annual return, daily-close drawdown, Sharpe). Public clones only."""
import sys,math,json; sys.path.insert(0,"/tmp/repro-7-20261225/scripts"); from q import q
def m(r):
    n=len(r)
    if n<2: return None
    e=p=1;dd=0
    for x in r: e*=1+x; p=max(p,e); dd=max(dd,1-e/p)
    mu=sum(r)/n; s=math.sqrt(sum((x-mu)**2 for x in r)/(n-1))
    return (max(e,0)**(365/n)-1, dd, mu/s*math.sqrt(365) if s else 0,n)
out={}
for g,ls in (("v0.4",(1,2,3)),("v0.5",(1,2,3)),("v0.8",(1,3)),("main",(5,))):
    for l in ls:
        T=q(g,f"SELECT t.trial_id,t.purpose,t.source_sha256 s,DATE(t.trade_start) a,DATE(t.trade_end) b,r.status FROM trial t JOIN run r USING(trial_id) WHERE t.line_id={l} AND t.purpose IN('research','history')")
        R={}
        for x in q(g,f"SELECT rr.trial_id t,rr.native_return x FROM run_return rr JOIN trial t USING(trial_id) WHERE t.line_id={l} AND t.purpose IN('research','history') ORDER BY rr.trial_id,rr.ts_event_ns"): R.setdefault(x["t"],[]).append(float(x["x"]))
        rows={}
        for t in T:
            k="dev" if t["purpose"]=="research" else ("holdout" if t["a"][:7]=="2024-10" and t["b"]>="2026-09" else None)
            if k and t["trial_id"] in R: rows.setdefault(t["s"],{})[k]=(t["trial_id"],t["status"],m(R[t["trial_id"]]))
        out[f"{g}/{l}"]=rows; H=[(v["holdout"],v.get("dev")) for v in rows.values() if "holdout" in v]
        H.sort(key=lambda z:-(z[0][2] or [0]*3)[0])
        print("\n##",g,l,"candidates",len(rows),"with holdout",len(H))
        for h,d in H[:4]: print("  hold",h[0],h[1],[round(x,4) for x in h[2]],"dev",d and (d[0],[round(x,4) for x in d[2]]))
        ok=[h[0] for h,d in H if h[2][0]>=.2 and h[2][1]<=.15]; print("  holdout ret>=20% and dd<=15%:",ok)
json.dump(out,open("/tmp/repro-7-20261225/out/verdicts.json","w"))
