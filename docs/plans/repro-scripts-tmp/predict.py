"""Which stored inputs hold data that changed (corrected minutes, or relabelled open interest), and does the rebuild agree. Census over every distinct stored input."""
import json,glob,datetime as d
R="/tmp/repro-7-20261225/out/"; A=json.load(open(R+"inputs.json")); D=("2023-11-10","2023-11-14","2024-10-28","2025-01-14","2025-01-29")
got={}
for f in glob.glob(R+"exp-own-*.json"): x=json.load(open(f)); got[x["export"][:8]]=x["got"]==x["export"]
T={}
for a in A:
    a["hit"]=[x for x in D if a["start"][:10]<=x<a["end"][:10] and (x!="2023-11-10" or {"BTCUSDT","STEEMUSDT"}&set(a["symbols"]))]
    a["oi"]=bool(a["metrics"]) and a["end"][:10]>"2024-02-01"
    a["daily"]=[x for x in D if x<a["end"][:10] and (x!="2023-11-10" or {"BTCUSDT","STEEMUSDT"}&set(a["symbols"]))]  # the export's daily bars run from the contract's first day to the window's end
    old=a["gen"] in("v0.4","v0.5","v0.6"); a["aff"]=old and bool(a["daily"] or a["oi"]); a["traded"]=old and bool(a["hit"] or a["oi"])
    k=a["export"][:8]
    if k in got: print(a["gen"],k,a["start"][:10],a["end"][:10],"n",a["n"],"metrics",a["metrics"],"hit",a["hit"],"predicted","different" if a["aff"] else "same","| rebuilt","same" if got[k] else "different")
    for p,n in a["runs"].items():
        if p[:2] in("re","hi") and not p.endswith("None"):
            for l in a["lines"] if len(a["lines"])==1 else [x for x in a["lines"] if x not in(None,"None")]:
                t=T.setdefault((a["gen"],l,p.split("/")[0]),[0,0,0]); t[0]+=n; t[1]+=n*a["aff"]; t[2]+=n*a["traded"]
print(); [print(k,"runs",v[0],"input hash cannot be rebuilt",v[1],"changed data inside the replay window",v[2]) for k,v in sorted(T.items(),key=str)]
json.dump([dict(gen=a["gen"],export=a["export"],aff=a["aff"],traded=a["traded"],hit=a["hit"],oi=a["oi"]) for a in A],open(R+"affected.json","w"))
