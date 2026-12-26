"""check.py ROOT MONTH...: 15-minute sums of aggTrades against stored klines."""
import sys, os, glob, json, datetime as dt, numpy as np, pyarrow.parquet as pq, pyarrow.compute as pc
R = sys.argv[1]; M = os.path.expanduser('~/.local/share/trade/market')
for m in sys.argv[2:]:
    y, mo = map(int, m.split('-')); lo = int(dt.datetime(y, mo, 1, tzinfo=dt.timezone.utc).timestamp()*1000)
    out, tot = {}, np.zeros(5, int)
    for f in sorted(glob.glob(f'{R}/sums/{m}/*.npz')):
        s = os.path.basename(f)[:-4]; z = np.load(f)
        b = z['base'].reshape(-1, 3, 2).sum(1); fl = z['fills'].reshape(-1, 3, 2).sum((1, 2)); T = len(b)
        aq = z['aq'].reshape(T, 3, 2, -1).sum((1, 3)).astype(float)
        def col(d, names):
            t = pq.read_table(f'{M}/{d}/{m}/{s}.parquet', filters=[('interval', '=', '15m')], columns=['ts_open']+names)
            i = (t['ts_open'].to_numpy()-lo)//900000
            r = []
            for n in names:
                a = np.full(T, np.nan) if n == 'taker_buy_quote_volume' else np.full(T, -1, np.int64); a[i] = t[n].cast('float64').to_numpy() if a.dtype == float else t[n].to_numpy(); r.append(a)
            return r
        v, = col('kline', ['volume']); tb, cnt, tq = col('kline_flow', ['taker_buy_volume', 'count', 'taker_buy_quote_volume']); v = np.where(v >= 0, v*10000, v); tb = np.where(tb >= 0, tb*10000, tb)
        has = (v >= 0) & (tb >= 0); none = ~has & (b.sum(1) > 0)
        bad = has & (v != b.sum(1)); bt = has & (tb != b[:, 0]); bc = has & (cnt != fl)
        rq = np.nanmax(np.abs(aq[has, 0]-tq[has])/np.maximum(tq[has], 1)) if has.any() else 0
        tot += [has.sum(), bad.sum(), bt.sum(), bc.sum(), none.sum()]
        out[s] = dict(n=int(has.sum()), vol=int(bad.sum()), taker=int(bt.sum()), count=int(bc.sum()), nokline=int(none.sum()), quote_rel=float(rq),
                      volgap=float((b.sum(1)-v)[bad].astype(float).sum()/max(v[has].astype(float).sum(), 1)), idgap=int(z['stats'][1]),
                      excluded=bool(not has.any() or np.abs(b.sum(1)-v)[has].astype(float).sum() > .01*v[has].astype(float).sum()))
    json.dump(out, open(f'{R}/out/check-{m}.json', 'w'))
    print(m, len(out), dict(zip(['windows', 'vol!=', 'taker!=', 'fills!=', 'trades without kline'], tot.tolist())))
    print('excluded', [(s, x['vol'], x['nokline'], x['volgap']) for s, x in out.items() if x['excluded']])
    w = sorted(out.items(), key=lambda x: -(x[1]['vol']+x[1]['taker']))[:3]
    for s, x in w: print('  ', s, x)
