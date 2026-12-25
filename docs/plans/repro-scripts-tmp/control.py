"""Nondeterminism at no cost: every history control run (the development window again) against its research run, daily returns from the public clones."""
import sys; sys.path.insert(0,"/tmp/repro-7-20261225/scripts"); from q import q; import concurrent.futures as cf
def one(g):
    P=q(g,"""SELECT t.trial_id h,r.trial_id d,t.export_sha256=r.export_sha256 same_in,t.image_ref=r.image_ref same_img FROM trial t JOIN trial r ON r.source_sha256=t.source_sha256 AND r.line_id=t.line_id AND r.trade_start=t.trade_start AND r.trade_end=t.trade_end AND r.purpose='research'
      JOIN run a ON a.trial_id=t.trial_id JOIN run b ON b.trial_id=r.trial_id WHERE t.purpose='history'""")
    ids=sorted({p[k] for p in P for k in"hd"}); R={}
    if ids:
        for x in q(g,f"SELECT trial_id t,ts_event_ns n,native_return x FROM run_return WHERE trial_id IN({','.join(map(str,ids))})"): R.setdefault(x["t"],{})[x["n"]]=float(x["x"])
    C={}
    for p in P:
        a,b=R.get(p["h"],{}),R.get(p["d"],{}); m=max((abs(a.get(k,9)-b.get(k,9)) for k in a.keys()|b.keys()),default=None)
        C.setdefault((bool(int(p["same_in"])),bool(int(p["same_img"]))),[]).append((m,p["h"],p["d"]))
    return g,{k:dict(pairs=len(v),empty=sum(x[0] is None for x in v),exact=sum(x[0]==0 for x in v),within=sum(x[0] is not None and x[0]<=1e-6 for x in v),worst=sorted((x for x in v if x[0]),reverse=True)[:3]) for k,v in C.items()}
with cf.ThreadPoolExecutor(3) as ex:
    for g,r in ex.map(one,("v0.4","v0.5","v0.6","v0.7","v0.8","main")): print(g,"(same input, same image):",r)
