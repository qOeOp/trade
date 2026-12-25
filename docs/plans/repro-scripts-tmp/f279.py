"""v0.6 trial 279: the ledger's cycles against the pilot's 60-day replay, first differences in the full instrument id, side, size and PnL; and the strategy's universe size."""
import sys,csv,datetime as d; sys.path.insert(0,"/tmp/repro-7-20261225/scripts"); from q import q
csv.field_size_limit(10**9); f=lambda s:d.datetime.fromtimestamp(s,d.UTC).strftime("%m-%d %H:%M")
def ts(x):
    try: return int(x)
    except ValueError: return int(d.datetime.fromisoformat(x).timestamp()*1e9)
E=int(d.datetime(2021,11,29,tzinfo=d.UTC).timestamp())
P="/tmp/bold-pilot-5160-20261223/runs/"
old=[(int(r["ts_opened_ns"])//10**9,r["instrument_id"].split(".")[0],r["side"],round(float(r["realized_pnl"]),2),round(float(r["commissions"]),3)) for r in q("v0.6","SELECT * FROM run_cycle WHERE trial_id=279")]
rows=list(csv.DictReader(open(P+"parent-v0.6-279/reports/positions.csv"))); print(rows[0].keys())
new=[(ts(r["ts_opened"])//10**9,r["instrument_id"].split(".")[0],r["entry"],round(float(r["realized_pnl"].split()[0]),2),0) for r in rows]
old=[x for x in old if x[0]<E]; new=[x for x in new if x[0]<E]; print(len(old),len(new))
n=lambda s:s.replace("-PERP","")
import re; b=lambda s:re.sub(r"-E\d+","",n(s))
A={(x[0],n(x[1])):x for x in old}; B={(x[0],n(x[1])):x for x in new}
print("ids with a suffix in the ledger's window",sorted({n(x[1]) for x in old if "-E" in x[1]}),"replay",sorted({n(x[1]) for x in new if "-E" in x[1]}))
A2={(x[0],b(x[1])):x for x in old}; B2={(x[0],b(x[1])):x for x in new}
for k in sorted(A2.keys()|B2.keys())[:400]:
    o,w=A2.get(k),B2.get(k)
    if not o or not w or abs(o[3]-w[3])>.02 or n(o[1])!=n(w[1]): print(f(k[0]),k[1],o and o[1:],w and w[1:])
