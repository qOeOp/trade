"""Stream monthly aggTrades archives to 5-minute sums by side and half-octave size; the zip is deleted at once.
stream.py ROOT WORKER WORKERS MONTH[,MONTH] [SYMBOL,...]"""
import sys, os, io, time, zipfile, hashlib, urllib.request, urllib.error, urllib.parse, threading, queue, datetime as dt
import numpy as np, pyarrow as pa, pyarrow.csv as pc, pyarrow.parquet as pq
pa.set_cpu_count(1); pa.set_io_thread_count(1)
ROOT, W, N, MONTHS = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4].split(',')
ONLY = sys.argv[5].split(',') if len(sys.argv) > 5 else None
MARKET = os.path.expanduser('~/.local/share/trade/market')
RATE, BINS, STEP = 1.5e6, 48, 300_000
JST = dt.timezone(dt.timedelta(hours=9))
COLS = ['agg_trade_id', 'price', 'quantity', 'first_trade_id', 'last_trade_id', 'transact_time', 'is_buyer_maker']

def quiet():
    while True:
        n = dt.datetime.now(JST); m = n.hour*60+n.minute
        if (n.day == 25 and 19*60+33 <= m < 19*60+56) or (n.day == 26 and 7*60+28 <= m < 8*60+31): time.sleep(20)
        else: return

LOCK, CLOCK = threading.Lock(), [0.0]
def pay(n):
    with LOCK:
        CLOCK[0] = max(CLOCK[0], time.time())+n/RATE; due = CLOCK[0]
    time.sleep(max(0, due-time.time()))

def text(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'curl/8'}), timeout=60) as r: return r.read()

