"""One stored run again: recorded source, image, host code and arguments; market given. usage (in the host directory): rr.py GEN TRIAL MARKET TAG [SYMBOLS,...]. Outside every ledger; output under /tmp."""
import sys,os,json,pathlib,subprocess,time,hashlib; sys.path[:0]=[os.getcwd()]
import concurrent.futures as cf
class One(cf.ProcessPoolExecutor):
    def __init__(s,*a,**k): super().__init__(1,mp_context=k.get("mp_context"))
cf.ProcessPoolExecutor=One
R="/tmp/repro-7-20261225"
def q(g,s): return json.loads(subprocess.run(["dolt","sql","-r","json","-q",s],cwd=f"{R}/clones/{g}",capture_output=True,text=True,check=True).stdout or "{}").get("rows",[])
def main():
    from replay import entry
    g,t,m,tag=sys.argv[1:5]; sub=sys.argv[5].split(",") if len(sys.argv)>5 else None; os.nice(10)
    c=q(g,f"SELECT t.image_ref,t.market_day,t.runner_argv,c.entry_class,t.source_sha256 s,HEX(c.source) b FROM trial t JOIN candidate c ON c.source_sha256=t.source_sha256 WHERE t.trial_id={int(t)}")[0]
    body=bytes.fromhex(c["b"]); assert hashlib.sha256(body).hexdigest()==c["s"]; v=c["runner_argv"]; v=json.loads(v) if isinstance(v,str) else v
    drop={"--market-root","--market-day","--universe","--strategy-file","--strategy-class","--strategy-sha256","--execution-binding","--output"}; a=[]; skip=False
    for x in v:
        if x.startswith("--"): skip=x in drop
        if not skip: a.append(x)
    if sub: i=a.index("--symbols")+1; j=next((k for k in range(i,len(a)) if a[k].startswith("--")),len(a)); a[i:j]=sub
    out=pathlib.Path(f"{R}/runs/{tag}"); out.parent.mkdir(exist_ok=True); t0=time.time(); T=f"{R}/exports/run"; os.makedirs(T,exist_ok=True); os.environ["TMPDIR"]=T; import tempfile; tempfile.tempdir=T
    try: r=entry.replay_unrecorded(json.load(open(f"{R}/out/market-{m}.json")),str(c["market_day"])[:10],body,c["entry_class"],c["image_ref"],a,out,f"repro7-{tag}",timeout=2400)
    except Exception as e: r={"status":"refused","problems":[{"code":getattr(e,"code",type(e).__name__),"message":str(getattr(e,"message",e))[:1500]}]}
    r|={"gen":g,"trial":int(t),"market":m,"tag":tag,"seconds":round(time.time()-t0),"load":round(os.getloadavg()[0],1)}; json.dump(r,open(f"{out}.json","w"),indent=1,default=str); print(r["status"],tag,r["seconds"],"s",[p.get("code") for p in r["problems"]][:4],flush=True)
if __name__=="__main__": main()
