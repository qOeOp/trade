"""prep.py ROOT MONTH: per contract the 5-minute columns the trial reads, cached in ROOT/feat (only new contracts are computed)."""
import sys, os, glob, numpy as np
D = 288
def trail(x):  # per day: sum over the 7 days before, and how many of them traded
    c = np.concatenate([np.zeros((1,)+x.shape[1:]), np.cumsum(x, 0)]); d = np.arange(len(x)); lo = np.maximum(d-7, 0)
    return c[d]-c[lo]
def edges(h, share, log):  # h [day, bin]: first bin of "large" from the trailing days, the edge whose share above is nearest
    up = np.cumsum(h[:, ::-1], 1)[:, ::-1]/np.maximum(h.sum(1, keepdims=True), 1e-9)
    d = np.abs(np.log(np.maximum(up, 1e-12)/share)) if log else np.abs(up-share)
    return d.argmin(1)
def features(aq, an, oq, on, fills):
    T = len(aq); days = T//D; aq, an, oq, on = (x.astype(np.float64) for x in (aq, an, oq, on))
    day = lambda x: x.reshape(days, D, *x.shape[1:]).sum(1)
    live = (day(aq).sum((1, 2)) > 0).astype(float); seen = trail(live)
    def big(q, e):
        m = np.arange(q.shape[2])[None] >= e[:, None]
        return np.einsum('dtsb,db->dts', q.reshape(days, D, 2, -1), m.astype(float)).reshape(T, 2)
    va, vo = trail(day(aq).sum(1)), trail(day(oq).sum(1)); na = trail(day(an).sum(1))
    A, B, C = big(aq, edges(va, .5, False)), big(oq, edges(vo, .5, False)), big(aq, edges(na, .01, True))
    q, n, c = aq.sum(2), an.sum((1, 2)), fills.sum(1).astype(float); o = on.sum(2)
    per = lambda x: np.where(seen >= 3, trail(day(x))/np.maximum(seen, 1)/D, np.nan)
    f = np.column_stack([q[:, 0], q[:, 1], A[:, 0], A[:, 1], B[:, 0], B[:, 1], C[:, 0], C[:, 1], o[:, 0], o[:, 1], n, c])
    t = np.column_stack([per(q.sum(1)), per(n), per(c), per(B.sum(1))])  # per 5-minute window, for each day
    return f, t
if __name__ == '__main__':
    R, m = sys.argv[1:3]; os.makedirs(f'{R}/feat/{m}', exist_ok=True)
    for f in sorted(glob.glob(f'{R}/sums/{m}/*.npz')):
        g = f.replace('/sums/', '/feat/')
        if not os.path.exists(g):
            z = np.load(f); a, b = features(*(z[k] for k in ('aq', 'an', 'oq', 'on', 'fills'))); np.savez(g, f=a, t=b)
