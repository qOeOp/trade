import json,sys,numpy as np
S=sys.argv[1]; r=json.load(open(S+'/out/result-second.json'))
for s,sg in(('n_agg',1),('big_share',-1)):
    d=r['daily'][s]; g=np.array(d['g'])*sg; u=np.array(d['u']); m=np.array(d['mon']); first=np.r_[True,m[1:]!=m[:-1]]
    for nm,k in(('all',first|True),('without first read day of month',~first)):
        G,U=g[k],u[k]; n=len(G); W=np.random.default_rng(1).multinomial(n,np.ones(n)/n,10000).astype(float); print(s,nm,n,round(G.sum()/U.sum(),2),np.percentile((W@G)/(W@U),[2.5,97.5]).round(2))
