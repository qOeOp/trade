import json,sys,numpy as np,math
S=sys.argv[1]; sys.path.insert(0,S+'/src'); from analyse import nw
r=json.load(open(S+'/out/result-second.json')); r1=json.load(open(S+'/out/result-real.json')); print(list(r1), list(r))
for s,sg in(('n_agg',1),('big_share',-1)):
    d=r['daily'][s]; g=np.array(d['g'])*sg; u=np.array(d['u']); m=np.array(d['mon']); n=len(g); be=g.sum()/u.sum()
    ends=[]
    for seed in range(1,21):
        W=np.random.default_rng(seed).multinomial(n,np.ones(n)/n,10000).astype(float); ends.append(np.percentile((W@g)/(W@u),[2.5,97.5]))
    e=np.array(ends); print(s,'be',be,'hi over 20 seeds',e[:,1].min(),e[:,1].mean(),e[:,1].max(),'lo',e[:,0].mean())
    t=nw(g[:,None],m)[0][0]; se=be/t; print('  NW se',se,'upper',be+1.96*se,'autocorr1',np.corrcoef(g[1:],g[:-1])[0,1],'turnover/day',u.mean())
for x in r['rows']:
    if x['win']=='4h' and x['hor']=='4h' and x['sig'] in('n_agg','big_share'): print(x)
f=[x for x in r['rows'] if x['p_family'] is not None]; print(len(f), 'intervals past 2:',[(x['sig'],x['win'],x['hor']) for x in f if max(abs(x['be_lo']),abs(x['be_hi']))>=2])
print('refs',[(x['sig'],x['win'],x['hor'],round(x['ic'],4),round(x['be'],2)) for x in r['rows'] if x['p_family'] is None])
print({k:(round(x['ic'],4),round(x['t'],1),round(x['be'],2),round(x['be_lo'],2),round(x['be_hi'],2)) if 't' in x else x for x in f if x['p_family']<.05 for k in [(x['sig'],x['win'],x['hor'])]})
