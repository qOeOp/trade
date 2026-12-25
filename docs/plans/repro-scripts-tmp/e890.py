"""Group E: the ledger's BTC/ETH/SOL entries of trial 890 from 2024-03-01, matched to the minute by each arm; and the 2024-03-20 04:35 BTC short."""
import sys,csv,datetime as d; sys.path.insert(0,"/tmp/repro-7-20261225/scripts"); from q import q; csv.field_size_limit(10**9)
def ts(x):
    try: return int(x)//10**9
    except ValueError: return int(d.datetime.fromisoformat(x).timestamp())
u=lambda *a:int(d.datetime(*a,tzinfo=d.UTC).timestamp()); S={"BTCUSDT","ETHUSDT","SOLUSDT"}; X=(u(2024,3,20,4,35),"BTCUSDT")
L={(int(r["ts_opened_ns"])//10**9//60*60,r["instrument_id"].split("-")[0]) for r in q("v0.5","SELECT ts_opened_ns,instrument_id FROM run_cycle WHERE trial_id=890")}; L={x for x in L if x[1] in S}
for a in ("now","oi5"):
    N={(ts(r["ts_opened"])//60*60,r["instrument_id"].split("-")[0]) for r in csv.DictReader(open(f"/tmp/repro-7-20261225/runs/E-890-{a}/reports/positions.csv"))}
    for n,lo,hi in (("before 2024-03",0,u(2024,3,1)),("from 2024-03",u(2024,3,1),u(2025,1,1))):
        l={x for x in L if lo<=x[0]<hi}; m={x for x in N if lo<=x[0]<hi}; print(a,n,"ledger",len(l),"replay",len(m),"both",len(l&m),"only replay",len(m-l))
    print("  extra BTC short 2024-03-20 04:35 (+-3 min):",any(abs(x[0]-X[0])<=180 and x[1]==X[1] for x in N))
