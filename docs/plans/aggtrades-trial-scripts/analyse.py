"""analyse.py ROOT panel MONTH | run [null SEED | leak]"""
import sys, os, glob, json, datetime as dt, numpy as np, pandas as pd
from math import erfc, sqrt
Q, DAY = 3, 96
S6 = ['big_agg', 'big_ord', 'top1_agg', 'ord_imb', 'big_share', 'n_agg']; WIN = {'5m': 1, '15m': 3, '4h': 48}; HOR = {'15m': 15, '1h': 60, '4h': 240}
CTRL = ['tb', 'ret', 'absret', 'qv', 'cnt', 'size', 'liq', 'ret_prev', 'tb_prev']
MONTHS = ['2026-03', '2026-07', '2026-11']; FEE = 2.0

def nscore(x):  # rows are times; ranks across columns to normal scores
    from statistics import NormalDist
    r = pd.DataFrame(x).rank(axis=1).to_numpy(); n = np.isfinite(x).sum(1, keepdims=True)
    grid = np.array([NormalDist().inv_cdf(i/4000) for i in range(1, 4000)])
    return np.interp((r-.5)/np.maximum(n, 1), np.arange(1, 4000)/4000, grid, left=grid[0], right=grid[-1])*np.where(np.isfinite(r), 1, np.nan)

def roll(x, w):  # x [T5, N]: sum of the w windows ending at each index
    c = np.vstack([np.zeros((1, x.shape[1])), np.cumsum(x, 0)]); out = np.full(x.shape, np.nan); out[w-1:] = c[w:]-c[:-w]; return out

def signals(F, Tr, op, cl):
    """F [T5,N,12], Tr [day,N,4], op/cl [T1,N] minute opens and closes. Values at quarter-hour closes: row k is known at (k+1)*15 min."""
    T5, N = F.shape[:2]; end = np.arange(2, T5, 3); out = {}
    tr = np.repeat(Tr, 288, 0)[end]
    for w, k in WIN.items():
        s = [roll(F[:, :, j], k)[end] for j in range(12)]; q = s[0]+s[1]
        prev = lambda x, a: np.where((end-a >= 0)[:, None], x[np.maximum(end-a, 0)], np.nan)
        pb, pa = (prev(roll(F[:, :, j], 48), k) for j in (0, 1))
        with np.errstate(all='ignore'):
            m1 = (end+1)*5; at = lambda a: np.where((m1-a >= 0)[:, None], op[np.maximum(m1-a, 0)], np.nan)
            ret = np.log(cl[m1-1]/at(5*k)); rp = np.log(at(5*k)/at(5*k+240))
            q = np.where(q > 0, q, np.nan)
            d = dict(big_agg=(s[2]-s[3])/q, big_ord=(s[4]-s[5])/q, top1_agg=(s[6]-s[7])/q, ord_imb=(s[8]-s[9])/(s[8]+s[9]),
                     big_share=(s[4]+s[5])/q-tr[:, :, 3]/tr[:, :, 0], n_agg=np.log(s[10]/(k*tr[:, :, 1])),
                     tb=s[0]/q, ret=ret, absret=np.abs(ret), qv=np.log(q/(k*tr[:, :, 0])), cnt=np.log(s[11]/(k*tr[:, :, 2])),
                     size=np.log(q/s[11]/(tr[:, :, 0]/tr[:, :, 2])), liq=np.log(tr[:, :, 0]), ret_prev=rp, tb_prev=pb/(pb+pa))
        X = np.stack([d[n] for n in S6+CTRL]); X[~np.isfinite(X)] = np.nan; out[w] = X
    return out

def returns(op, T5):
    m1 = (np.arange(2, T5, 3)+1)*5; out = []
    for h in HOR.values():
        r = np.full((len(m1), op.shape[1]), np.nan); ok = m1+1+h < len(op)
        with np.errstate(all='ignore'): r[ok] = op[m1[ok]+1+h]/op[m1[ok]+1]-1
        out.append(r)
    return np.stack(out)