def resume(url, path):
    """The rest of the archive after what `path` holds; its sha256."""
    have = os.path.getsize(path) if os.path.exists(path) else 0
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'curl/8', 'Range': f'bytes={have}-'}), timeout=60) as r:
            if r.status != 206: have = 0
            want = have+int(r.headers['content-length'])
            with open(path, 'ab' if have else 'wb') as f:
                while b := r.read(1 << 18): f.write(b); pay(len(b))
        if os.path.getsize(path) != want: raise OSError('short read')
    except urllib.error.HTTPError as e:
        if e.code != 416: raise  # 416: nothing is left to read
    with open(path, 'rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest()

def say(*a): print(time.strftime('%m-%d %H:%M:%S'), *a, flush=True)

def fetch(jobs, out):
    while True:
        with LOCK:
            if not jobs: break
            m, s = jobs.pop(0)
        n = urllib.parse.quote(s); base = f'https://data.binance.vision/data/futures/um/monthly/aggTrades/{n}/{n}-aggTrades-{m}.zip'
        path, k, bad = f'{ROOT}/zips/{s}-{m}.zip', 0, 0
        while True:  # an outage or a sleeping laptop only delays: wait and go on from the byte reached
            try:
                want = text(base+'.CHECKSUM').split()[0].decode()
                if resume(base, path) == want: out.put((m, s, path)); break
                os.remove(path); bad += 1; say('checksum', s, m)
                if bad == 3: out.put((m, s, 'FAILED')); break
            except Exception as e:
                if isinstance(e, urllib.error.HTTPError) and e.code == 404: out.put((m, s, None)); break
                say('retry', s, m, e); time.sleep(min(120, 5*2**k)); k = min(k+1, 5)
    out.put(None)

def summarise(path, month):
    y, mo = map(int, month.split('-'))
    lo = int(dt.datetime(y, mo, 1, tzinfo=dt.timezone.utc).timestamp()*1000)
    hi = int(dt.datetime(y+mo//12, mo%12+1, 1, tzinfo=dt.timezone.utc).timestamp()*1000)
    T = (hi-lo)//STEP
    o = {k: np.zeros((T, 2, BINS)) for k in ('aq', 'an', 'oq', 'on')}
    o['base'] = np.zeros((T, 2), np.int64); o['fills'] = np.zeros((T, 2), np.int64)
    stats = dict(rows=0, back=0, idgap=0, outside=0); lastt = lastid = None
    def fold(t, p, q, side, fills):
        i = (t-lo)//STEP; ok = (i >= 0) & (i < T); stats['outside'] += int((~ok).sum())
        if not ok.all(): t, p, q, side, fills, i = (x[ok] for x in (t, p, q, side, fills, i))
        if not len(t): return
        cell = i*2+side; a, b = int(cell.min()), int(cell.max())+1
        qi = np.rint(q*1e8).astype(np.int64); v = p*q
        for name, val in (('base', qi), ('fills', fills)):
            # int sums exactly: order by cell and difference the running sum
            od = np.argsort(cell, kind='stable'); c = np.concatenate([[0], np.cumsum(val[od])])
            e = np.searchsorted(cell[od], np.arange(a, b+1)); o[name].reshape(-1)[a:b] += c[e[1:]]-c[e[:-1]]
        def hist(cell, v, qk, nk):
            z = np.clip(np.floor(2*np.log2(np.maximum(v, 1))), 0, BINS-1).astype(np.int64)
            k = (cell-a)*BINS+z; L = (b-a)*BINS
            o[qk].reshape(-1)[a*BINS:b*BINS] += np.bincount(k, v, L); o[nk].reshape(-1)[a*BINS:b*BINS] += np.bincount(k, minlength=L)
        hist(cell, v, 'aq', 'an')
        new = np.concatenate([[True], (t[1:] != t[:-1]) | (side[1:] != side[:-1])]); s = np.flatnonzero(new)
        hist(cell[s], np.add.reduceat(v, s), 'oq', 'on')
    with zipfile.ZipFile(path) as z:
        assert len(z.namelist()) == 1
        head = z.open(z.namelist()[0]).readline().startswith(b'agg_trade_id')
        with z.open(z.namelist()[0]) as f:
            r = pc.open_csv(f, read_options=pc.ReadOptions(use_threads=False, block_size=1 << 24, column_names=COLS, skip_rows=int(head)),
                convert_options=pc.ConvertOptions(column_types=dict(zip(COLS, [pa.int64(), pa.float64(), pa.float64(), pa.int64(), pa.int64(), pa.int64(), pa.bool_()]))))
            rest = None
            for b in r:
                d = {n: b.column(n).to_numpy(zero_copy_only=False) for n in COLS}; ids, t = d['agg_trade_id'], d['transact_time']
                stats['rows'] += len(t)
                stats['idgap'] += int((np.diff(ids) != 1).sum()) + int(lastid is not None and ids[0] != lastid+1)
                stats['back'] += int((np.diff(t) < 0).sum()) + int(lastt is not None and t[0] < lastt); lastid, lastt = ids[-1], t[-1]
                x = [t, d['price'], d['quantity'], d['is_buyer_maker'].astype(np.int64), d['last_trade_id']-d['first_trade_id']+1]
                if rest is not None: x = [np.concatenate([a_, b_]) for a_, b_ in zip(rest, x)]
                w = np.flatnonzero(x[0] != x[0][-1]); cut = w[-1]+1 if len(w) else 0
                rest = [c[cut:] for c in x]
                if cut: fold(*[c[:cut] for c in x])
            if rest is not None: fold(*rest)
    return o, stats

jobs = []
for m in MONTHS:
    mem = sorted(r['symbol'] for r in pq.read_table(f'{MARKET}/universe_month/{m}.parquet').to_pylist())
    for i, s in enumerate(mem):
        if (ONLY is None and i % N == W or ONLY and s in ONLY) and not os.path.exists(f'{ROOT}/sums/{m}/{s}.npz'): jobs.append((m, s))
CONN = 1
q = queue.Queue(2)
for _ in range(CONN): threading.Thread(target=fetch, args=(jobs, q), daemon=True).start()
t0, left = time.time(), CONN
while left:
    j = q.get()
    if j is None: left -= 1; continue
    m, s, path = j
    if path in (None, 'FAILED'): print('NOFILE' if path is None else 'FAILED', m, s, flush=True); continue
    size = os.path.getsize(path); c = time.process_time()
    try: o, st = summarise(path, m)
    finally: os.remove(path)
    os.makedirs(f'{ROOT}/sums/{m}', exist_ok=True); tmp = f'{ROOT}/sums/{m}/.{s}.tmp.npz'
    np.savez_compressed(tmp, base=o['base'], fills=o['fills'], **{k: o[k].astype(np.float32) for k in ('aq', 'an', 'oq', 'on')}, stats=np.array([st['rows'], st['idgap'], st['back'], st['outside']]))
    os.rename(tmp, f'{ROOT}/sums/{m}/{s}.npz')
    print(m, s, f'{size/1e6:.1f}MB', f'cpu {time.process_time()-c:.1f}s', f't {time.time()-t0:.0f}', st, flush=True)
print('DONE', flush=True)
