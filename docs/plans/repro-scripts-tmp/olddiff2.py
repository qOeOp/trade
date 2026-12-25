"""The changed minutes of BTCUSDT, old rule and new."""
import pyarrow.parquet as pq,datetime as d
O="/Users/vx/trade-pack-sim/home/.local/share/trade/market"; N="/tmp/repro-7-20261225/market-now"
for m in ("2023-11","2024-10","2025-01"):
    a,b=(pq.read_table(f"{R}/bar/{m}.parquet",filters=[("symbol","=","BTCUSDT"),("price_type","=","LAST")]).to_pandas().set_index("ts_open") for R in (O,N)); j=a.join(b,lsuffix="_o",rsuffix="_n"); x=j[(j.close_o!=j.close_n)|(j.volume_o!=j.volume_n)|(j.open_o!=j.open_n)|(j.high_o!=j.high_n)|(j.low_o!=j.low_n)]
    print(m,len(x),"old volume 0:",int((x.volume_o==0).sum()),"new volume 0:",int((x.volume_n==0).sum()),"largest close change %",round(float((x.close_n/x.close_o-1).abs().max()*100),3))
    for t,r in list(x.iterrows())[:2]+list(x.iterrows())[-2:]: print("  ",d.datetime.fromtimestamp(t/1000,d.UTC),[r[c+"_o"]/1e8 for c in("open","high","low","close")],r.volume_o,"->",[r[c+"_n"]/1e8 for c in("open","high","low","close")],r.volume_n)
