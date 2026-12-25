"""Registered comparison: each finished sample run against the ledger's stored daily returns (days the ledger has)."""
import sys,json,csv,glob,os,math,datetime as d; sys.path.insert(0,"/tmp/repro-7-20261225/scripts"); from q import q; from verdicts_m import m
R="/tmp/repro-7-20261225/runs"; f=lambda n:d.datetime.fromtimestamp(n/1e9,d.UTC).strftime("%Y-%m-%d")
def ts(x):
    try: return int(x)
    except ValueError: return int(d.datetime.fromisoformat(x).timestamp()*1e9)
for p in sorted(glob.glob(R+"/*.json"),key=os.path.getmtime):
    r=json.load(open(p)); g,t=r["gen"],r["trial"]; o=p[:-5]
    if not os.path.exists(o+"/reports/returns_series.csv"): print(r["tag"],r["status"],[(x["code"],x["message"][:200]) for x in r["problems"]][:2]); continue
    rows=list(csv.DictReader(open(o+"/reports/returns_series.csv"))); k=list(rows[0]); new={ts(x[k[0]]):float(x[k[-1]] if "return" not in k else x["return"]) for x in rows}
    old={int(x["n"]):float(x["x"]) for x in q(g,f"SELECT ts_event_ns n,native_return x FROM run_return WHERE trial_id={t} ORDER BY ts_event_ns")}
    if r["tag"].startswith("E"): print(r["tag"],r["status"],"entries test only"); continue
    miss=[n for n in old if n not in new]; diff=[n for n in old if n in new and abs(old[n]-new[n])>1e-6]; a,b=m([old[n] for n in sorted(old)]),m([new.get(n,0) for n in sorted(old)])
    print(g,t,r["tag"],r["status"],r["seconds"],"s days",len(old),"missing",len(miss),"differ",len(diff),"first",f(min(diff)) if diff else "-","max",f"{max((abs(old[n]-new[n]) for n in diff),default=0):.2e}","| sharpe %.4f -> %.4f (%+.4f) | annual %.4f -> %.4f | dd %.4f -> %.4f"%(a[2],b[2],b[2]-a[2],a[0],b[0],a[1],b[1]))
