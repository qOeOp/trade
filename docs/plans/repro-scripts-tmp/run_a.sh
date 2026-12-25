R=/tmp/repro-7-20261225; B=/tmp/bold-pilot-5160-20261223/hosts; M=$R/out/market-now.json
e(){ h=$1; t=$2; shift 2; (cd $h && .venv/bin/python $R/scripts/exp.py $t $M "$@" 2>&1 | grep -v Warning); }
if [ $1 = 1 ]; then e $B/a556e65fa own 8ab287de 7aeaa65b 58dd9d49 b825a60a 6a118b9f b8e870f3 956c18ba; e $B/3dbbab973 own fb718a19 561654ae b09da43f 4ae8e623 2d5ae40a 9fc3d8b4 a4cb6b3b
else e $R/hosts/986eafad2 own 8b2f833d 1aa0b5b5 14f6ea6f 16ee0fc2 8f510a7c; e $B/c6feff87c own bcd7abc3 cd7247fb 0bd7c65f 586aaa6a 2bae2294 1c7f3b1c 12d5d41b a72c2949 aefa71b8 a8ee0473; e $B/3f10104a1 own 68860cfd d99ff9c1 2bd5d8a2 58d2d5eb 0166e1a0; fi
