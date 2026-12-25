"""Label test on the ledger's own entries: at each entry of trials 890/905 (BTC, ETH, SOL), is the source's open-interest condition true under the label stored today (T) and under T - 5 min? No return read."""
import sys,csv,glob,collections,datetime as d,bisect; sys.path.insert(0,"/tmp/repro-7-20261225/scripts"); from q import q
import pandas as pd; csv.field_size_limit(10**9)
N="/tmp/repro-7-20261225/market-now/metrics"; f=lambda n:d.datetime.fromtimestamp(n,d.UTC).strftime("%Y-%m-%d %H:%M")
OI={}
for s in ("BTCUSDT","ETHUSDT","SOLUSDT"):
    t=pd.concat([pd.read_parquet(x) for x in sorted(glob.glob(f"{N}/*/{s}.parquet"))]).sort_values("create_time"); OI[s]=([int(x)//1000 for x in t.create_time],[float(x) for x in t.sum_open_interest])
def cond(s,sec,shift):
    T,V=OI[s]; at=sec//300*300; i=bisect.bisect_right(T,at-600+shift)      # rows visible at the bar's close: create_time + 10 min; shift 300 = the label was 5 min earlier
    w=V[max(0,i-12):i]; return V[i-1]<=sum(w)/len(w) if len(w)==12 else None
for t in (890,905):
    E=sorted({(int(r["ts_opened_ns"])//10**9,r["instrument_id"].split("-")[0]) for r in q("v0.5",f"SELECT ts_opened_ns,instrument_id FROM run_cycle WHERE trial_id={t}")}); E=[e for e in E if e[1] in OI]
    by=collections.defaultdict(lambda:[0,0,0])
    for sec,s in E:
        k=f(sec)[:7]; by[k][0]+=1; by[k][1]+=not cond(s,sec,0); by[k][2]+=not cond(s,sec,300)
    print(t,"entries",len(E),"| month: entries, impossible under T, impossible under T-5"); print("  ",{k:tuple(v) for k,v in sorted(by.items())})
    print("   first impossible under T:",[(f(a),s) for a,s in E if not cond(s,a,0)][:4],"last impossible under T-5:",[(f(a),s) for a,s in E if not cond(s,a,300)][-4:])
