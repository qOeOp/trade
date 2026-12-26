import json, sys, numpy as np, math
sys.path.insert(0, sys.argv[1]+'/src'); from analyse import nw
r = json.load(open(sys.argv[1]+'/out/result-second.json')); r1 = json.load(open(sys.argv[1]+'/out/stage1.json')); print('days', r['days'])
upper = []; gain = False
for s, sign in (('n_agg', 1), ('big_share', -1)):
    d = r['daily'][s]; g, u, m = np.array(d['g'])*sign, np.array(d['u']), np.array(d['mon']); n = len(g); t = nw(g[:, None], m)[0][0]; p = math.erfc(t/math.sqrt(2))/2
    W = np.random.default_rng(1).multinomial(n, np.ones(n)/n, 10000).astype(float); lo, hi = np.percentile((W@g)/(W@u), [2.5, 97.5]); be = g.sum()/u.sum(); mm = [g[m == q].sum()/u[m == q].sum() for q in range(8)]
    ok = be > 2 and p < .025 and sum(x > 0 for x in mm) >= 6; gain |= ok; upper.append(hi)
    print(s, f'break-even {be:+.2f} [{lo:+.2f}, {hi:+.2f}] t {t:.2f} one-sided p {p:.4f} by month', [round(float(x), 2) for x in mm], 'GAIN' if ok else '')
print('VERDICT', 'GAIN' if gain else 'NO GAIN' if max(upper) < 2 else 'INCONCLUSIVE')
a = {(x['sig'], x['win'], x['hor']): x for x in r1['rows']}; f = [x for x in r['rows'] if x['p_family'] is not None]
print('replication: family p<.05', [(x['sig'], x['win'], x['hor'], round(x['ic'], 4), round(a[(x['sig'], x['win'], x['hor'])]['ic'], 4), round(x['be'], 2), f"{sum(np.sign(v) == np.sign(x['ic']) for v in x['ic_months'])}/8") for x in f if x['p_family'] < .05])
print('widest', sorted([(round(max(abs(x['be_lo']), abs(x['be_hi'])), 2), x['sig'], x['win'], x['hor'], round(x['be'], 2)) for x in f])[-6:]); print('largest |be|', max((abs(x['be']), x['sig'], x['win'], x['hor']) for x in f))
print('R2 across', {k: round(float(np.mean(v)), 2) for k, v in r['r2'].items()})
