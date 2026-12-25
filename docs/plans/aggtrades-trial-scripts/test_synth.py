import sys, numpy as np, time; sys.path[:0] = [sys.argv[1]+'/src']
import analyse as A, prep
rng = np.random.default_rng(0); N, days = 130, 12; T5 = days*288
# no-look-ahead: change everything after a cut, features and signals at or before the cut must not move
def raw(seed):
    r = np.random.default_rng(seed); q = r.lognormal(3, 1.5, (T5, 2, 48))*(r.random((T5, 2, 48)) < .3); n = np.ceil(q/50); return q, n, q*.9, n, np.ceil(n.sum(2)*1.5)
x = raw(1); cut = 9*288+100; y = [a.copy() for a in x]; z = raw(2)
for a, b in zip(y, z): a[cut:] = b[cut:]*3
(f, t), (f2, t2) = prep.features(*x), prep.features(*y); d = cut//288
assert np.array_equal(f[:cut], f2[:cut]) and np.array_equal(t[:d+1], t2[:d+1], equal_nan=True) and not np.array_equal(f[cut:], f2[cut:])
def panel(seed, edge=0):
    r = np.random.default_rng(seed); F = np.stack([prep.features(*raw(int(r.integers(1e9))))[0] for _ in range(4)], 1)[:, r.integers(0, 4, N)]*r.lognormal(0, .3, (T5, N, 1)); F[:, :, :8] *= r.lognormal(0, .3, (T5, N, 8))
    Tr = np.ones((days, N, 4))*F[:, :, [0, 10, 11, 4]].mean(0)*[2, 1, 1, 2]; Tr[:3] = np.nan; mk = r.normal(0, 5e-4, (T5*5, 1)); lr = r.normal(0, 1e-3, (T5*5, N))+mk
    if edge:  # a true effect of the large net share, next hour
        s = np.nan_to_num((F[:, :, 2]-F[:, :, 3])/(F[:, :, 0]+F[:, :, 1])); lr += np.vstack([np.zeros((6, N)), np.repeat(s, 5, 0)[:-6]])*edge
    c = np.exp(np.cumsum(lr, 0)); o = np.vstack([np.ones((1, N)), c[:-1]]); sig = A.signals(F, Tr, o, c); return F, Tr, o, c, dict(R=A.returns(o, T5), **sig)
F, Tr, o, c, p = panel(3); F2, c2, o2 = F.copy(), c.copy(), o.copy(); k = 9*288+3*20; F2[k:] *= 7; c2[k*5:] *= 1.5; o2[k*5+1:] *= 1.5
s1, s2 = A.signals(F, Tr, o, c), A.signals(F2, Tr, o2, c2)
for w in A.WIN: assert np.array_equal(s1[w][:, :k//3], s2[w][:, :k//3], equal_nan=True) and not np.array_equal(s1[w][:, k//3], s2[w][:, k//3], equal_nan=True), w
q = 1000; assert np.allclose(p['R'][1][q], o[(q+1)*15+61]/o[(q+1)*15+1]-1)   # entry one minute after the close
t0 = time.time()
for e in (0, 2e-4):
    r = A.evaluate({m: panel(10+i, e)[4] for i, m in enumerate(A.MONTHS)}); f = [x for x in r['rows'] if x['p_family'] is not None]; b = max(f, key=lambda x: abs(x['t']))
    print('edge', e, 'days', r['days'], 'share |t|>1.96', np.mean([abs(x['t']) > 1.96 for x in f]), 'best', {k: b[k] for k in ('sig', 'win', 'hor', 'ic', 't', 'p_family', 'be')}); print('  combined', [(c['hor'], round(c['ic0'], 4), round(c['ic1'], 4), round(c['t_net_diff'], 1)) for c in r['combined']])
print('seconds', time.time()-t0)
