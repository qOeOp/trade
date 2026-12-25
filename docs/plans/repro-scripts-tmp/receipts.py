"""Recorded per-contract receipt against the pilot's rebuilt one (today's market, recorded code): every field that differs. No return read."""
import sys,json,os; sys.path.insert(0,"/tmp/repro-7-20261225/scripts"); from q import q
P="/tmp/bold-pilot-5160-20261223/runs"
def flat(x,p=""):
    if isinstance(x,dict):
        for k,v in x.items(): yield from flat(v,f"{p}.{k}")
    elif isinstance(x,list) and x and isinstance(x[0],dict):
        for i,v in enumerate(x): yield from flat(v,f"{p}[{i}]")
    else: yield p,json.dumps(x)
for n in sorted(os.listdir(P)):
    if not (n.startswith("parent-") and n.endswith(".json")): continue
    _,g,t=n[:-5].split("-")
    r=q(g,f"SELECT HEX(c.content) h FROM evidence_bundle b JOIN evidence e USING(bundle) JOIN evidence_content c USING(sha256) WHERE b.trial_id={t} AND b.kind='start'")[0]; old=json.loads(bytes.fromhex(r["h"])); new=json.load(open(f"{P}/{n[:-5]}/input-coverage.json"))
    io,inw=old["input_identity"],new["input_identity"]; print("==",g,t,"export same:",io["export_content_sha256"]==inw["export_content_sha256"],"universe",old["effective_config"]["universe_sha256"]==new["effective_config"]["universe_sha256"],"contracts",len(old["export_receipts"]),len(new["export_receipts"]))
    if len(old["export_receipts"])>20: continue
    for s in sorted(old["export_receipts"]):
        a,b=(dict(flat(x["export_receipts"][s])) for x in (old,new)); d=[(k,a.get(k,"-")[:60],b.get(k,"-")[:60]) for k in sorted(a.keys()|b.keys()) if a.get(k)!=b.get(k)]
        if d: print("  ",s,d)
