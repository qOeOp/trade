"""Where the stored open-interest label changes: a day whose 00:00 row equals the row before it (five values equal) starts a T-labelled run after a T-5 one."""
import pyarrow.dataset as ds,pandas as pd,datetime as d
N="/tmp/repro-7-20261225/market-now/metrics"; V=['sum_open_interest','count_toptrader_long_short_ratio','sum_toptrader_long_short_ratio','count_long_short_ratio']
import glob
for s in ("BTCUSDT","ETHUSDT","SOLUSDT"):
    t=pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(f"{N}/*/{s}.parquet"))]).sort_values("create_time").reset_index(drop=True)
    p=t.shift(1); same=((t[V]==p[V])|(t[V].isna()&p[V].isna())).all(axis=1); f=lambda x:d.datetime.fromtimestamp(x/1000,d.UTC).strftime("%Y-%m-%d %H:%M")
    q=t[same]; mid=q[q.create_time%86400000==0]; gap=t[(t.create_time-p.create_time)>300000]; dup0=[f(x) for x in mid.create_time]
    print(s,len(t),"rows equal to the one before:",len(q),"at midnight:",len(mid),dup0[:20]); print("   other equal rows",[f(x) for x in q[q.create_time%86400000!=0].create_time][:12]); print("   gaps",len(gap),[(f(a),int(b)) for a,b in zip(gap.create_time,(t.create_time-p.create_time)[gap.index]/60000)][:25])
