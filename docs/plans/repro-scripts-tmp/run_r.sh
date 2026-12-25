R=/tmp/repro-7-20261225; B=/tmp/bold-pilot-5160-20261223/hosts
ok(){ pmset -g batt | grep -q "discharging" && return 1; return 0; }
r(){ h=$1; shift; until ok; do sleep 60; done; (cd $h && .venv/bin/python $R/scripts/rr.py "$@" 2>&1 | grep -v Warning | tail -3 >> $R/out/r$S.log); }
S=$1
if [ $S = 1 ]; then
r $B/c6feff87c v0.5 286 old23 A-286; r $B/c6feff87c v0.5 294 old23 A-294; r $R/hosts/986eafad2 v0.4 604 now B-604; r $B/a556e65fa v0.4 350 now B-350; r $B/c6feff87c v0.5 137 now B-137; r $B/c6feff87c v0.5 840 now B-840
r $B/4d56d933b v0.5 1267 sixoi B2-1267; r $R/hosts/986eafad2 v0.4 504 now C-504; r $B/a556e65fa v0.4 198 now C-198; r $B/c6feff87c v0.5 453 now C-453; r $B/3dbbab973 v0.4 851 now B-851
r $R/hosts/bac701ec0 v0.8 810 cur D-810; r $R/hosts/5925518cc main 2322 cur D-2322; r $R/hosts/5925518cc main 2718 cur D-2718
r $B/4d56d933b v0.5 890 now E-890-now BTCUSDT,ETHUSDT,SOLUSDT; r $B/4d56d933b v0.5 890 oi5 E-890-oi5 BTCUSDT,ETHUSDT,SOLUSDT; fi
