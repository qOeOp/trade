"""Second computation of both deciding 4 h books (gross and pairwise turnover) from sums and stored bars, own code; the trial's book() is only compared with."""
import numpy as np, pandas as pd, pyarrow.parquet as pq, os, sys, datetime as dt
from statistics import NormalDist
S,m=sys.argv[1:3]; M=os.path.expanduser('~/.local/share/trade/market'); sys.path.insert(0,S+'/src'); import analyse as A
P=np.load(f'{S}/panel/{m}.npz'); syms=[str(x) for x in P['syms']]; ref=P['4h'].astype(float); nd=ref.shape[1]//96
days=sorted(np.random.default_rng(7).choice(np.arange(8,nd-1),5,replace=False))
aq=[];oq=[];an=[];fl=[]
for s in syms:
    f=np.load(f'{S}/sums/{m}/{s}.npz'); aq.append(f['aq'].sum(2)); oq.append(f['oq'].sum(1)); an.append(f['an'].sum((1,2))); fl.append(f['fills'].sum(1))
aq,oq,an,fl=(np.stack(x,1).astype(float) for x in (aq,oq,an,fl)); Dq=aq.sum(2).reshape(nd,288,-1).sum(1); Do=oq.reshape(nd,288,len(syms),-1).sum(1)
def edge(d):  # per contract, bin from which orders are 'large' on day d
    out=[]
    for n in range(len(syms)):
        h=Do[max(d-7,0):d,n].sum(0); tot=h.sum(); best=min(range(len(h)),key=lambda b:(abs((h[b:].sum()/tot if tot else 0)-.5),b)); out.append(best)
    return out
E={}
def large(d,a,b):  # large order notional in 5-minute windows a..b, all in day d
    e=E.setdefault(d,edge(d)); return np.array([oq[a:b,n,e[n]:].sum() for n in range(len(syms))])
t=pq.read_table(f'{M}/bar/{m}.parquet',columns=['symbol','ts_open','open','close'],filters=[('price_type','=','LAST'),('symbol','in',syms)]).to_pandas()
op,cl=(t.pivot(index='ts_open',columns='symbol',values=c)[syms].to_numpy(float) for c in('open','close'))
def z(v): r=pd.Series(v).rank(); return np.array([NormalDist().inv_cdf((x-.5)/len(v)) for x in r])
def resid(k):
    d=k//96; e=(k+1)*3; b=(k+1)*15; w=slice(e-48,e); pv=slice(e-96,e-48); L=slice((d-7)*288,d*288)
    live=(Dq[d-7:d]>0).sum(0); q7=aq[L].sum((0,2))
    with np.errstate(all='ignore'):
        sc=2016*live/7; Q,N7,C7=q7/sc,an[L].sum(0)/sc,fl[L].sum(0)/sc; qv=aq[w].sum((0,2)); c=fl[w].sum(0); ret=np.log(cl[b-1]/op[b-240])
        X=np.stack([aq[w][:,:,0].sum(0)/qv,ret,abs(ret),np.log(qv/48/Q),np.log(c/48/C7),np.log(qv/c/(Q/C7)),np.log(Q),np.log(op[b-240]/op[b-480]),aq[pv][:,:,0].sum(0)/aq[pv].sum((0,2))])
        cut=d*288; big=(large(d-1,e-48,cut) if e-48<cut else 0)+large(d,max(e-48,cut),e)
        sh=big/qv-sum(large(x,x*288,(x+1)*288) for x in range(d-7,d))/q7; na=np.log(an[w].sum(0)/48/N7)
    ok=np.isfinite(X).all(0)&np.isfinite(sh)&np.isfinite(na)&(live>=3); XX=np.column_stack([np.ones(ok.sum())]+[z(x[ok]) for x in X]); o={}
    for nm,y in(('big_share',sh),('n_agg',na)):
        v=np.full(len(syms),np.nan); yy=z(y[ok]); v[ok]=yy-XX@np.linalg.lstsq(XX,yy,rcond=None)[0]; o[nm]=v
    return o
def wt(v):
    w=np.zeros(len(v)); i=np.where(np.isfinite(v))[0]; i=i[np.argsort(v[i],kind='stable')]; h=len(i)//10; w[i[-h:]]=1/h; w[i[:h]]=-1/h; return w
res=[]
for d in days:
  for q in(5,50,85):
    k=d*96+q; b=(k+1)*15; r=np.nan_to_num(op[b+241]/op[b+1]-1); a,p=resid(k),resid(k-16)
    Zs=np.stack([A.nscore(x[[k-16,k]]) for x in ref])
    for nm in a:
        i=A.S6.index(nm); s,_=A.residual(Zs[i],Zs[6:]); w=wt(a[nm]); T=A.weights(s)
        res.append((nm,(w@r)*1e4,(T[1]@r)*1e4,abs(w-wt(p[nm])).sum(),abs(T[1]-T[0]).sum()))
x=pd.DataFrame(res,columns=['sig','own','trial','turn_own','turn_trial']); x['d']=abs(x.own-x.trial); x['dt']=abs(x.turn_own-x.turn_trial); print(m,x.groupby('sig')[['own','trial','d','turn_own','turn_trial','dt']].agg('mean').round(4).to_string(),'max diff',x.d.max(),x.dt.max())
