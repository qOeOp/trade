"""Positions that differ between the ledger's stored cycles and the pilot's replay, per v0.5 miss."""
import sys,csv; sys.path.insert(0,"/tmp/repro-7-20261225/scripts"); from q import q
import datetime as d; csv.field_size_limit(10**9)
P="/tmp/bold-pilot-5160-20261223/runs"; f=lambda n:d.datetime.fromtimestamp(int(n)/1e9,d.UTC).strftime("%Y-%m-%d %H:%M")
def ts(x):
    try: return int(x)
    except ValueError: return int(d.datetime.fromisoformat(x).timestamp()*1e9)
for t in (286,294,890,905,953,993):
    old={(r["instrument_id"].split("-")[0],int(r["ts_opened_ns"])//10**9):(r["side"],int(r.get("ts_closed_ns") or 0)//10**9,round(float(r["realized_pnl"]),2)) for r in q("v0.5",f"SELECT * FROM run_cycle WHERE trial_id={t}")}
    new={(r["instrument_id"].split("-")[0],ts(r["ts_opened"])//10**9):(r["entry"],ts(r["ts_closed"])//10**9 if r["ts_closed"] else 0,round(float(r["realized_pnl"].split()[0]),2)) for r in csv.DictReader(open(f"{P}/parent-v0.5-{t}/reports/positions.csv"))}
    z=sorted((k[1],k[0],k in old,k in new,old.get(k),new.get(k)) for k in old.keys()|new.keys() if k not in old or k not in new or old[k][1]!=new[k][1] or abs(old[k][2]-new[k][2])>.02)
    only=[x for x in z if x[2]!=x[3]]
    print("==",t,len(old),len(new),"differ",len(z),"only one side",[(f(x[0]*10**9),x[1],"ledger" if x[2] else "replay") for x in only][:14]); print("   first",[(f(x[0]*10**9),x[1],x[4],x[5]) for x in z[:3]])
