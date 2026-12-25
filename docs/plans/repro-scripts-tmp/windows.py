"""Which stored inputs still have an export in the old cache: match window ns and contracts."""
import json,os,datetime as d,sys
A=json.load(open("/tmp/repro-7-20261225/out/inputs.json")); C=os.path.join(os.environ["TMPDIR"],"trade-market-catalog")
ns=lambda s:int(d.datetime.fromisoformat(s.replace("Z","+00:00")).timestamp())*10**9
W=[]
for day in sorted(os.listdir(C)):
    p=f"{C}/{day}"
    if os.path.isdir(p): W+=[(day,w,set(os.listdir(f"{p}/{w}"))) for w in os.listdir(p) if os.path.isdir(f"{p}/{w}")]
print(len(W),"cached windows")
for a in sorted(A,key=lambda a:a["first"]):
    hit=[(x,w) for x,w,s in W if w.startswith(f"{ns(a['start'])}-{ns(a['end'])}-") and set(a["symbols"])<=s]
    if hit: print(a["gen"],a["export"][:8],a["start"][:10],a["end"][:10],a["n"],a["days"],sum(v for k,v in a["runs"].items() if k[:2] in("re","hi")),a["first"][5:16],[f"{x}/{w[40:]} {d.datetime.fromtimestamp(os.stat(f'{C}/{x}/{w}').st_mtime):%m-%d %H:%M}" for x,w in hit])
