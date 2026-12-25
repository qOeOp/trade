"""Recorded membership hash of each fast input against the membership today's universe months give, under each rule name. Run in a host directory."""
import sys,json,os,hashlib; sys.path[:0]=[os.getcwd(),"/tmp/repro-7-20261225/scripts"]
from q import q
from market import files,universe
from registration import inputs as ri
import datetime as d
ns=lambda s:int(d.datetime.fromisoformat(s.replace("Z","+00:00")).timestamp())*10**9
prof=json.load(open(os.path.expanduser("~/.local/share/trade/ledgers/market.json")))
import glob
A=[a for a in json.load(open("/tmp/repro-7-20261225/out/inputs.json")) if a["n"]<30 and sum(v for k,v in a["runs"].items() if k[:2] in("re","hi"))]
m=files.open_market(prof,"reader")
def build(day,syms,a,b,rule):
    p=universe.membership_path(m,day,b)["membership"]; clip=getattr(ri,"_clipped")
    f=clip.__code__.co_argcount
    return {"market_day":day,"universe_rule":rule,"membership":{s:clip([list(i) for i in p.get(s,[])],a,b) for s in syms}}
out={}
for a in A:
    if a["gen"]=="main": continue
    r=q(a["gen"],f"SELECT HEX(c.content) h,t.market_day d,t.universe_rule u FROM trial t JOIN evidence_bundle b ON b.trial_id=t.trial_id JOIN evidence e USING(bundle) JOIN evidence_content c USING(sha256) WHERE t.trial_id={a['trials'][0]} AND b.kind='start'")[0]
    c=json.loads(bytes.fromhex(r["h"]))["effective_config"]; day=str(r["d"])[:10]
    v=build(day,sorted(a["symbols"]) if False else a["symbols"],ns(a["start"]),ns(a["end"]),r["u"]); h=hashlib.sha256(ri._encoded(v)).hexdigest()
    print(a["gen"],a["export"][:8],r["u"],"membership as recorded:",h==c["universe_sha256"], {s:len(x) for s,x in v["membership"].items()} if h!=c["universe_sha256"] else ""); out[a["export"]]=v
    
json.dump(out,open("/tmp/repro-7-20261225/out/members.json","w"))
