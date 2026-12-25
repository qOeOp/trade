"""Rebuild stored inputs on a market copy with a host revision's own exporter; compare the total hash with the stored one. Run in the host directory.
usage: exp.py TAG MARKET_PROFILE EXPORT8...   (no ledger, no replay; files kept under /tmp/repro-7-20261225/exports/TAG)"""
import sys,os,json,time,hashlib,inspect,pathlib; sys.path[:0]=[os.getcwd()]
import concurrent.futures as cf
class One(cf.ProcessPoolExecutor):
    def __init__(s,*a,**k): super().__init__(1,mp_context=k.get("mp_context"))
cf.ProcessPoolExecutor=One
import datetime as d; ns=lambda s:int(d.datetime.fromisoformat(s.replace("Z","+00:00")).timestamp())*10**9
if __name__=="__main__":
    os.nice(10); tag,prof=sys.argv[1:3]; R="/tmp/repro-7-20261225"; T=f"{R}/exports/{tag}"; os.makedirs(T,exist_ok=True); os.environ["TMPDIR"]=T; import tempfile; tempfile.tempdir=T
    from registration import inputs as ri
    prof=json.load(open(prof)); A={a["export"][:8]:a for a in json.load(open(f"{R}/out/inputs.json"))}; W=json.load(open(f"{R}/out/windows.json"))
    for k in sys.argv[3:]:
        a=A[k]; t=time.time(); p=inspect.signature(ri.market_inputs).parameters; kw={}
        if "tracks" in p: kw["tracks"]=("metrics",) if a["metrics"] else ()
        else: kw|={"include_quotes":False,"include_trades":a["trades"],"include_metrics":a["metrics"]}
        w=W[k]; day=os.environ.get("DAY") or sorted(a["days"])[0]
        try: x=ri.market_inputs(prof,day,{n:ns(w[n]) for n in("start","trade_start","end")},{"symbols":list(a["symbols"])},None,True,None,**kw)
        except Exception as e: print(tag,a["gen"],k,"REFUSED",getattr(e,"code",type(e).__name__),str(getattr(e,"message",e))[:300],flush=True); continue
        root=pathlib.Path(x["root"]); got=x["identity"]["export_content_sha256"]; F={str(f.relative_to(root)):hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(root.rglob("*")) if f.is_file()}
        json.dump(dict(gen=a["gen"],export=a["export"],got=got,root=str(root),member=str(x["membership_file"]),day=day,files=F),open(f"{R}/out/exp-{tag}-{k}.json","w"),indent=0)
        print(tag,a["gen"],k,a["start"][:10],a["end"][:10],a["n"],"SAME" if got==a["export"] else "DIFFERENT",round(time.time()-t),"s",flush=True)
