S=/var/lib/trade-release
case $MODE in up) FIRST=0.10.0 ;; stay) FIRST=0.9.11 ;; new) FIRST=0.10.1 ;; esac
of() { python3 -c "import json;print(json.load(open('/host/versions.json'))['$1']['$2'])"; }
OLD=$(of $FIRST revision); NEW=$(of 0.10.1 revision)
name() { sed "s/$OLD/<$FIRST>/g;s/$NEW/<0.10.1>/g"; }
ok() { if [ "$1" = 0 ]; then echo "| ok | $2 |"; else echo "| **FAIL** | $2 |"; fi | tee -a /tmp/checks.md; }
same() { [ -s "$1" ] && cmp -s "$1" "$2"; ok $? "$3"; }
golive() { # RUN [new]: the version's own code prepares and starts one run on the loopback venue
  v=$FIRST; w=old; [ -z "${2:-}" ] || { v=0.10.1; w=new; }
  IMG=$(docker image inspect -f '{{range .RepoDigests}}{{println .}}{{end}}' ghcr.io/qoeop/trade-runtime:loop-$w | grep -m1 trade-runtime@)
  docker run --rm --network none -v /var/run/docker.sock:/var/run/docker.sock -v $S:$S --user 0:0 -w /opt/trade -v /live:/live:ro -e PYTHONPATH=/opt/trade -e LOOP=/live/$w --entrypoint python $(of $v service) /live/prepare.py $1 $IMG $(of $v revision) 2>&1 | tail -12; }
opened() { s=1; for i in $(seq 60); do c=$(docker ps -q --filter name=$1-run); [ -n "$c" ] && docker logs $c 2>&1 | grep -qi "probe.*filled" && { s=0; break; }; sleep 4; done
  ok $s "$2, its entry filled"; [ $s = 0 ] || { docker logs --tail 40 $(docker ps -aq --filter name=$1-run) 2>&1; exit 1; }; }
tick() { echo "== tick: $1"; : > /tg/telegram.log; /opt/trade-release/trade-release-tick > /tmp/tick.log 2>&1; s=$?; name < /tmp/tick.log | tail -14 | cut -c1-330; echo "   exit $s; control $(readlink $S/control/current | name); telegram $(wc -l < /tg/telegram.log)"; cut -c1-400 /tg/telegram.log | name | tee -a /tmp/told; }
state() { [ -z "$*" ] || docker inspect -f '{{.Name}} {{.Id}} {{.State.StartedAt}} {{.State.Status}}' "$@" | sort | name; }
runner() { state $(docker ps -aq --filter name=trade-live-); }
public() { state $(docker ps -aq --filter name=trade-release-web- --filter name=-edge --filter name=-oauth2 --filter name=-ide-router); }
controls() { docker ps --format '{{.Names}}' --filter name=trade-release-live- | sort | name | tr '\n' ' '; }
LS=/opt/trade-exec/live-stop
hoststop() { # RUN WHEN: the host's own stop ends it
  [ "$($LS)" = "$1" ]; ok $? "$2, live-stop names the run that is up: $($LS | tr '\n' ' ')"
  $LS $1 > /tmp/ls.log 2>&1; r=$?; cat /tmp/ls.log; ok $r "$2, live-stop takes the stop of $1"
  for i in $(seq 120); do [ -n "$(docker ps -q --filter name=$1-run)" ] || break; sleep 1; done
  sleep 20; last=$(tail -1 $S/live-root/runs/$1/lifecycle.jsonl | cut -c1-170 | tr '|' ' '); out=$(tail -1 $S/live-root/runs/$1/out/events.jsonl 2>/dev/null | cut -c1-200)
  [ -z "$(docker ps -q --filter name=$1-run)" ]; ok $? "$2, the run ended: $last"; echo "$out"; }
again() { # RUN WHEN: an ended run's stop request is written once more, which needs no open run
  rm -f $S/live-root/runs/$1/out/STOP; $LS $1 > /tmp/ls.log 2>&1 && [ -s $S/live-root/runs/$1/out/STOP ]; r=$?; [ $r = 0 ] || cat /tmp/ls.log; ok $r "$2, a stop is taken (controls up: $(controls))"; }