def residual(Y, X):  # Y [T,N] on X [K,T,N] with intercept, per time; NaN where any is missing; gives residual and R2
    ok = np.isfinite(Y) & np.isfinite(X).all(0); Z = np.concatenate([np.ones((1,)+Y.shape), X]); Z = np.where(ok, Z, 0); y = np.where(ok, Y, 0)
    G = np.einsum('atn,btn->tab', Z, Z)+1e-8*np.eye(len(Z)); b = np.linalg.solve(G, np.einsum('atn,tn->ta', Z, y)[..., None])[..., 0]
    e = np.where(ok, y-np.einsum('ta,atn->tn', b, Z), np.nan); n = ok.sum(1); e[n < 100] = np.nan
    with np.errstate(all='ignore'): return e, 1-np.nansum(e**2, 1)/(np.sum(y**2, 1)-np.sum(y, 1)**2/n)

def corr(a, b):  # per row, on ranks, both present
    ok = np.isfinite(a) & np.isfinite(b); a, b = (pd.DataFrame(np.where(ok, x, np.nan)).rank(axis=1).to_numpy() for x in (a, b)); n = ok.sum(1)
    a, b = (np.where(ok, x-(n[:, None]+1)/2, 0) for x in (a, b))
    with np.errstate(all='ignore'): c = (a*b).sum(1)/np.sqrt((a*a).sum(1)*(b*b).sum(1))
    return np.where(n >= 100, c, np.nan)

