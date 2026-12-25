"""A second, plain computation of the 4 h / 4 h book of n_agg and the 5 min / 15 min IC of top1_agg, from sums and stored bars, no code shared with analyse.py."""
import numpy as np, pyarrow.parquet as pq, os, json, sys
S=sys.argv[1]; M=os.path.expanduser('~/.local/share/trade/market'); m='2026-07'; lo=1782864000000
P=np.load(f'{S}/panel/{m}.npz'); syms=list(P['syms']); N=len(syms); rng=np.random.default_rng(5); days=sorted(rng.choice(np.arange(7,30),6,replace=False))
import analyse as A
F=[np.load(f'{S}/sums/{m}/{s}.npz') for s in syms]
an=np.stack([f['an'].sum((1,2)) for f in F],1).astype(float); aq=np.stack([f['aq'].sum(2) for f in F],1).astype(float); fl=np.stack([f['fills'].sum(1) for f in F],1).astype(float)
t=pq.read_table(f'{M}/bar/{m}.parquet',columns=['symbol','ts_open','open','close'],filters=[('price_type','=','LAST'),('symbol','in',syms)]).to_pandas()
op=t.pivot(index='ts_open',columns='symbol',values='open')[syms].to_numpy(float); cl=t.pivot(index='ts_open',columns='symbol',values='close')[syms].to_numpy(float)
def z(v):
    from statistics import NormalDist
    import pandas as pd; r=pd.Series(v).rank(); return np.array([NormalDist().inv_cdf((x-.5)/len(v)) for x in r])
ref=P['4h'].astype(float); worst=0; g=[]; g2=[]
for d in days:
    for q in (3,40,77):
        k=d*96+q; e=(k+1)*3; b=(k+1)*15   # e: 5-minute windows closed, b: minute of the close
        w=slice(e-48,e); pv=slice(e-96,e-48); day=slice((d-7)*288,d*288)
        qv=aq[w].sum((0,2)); n=an[w].sum(0); c=fl[w].sum(0); Q=aq[day].sum((0,2))/2016; live=np.array([(aq[(d-7+i)*288:(d-6+i)*288].sum((0,2))>0) for i in range(7)]).sum(0)
        with np.errstate(all='ignore'):
            f=7/live; Q=Q*f; nn=an[day].sum(0)/2016*f; cc=fl[day].sum(0)/2016*f; ret=np.log(cl[b-1]/op[b-240])
            X=np.stack([aq[w][:,:,0].sum(0)/qv,ret,abs(ret),np.log(qv/48/Q),np.log(c/48/cc),np.log(qv/c/(Q/cc)),np.log(Q),np.log(op[b-240]/op[b-480]),aq[pv][:,:,0].sum(0)/aq[pv].sum((0,2))])
            y=np.log(n/48/nn); r=op[b+241]/op[b+1]-1
        ok=np.isfinite(X).all(0)&np.isfinite(y)&(live>=3)&np.isfinite(ref[:,k]).all(0)
        y=z(y[ok]); X=np.stack([np.ones(ok.sum())]+[z(x[ok]) for x in X]); e_=y-X.T@np.linalg.lstsq(X.T,y,rcond=None)[0]
        o=np.argsort(e_); h=len(o)//10; g.append(r[ok][o[-h:]].mean()-r[ok][o[:h]].mean())
        Z=np.stack([A.nscore(x[k:k+1]) for x in ref]); s,_=A.residual(Z[5],Z[6:]); g2.append(float(A.book(np.repeat(s,17,0),np.repeat(P['R'][2][k:k+1].astype(float),17,0),240)[0][16]))
g,g2=np.array(g)*1e4,np.array(g2)*1e4; print('books compared',len(g),'plain mean bp',g.mean(),'trial code',g2.mean(),'largest difference bp',abs(g-g2).max())
