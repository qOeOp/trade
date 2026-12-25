import numpy as np,pyarrow.parquet as pq,os,glob,collections
S='/private/tmp/claude-501/s/720358549878/scratchpad'; M=os.path.expanduser('~/.local/share/trade/market')
for m in('2026-03','2026-07','2026-11'):
    C=collections.Counter(); pos=[]; rel={}
    for f in glob.glob(f'{S}/sums/{m}/*.npz'):
        s=os.path.basename(f)[:-4]; b=np.load(f)['base'].reshape(-1,3,2).sum((1,2)); T=len(b); lo=pq.read_table(f'{M}/kline/{m}/{s}.parquet',filters=[('interval','=','15m')],columns=['ts_open','volume'])
        t0=1772323200000 if m=='2026-03' else 1782864000000 if m=='2026-07' else 1793491200000
        v=np.zeros(T,np.int64); i=(lo['ts_open'].to_numpy()-t0)//900000; v[i]=lo['volume'].to_numpy()*10000
        d=(b-v).astype(float); c=np.cumsum(b-v); tot=c[-1]
        if tot==0: continue
        # windows whose gap is not undone by a neighbour
        e=d.copy()
        for k in range(T-1):
            if e[k] and np.sign(e[k])!=np.sign(e[k+1]): x=min(abs(e[k]),abs(e[k+1])); q=np.sign(e[k]); e[k]-=q*x; e[k+1]+=q*x
        w=np.flatnonzero(e)
        for k in w: C[int(k)]+=1
        rel[s]=(tot/v.astype(float).sum(), np.abs(d).sum()/v.astype(float).sum(), len(w))
        if tot>1e-4*v.astype(float).sum(): pos.append((s,round(rel[s][0],4),len(i),int(w[0]),int(w[-1]),float(b[w].sum()/1e8),float(v[w].sum()/1e8)))
    r=np.array([x[0] for x in rel.values()]); a=np.array([x[1] for x in rel.values()])
    print(m,'unequal totals',len(rel),'abs rel quantiles',np.quantile(np.abs(r),[.5,.9,.99,1]),'sum|d| >1%',[s for s in rel if rel[s][1]>.01],'windows (day,quarter):count',[((k//96+1),k%96,n) for k,n in C.most_common(6)]); print(pos)