def weights(s):
    r = pd.DataFrame(s).rank(axis=1, method='first').to_numpy(); n = np.isfinite(s).sum(1, keepdims=True); k = np.maximum(n//10, 1)
    return np.where(n >= 100, np.where(r > n-k, 1/k, 0)-np.where(r <= k, 1/k, 0), 0)

def book(s, r, h):  # gross and turnover per time of a book rebuilt every h minutes
    w = weights(s); k = h//15; g = (w*np.nan_to_num(r)).sum(1); t = np.full(len(w), np.nan); t[k:] = np.abs(w[k:]-w[:-k]).sum(1)
    bad = np.isfinite(r).sum(1) < 100; g[bad] = np.nan; t[bad] = np.nan; return g, t

def daily(x):  # quarter-hour k closes in day k//96; days 8 on
    x = x.reshape(-1, DAY)[7:]
    with np.errstate(all='ignore'): return np.where(np.isfinite(x).any(1), np.nansum(x, 1)/np.maximum(np.isfinite(x).sum(1), 1), np.nan)

def nw(d, mon):  # Newey-West lag 1 inside each month
    u = d-d.mean(0); v = (u**2).sum(0); same = (mon[1:] == mon[:-1]); v = v+(u[1:]*u[:-1])[same].sum(0); n = len(d)
    return d.mean(0)*n/np.sqrt(np.maximum(v, 1e-30)), np.sqrt(np.maximum(v, 0))/n

def holm(p):
    o = np.argsort(p); a = np.maximum.accumulate(np.asarray(p)[o]*np.arange(len(p), 0, -1)); r = np.empty(len(p)); r[o] = np.minimum(a, 1); return r

def load_panel(R, m):
    p = np.load(f'{R}/panel/{m}.npz'); return p

def build(R, m):
    import pyarrow.parquet as pq, pyarrow.compute as pc
    M = os.path.expanduser('~/.local/share/trade/market'); y, mo = map(int, m.split('-'))
    lo = int(dt.datetime(y, mo, 1, tzinfo=dt.timezone.utc).timestamp()*1000); chk = json.load(open(f'{R}/out/check-{m}.json'))
    syms = [s for s in sorted(chk) if not chk[s]['excluded']]; ix = {s: i for i, s in enumerate(syms)}
    z = [np.load(f'{R}/feat/{m}/{s}.npz') for s in syms]; F = np.stack([a['f'] for a in z], 1); Tr = np.stack([a['t'] for a in z], 1); T1 = len(F)*5
    op, cl = np.full((T1, len(syms)), np.nan, np.float32).astype(float), np.full((T1, len(syms)), np.nan)
    f = pq.ParquetFile(f'{M}/bar/{m}.parquet')
    for b in f.iter_batches(1 << 20, columns=['symbol', 'price_type', 'ts_open', 'open', 'close'], use_threads=False):
        b = b.filter(pc.equal(b['price_type'], 'LAST')); s = b['symbol'].dictionary_encode()
        j = np.array([ix.get(v, -1) for v in s.dictionary.to_pylist()], int)
        if not len(j): continue
        j = j[s.indices.to_numpy()]; k = j >= 0; i = (b['ts_open'].to_numpy()-lo)//60000
        op[i[k], j[k]] = b['open'].to_numpy()[k]; cl[i[k], j[k]] = b['close'].to_numpy()[k]
    os.makedirs(f'{R}/panel', exist_ok=True); sig = signals(F, Tr, op, cl)
    np.savez(f'{R}/panel/{m}.npz', R=returns(op, len(F)), syms=np.array(syms), **{w: x.astype(np.float32) for w, x in sig.items()})
    print(m, 'panel', F.shape, 'missing opens', float(np.isnan(op).mean()))

def timer2(Xc, N):  # per contract over the month: R2 of each summary on the controls, on normal scores in time
    out = []
    for j in range(6):
        Y = nscore(Xc[j].T); X = np.stack([nscore(c.T) for c in Xc[6:]]); e, r = residual(Y, X); out.append(r)
    return np.array(out)

def evaluate(panels, null=None, leak=False):
    """panels {month: npz-like}. Returns everything the report quotes."""
    rng = np.random.default_rng(null); D, G, U, R2, T2, comb, days, mon = {}, {}, {}, {}, {}, {}, [], []
    keep = {}
    for mi, (m, p) in enumerate(panels.items()):
        ret = p['R'].astype(float); T, N = ret.shape[1:]; nd = T//DAY-7; mon += [mi]*nd; sh = rng.integers(3, 11, N)*DAY
        for w in WIN:
            X = p[w].astype(float); ok = np.isfinite(X).all(0); X = np.where(ok, X, np.nan)
            T2.setdefault(w, []).append(timer2(X[:, 7*DAY:], N)); Z = np.stack([nscore(x) for x in X])
            sg = {}
            for j, s in enumerate(S6):
                e, r2 = residual(Z[j], Z[6:]); sg[s] = e; R2.setdefault((s, w), []).append(np.nanmean(r2[7*DAY:]))
            sg['K tb raw'] = np.where(ok, Z[6], np.nan); sg['K tb resid'] = residual(Z[6], Z[7:])[0]
            if leak: sg['big_agg'] = nscore(ret[1])+rng.normal(size=ret[1].shape)*20
            if null is not None:
                for s in sg:
                    v = sg[s].copy(); a = v[7*DAY:]; L = len(a)
                    for n in range(N): a[:, n] = np.roll(a[:, n], sh[n])
                    sg[s] = v
                Z = Z.copy()
            for hi, (h, mins) in enumerate(HOR.items()):
                for s in sg:
                    g, t = book(sg[s], ret[hi], mins); key = (s, w, h)
                    D.setdefault(key, []).append(daily(corr(sg[s], ret[hi]))); G.setdefault(key, []).append(daily(g)*1e4); U.setdefault(key, []).append(daily(t))
            if w != '5m': keep[(m, w)] = Z
    mon = np.array(mon); cat = lambda d: {k: np.concatenate(v) for k, v in d.items()}; D, G, U = cat(D), cat(G), cat(U)
    keys = list(D); fam = [k for k in keys if k[0][0] != 'K']; ic = np.column_stack([D[k] for k in keys]); g = np.column_stack([G[k] for k in keys]); u = np.column_stack([U[k] for k in keys])
    good = np.isfinite(ic).all(1) & np.isfinite(g).all(1) & np.isfinite(u).all(1); ic, g, u, mn = ic[good], g[good], u[good], mon[good]; n = len(ic)
    t, se = nw(ic, mn); W = np.random.default_rng(1).multinomial(n, np.ones(n)/n, 10000).astype(float)
    f = [keys.index(k) for k in fam]; c = ic[:, f]-ic[:, f].mean(0); mu = W@c/n; sd = np.sqrt(np.maximum(W@(c*c)/n-mu**2, 1e-30)/n); mx = np.abs(mu/sd).max(1)
    be = (W@g)/(W@u); sgn = np.sign(ic.mean(0)); be = be*sgn; lo, hi = np.percentile(be, [2.5, 97.5], 0); rows = []
    for i, k in enumerate(keys):
        ms = [float(ic[mn == q, i].mean()) for q in range(len(panels))]
        rows.append(dict(sig=k[0], win=k[1], hor=k[2], ic=float(ic[:, i].mean()), se=float(se[i]), t=float(t[i]), p_family=float((mx >= abs(t[i])).mean()) if k in fam else None, ic_months=ms,
            gross=float(g[:, i].mean()*sgn[i]), turnover=float(u[:, i].mean()), be=float(g[:, i].sum()/u[:, i].sum()*sgn[i]), be_lo=float(lo[i]), be_hi=float(hi[i])))
    out = dict(days=n, rows=rows, r2={f'{s} {w}': v for (s, w), v in R2.items()}, r2_time={w: {s: float(np.nanmedian(np.concatenate([a[j] for a in v]))) for j, s in enumerate(S6)} for w, v in T2.items()})
    out['daily'] = {k[0]: dict(g=g[:, i].tolist(), u=u[:, i].tolist(), mon=mn.tolist()) for i, k in enumerate(keys) if k[0] in ('n_agg', 'big_share') and k[1:] == ('4h', '4h')}
    if null is None and len(panels) == 3:
        ms = list(panels); cr = []
        for hi, (h, mins) in enumerate(HOR.items()):
            w = '4h' if h == '4h' else '15m'; XY = {}; dd = {a: [] for a in ('ic0', 'ic1', 'g0', 'g1', 'u0', 'u1')}; mm = []
            for m in ms:
                r = panels[m]['R'][hi].astype(float); Z = keep[(m, w)]; ok = np.isfinite(Z).all(0) & np.isfinite(r); y = nscore(np.where(ok, r, np.nan)); ev = ok.copy(); ev[:7*DAY] = False
                A = Z[:, ev]; b = y[ev]; XY[m] = (A@A.T, A@b, A.shape[1])
            for q in (1, 2):
                tr = ms[:q]; XX = sum(XY[m][0] for m in tr); Xy = sum(XY[m][1] for m in tr); nn = sum(XY[m][2] for m in tr); Z = keep[(ms[q], w)]; r = panels[ms[q]]['R'][hi].astype(float)
                for v, idx in ((0, np.arange(6, 15)), (1, np.arange(15))):
                    b = np.linalg.solve(XX[np.ix_(idx, idx)]+nn/100*np.eye(len(idx)), Xy[idx]); s = np.einsum('k,ktn->tn', b, Z[idx])
                    x, tt = book(s, r, mins); dd[f'ic{v}'].append(daily(corr(s, r))); dd[f'g{v}'].append(daily(x)*1e4); dd[f'u{v}'].append(daily(tt))
                mm += [q]*(T_ := len(dd['ic0'][-1]))
            d = {k: np.concatenate(v) for k, v in dd.items()}; ok = np.all([np.isfinite(v) for v in d.values()], 0); d = {k: v[ok] for k, v in d.items()}; mm = np.array(mm)[ok]; n2 = len(mm)
            net0, net1 = d['g0']-FEE*d['u0'], d['g1']-FEE*d['u1']; tt, _ = nw((net1-net0)[:, None], mm); ti, _ = nw((d['ic1']-d['ic0'])[:, None], mm)
            W2 = np.random.default_rng(2).multinomial(n2, np.ones(n2)/n2, 10000).astype(float); bb = (W2@(d['g1']-d['g0']))/(W2@d['u1'])
            cr.append(dict(hor=h, win=w, days=n2, ic0=float(d['ic0'].mean()), ic1=float(d['ic1'].mean()), t_ic_diff=float(ti[0]), g0=float(d['g0'].mean()), g1=float(d['g1'].mean()), u0=float(d['u0'].mean()), u1=float(d['u1'].mean()),
                be0=float(d['g0'].sum()/d['u0'].sum()), be1=float(d['g1'].sum()/d['u1'].sum()), net0=float(net0.mean()), net1=float(net1.mean()), t_net_diff=float(tt[0]), p=erfc(abs(tt[0])/sqrt(2)),
                added=float((d['g1']-d['g0']).sum()/d['u1'].sum()), added_lo=float(np.percentile(bb, 2.5)), added_hi=float(np.percentile(bb, 97.5))))
        for c, p in zip(cr, holm([c['p'] for c in cr])): c['p_holm'] = float(p)
        out['combined'] = cr
    return out

if __name__ == '__main__':
    R = sys.argv[1]
    if sys.argv[2] == 'panel': build(R, sys.argv[3])
    else:
        a = sys.argv[3:]
        if a[:1] == ['second']: MONTHS = [f'2026-{x}' for x in ('01', '02', '04', '05', '06', '08', '09', '10')]
        P = {m: dict(np.load(f'{R}/panel/{m}.npz')) for m in MONTHS}
        out = evaluate(P, null=int(a[1])) if a[:1] == ['null'] else evaluate(P, leak=a == ['leak'])
        json.dump(out, open(f'{R}/out/result-{"-".join(a) or "real"}.json', 'w'), indent=1)
