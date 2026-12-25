R=/tmp/repro-7-20261225; C=$R/out/market-cur.json
e(){ h=$1; t=$2; shift 2; for k in "$@"; do (cd $R/hosts/$h && .venv/bin/python $R/scripts/exp.py $t $C $k 2>&1 | grep -v Warning >> $R/out/b.log); done; }
e current cur 3da233c3 0c2b20bb 1aa0b5b5
e 5925518cc own 0c2b20bb
e bac701ec0 own 3da233c3
e current cur f403f3b0 7e13c0f7 14f6ea6f
e 5925518cc own f403f3b0 43097fe4 013f427c
e bac701ec0 own 7e13c0f7 939e402e 48b4c924
e current cur 43097fe4 939e402e
