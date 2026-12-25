"""Three derived /tmp markets (symlinks to the read-only clone, only the named files rewritten): old23 = BTCUSDT's 99 minutes of 2023-11-10 as stored before 9 December; oi5 = BTC/ETH/SOL open interest 5 minutes earlier for 2024-03..2024-09; sixoi = BTC's metrics rows also under DOGE/XRP/BNB (only for a source that does not read the values)."""
import os,sys,json,pyarrow as pa,pyarrow.parquet as pq,pyarrow.compute as pc
R="/tmp/repro-7-20261225"; N=f"{R}/market-now"; O="/Users/vx/trade-pack-sim/home/.local/share/trade/market"
def link(src,dst):
    os.makedirs(dst,exist_ok=True)
    for f in os.listdir(src):
        if not os.path.lexists(f"{dst}/{f}"): os.symlink(f"{src}/{f}",f"{dst}/{f}")
def tree(name,sub):
    d=f"{R}/market-{name}"; link(N,d); json.dump({"name":"market","holds":"market","kind":"active","root":d},open(f"{R}/out/market-{name}.json","w"))
    if os.path.islink(f"{d}/{sub}"): os.unlink(f"{d}/{sub}"); link(f"{N}/{sub}",f"{d}/{sub}")
    return d
def put(t,p):
    if os.path.lexists(p): assert os.path.islink(p) or p.startswith(R+"/market-"); os.unlink(p)
    pq.write_table(t,p,compression="zstd",row_group_size=1000000)
which=sys.argv[1]
if which=="old23":
    d=tree("old23","bar"); f="bar/2023-11.parquet"; t=pq.read_table(f"{N}/{f}"); lo=1699628820000; hi=lo+99*60000
    k=pc.and_(pc.and_(pc.equal(t["symbol"].cast(pa.string()),"BTCUSDT"),pc.equal(t["price_type"].cast(pa.string()),"LAST")),pc.and_(pc.greater_equal(t["ts_open"],lo),pc.less(t["ts_open"],hi)))
    old=pq.read_table(f"{O}/{f}",filters=[("symbol","=","BTCUSDT"),("price_type","=","LAST"),("ts_open",">=",lo),("ts_open","<",hi)]).cast(t.schema); assert old.num_rows==99
    i=pc.indices_nonzero(k).to_pylist(); assert len(i)==99 and i==list(range(i[0],i[0]+99)); new=pa.concat_tables([t.slice(0,i[0]),old.sort_by("ts_open"),t.slice(i[0]+99)]); assert new.num_rows==t.num_rows
    print("rows changed",99,"old volume 0:",sum(v==0 for v in old["volume"].to_pylist())); put(new,f"{d}/{f}")
else:
    d=tree(which,"metrics"); months=sorted(m for m in os.listdir(f"{N}/metrics")) if which=="sixoi" else [f"2024-{m:02d}" for m in range(3,10)]
    for m in months:
        s=f"{N}/metrics/{m}"; g=f"{d}/metrics/{m}"
        if os.path.islink(g): os.unlink(g)
        link(s,g)
        if which=="sixoi":
            t=pq.read_table(f"{s}/BTCUSDT.parquet") if os.path.exists(f"{s}/BTCUSDT.parquet") else None
            for x in ("DOGEUSDT","XRPUSDT","BNBUSDT"):
                if t is not None and not os.path.exists(f"{g}/{x}.parquet"): put(t.set_column(0,t.schema.field(0),pa.array([x]*t.num_rows,pa.string()).cast(t.schema.field(0).type)),f"{g}/{x}.parquet")
        else:
            first=None
            for x in ("BTCUSDT","ETHUSDT","SOLUSDT"):
                t=pq.read_table(f"{s}/{x}.parquet"); c=pc.subtract(t["create_time"],300000); t=t.set_column(1,t.schema.field(1),c.cast(t.schema.field(1).type)); put(t.slice(1) if t["create_time"][0].as_py()%86400000 else t,f"{g}/{x}.parquet")
    print(which,len(months),"months")
