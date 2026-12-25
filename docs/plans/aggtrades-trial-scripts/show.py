import json,numpy as np
S='/private/tmp/claude-501/s/720358549878/scratchpad/out/'
r=json.load(open(S+'result-null-3.json')); f=[x for x in r['rows'] if x['p_family'] is not None]; print('null3',np.mean([abs(x['t'])>1.96 for x in f]),min(x['p_family'] for x in f))
r=json.load(open(S+'result-real.json')); print('days',r['days']); print('R2 across', {k:[round(z,3) for z in v] for k,v in r['r2'].items()}); print('R2 time',r['r2_time'])
for x in r['rows']: print(f"{x['sig']:11s}{x['win']:>4s}{x['hor']:>4s} IC {x['ic']:+.4f} t {x['t']:+6.1f} p {x['p_family'] if x['p_family'] is not None else '':<7} mon {' '.join(f'{a:+.4f}' for a in x['ic_months'])} gross {x['gross']:6.2f} turn {x['turnover']:.2f} be {x['be']:+.2f} [{x['be_lo']:+.2f},{x['be_hi']:+.2f}]")
for c in r['combined']: print({k:(round(v,4) if isinstance(v,float) else v) for k,v in c.items()})
