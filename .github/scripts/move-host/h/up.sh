# up.sh: a 0.10.0 host with its Web takes 0.10.1, which has none. A stop is tried before, during and after it.
. /host/lib.sh; : > /tmp/checks.md
sh /host/build.sh && sh /host/install.sh || { ok 1 "the 0.10.0 host is installed"; journalctl 2>/dev/null; docker logs --tail 40 atelier-ledger; exit 1; }
ok 0 "the 0.10.0 host is installed"
tick "0.10.0 idle"; tick "again"
install -D -m 755 /host/new/deploy/remote/live-stop $LS  # what install-exec.sh of the new version installs, before the release
public > /tmp/public; cat /tmp/public; [ "$(wc -l < /tmp/public)" = 4 ]; ok $? "its Web, router, login and edge run"
golive live-a; opened live-a "a run is open on 0.10.0"; hoststop live-a "on 0.10.0"
golive live-b; opened live-b "a second run is open on 0.10.0"; runner > /tmp/run
admit 0.10.1; tick "0.10.1 released, the run open"; tick "next"
[ "$(readlink $S/control/current)" = $NEW ] && grep -q $OLD $S/router/active.json; ok $? "the new release code waits for the run, 0.10.0 stays committed"
runner > /tmp/run2; same /tmp/run /tmp/run2 "the open run is untouched"
hoststop live-b "while 0.10.1 waits"
# The release broken off before its commit, with both controls up.
( while [ ! -e /tmp/stopped ]; do t0=$(date +%s%N); $LS live-a > /tmp/poll.out 2>&1; r=$?; echo "$r $(( ($(date +%s%N) - t0) / 1000000 )) $(tail -c 200 /tmp/poll.out | tr '\n' ' ')" >> /tmp/poll; done ) &
broken() { # WHEN CONDITION: start a tick and kill it once CONDITION holds
  echo "== a tick killed $1"; setsid /opt/trade-release/trade-release-tick > /tmp/tick.log 2>&1 & p=$!; n=0
  while kill -0 $p 2>/dev/null; do if eval "$2"; then kill -KILL -- -$p; n=1; break; fi; sleep 0.05; done; wait $p 2>/dev/null; name < /tmp/tick.log | tail -6 | cut -c1-300; ok $((1-n)) "a tick was killed $1"; }
broken "before the commit, both controls up" '[ "$(docker ps -q --filter name=trade-release-live- | wc -l)" = 2 ]'
[ -e $S/transaction.json ] && grep -q $OLD $S/router/active.json; ok $? "its journal is open and 0.10.0 committed"
again live-b "with the release broken off before its commit"
tick "recovers"; [ ! -e $S/transaction.json ] && [ -e $S/failed/$NEW ] && grep -q $OLD $S/router/active.json; ok $? "the next tick goes back to 0.10.0"
[ "$(controls)" = "trade-release-live-<0.10.0> " ]; ok $? "with its own control: $(controls)"
again live-b "after the return to 0.10.0"
rm $S/failed/$NEW
broken "after the commit" 'grep -q $NEW $S/router/active.json'
again live-b "with the release broken off after its commit"
tick "finishes"; tick "next"; tick "next"
[ ! -e $S/transaction.json ] && grep -q $NEW $S/router/active.json && [ "$(controls)" = "trade-release-live-<0.10.1> " ]; ok $? "the next ticks finish 0.10.1: $(controls)"
: > /tmp/stopped; wait; ! grep -v '^0 ' /tmp/poll; ok $? "$(wc -l < /tmp/poll) stops asked one after the other over all of this were each taken, the slowest in $(sort -n -k2 /tmp/poll | tail -1 | cut -d' ' -f2) ms"
public > /tmp/public2; same /tmp/public /tmp/public2 "the release left the old Web, router, login and edge as they were"
for i in 1 2 3; do tick "settles"; grep -q ' live: ' /tg/telegram.log && { cp /tg/telegram.log /tmp/live.log; break; }; done
[ -s /tmp/live.log ] || grep -h 'live: ' /tmp/tick.log > /tmp/live.log; grep -o 'v0.10.1 live: [^.]*' /tmp/live.log | head -1 | name > /tmp/said; [ -s /tmp/said ]; ok $? "it says so: $(cat /tmp/said)"
golive live-c new; opened live-c "a run is open on 0.10.1"; runner > /tmp/run
tick "with the run open"; runner > /tmp/run2; same /tmp/run /tmp/run2 "a tick leaves it alone"
docker stop atelier-exec trade-release-live-$NEW > /dev/null
hoststop live-c "with the Live control and the execution interface down"
docker start atelier-exec > /dev/null; tick "starts the control again"; [ "$(controls)" = "trade-release-live-<0.10.1> " ]; ok $? "the next tick starts the control again"
# What the operator removes (deploy/remote/README.md, A host that had a Web).
docker ps -a --filter name=trade-release-web- --format '{{.Names}}' | xargs -r docker rm -f; docker rm -f atelier-edge atelier-oauth2 atelier-ide-router && docker network rm atelier-frontend atelier-edge
ok $? "the old Web, router, login, edge and their networks are removed by name"
sed -i '/^TRADE_DOMAIN/d;/^TRADE_GITHUB/d;/^TRADE_OAUTH/d' /etc/trade/remote.env; rm -r /srv/trade-private
tick "without their variables"; [ $s = 0 ] && [ ! -s /tg/telegram.log ]; ok $? "a tick without them or their variables passes and sends nothing"
[ -z "$(docker ps --format '{{.Ports}}' | grep -- '->')" ]; ok $? "no container publishes a port"
docker exec atelier-exec python -c "
import http.client,socket
for p in ('/api/live','/api/paper/health'):
    c=http.client.HTTPConnection('x'); c.sock=socket.socket(socket.AF_UNIX); c.sock.connect('/run/trade-exec/api.sock'); c.request('GET',p); print(p,c.getresponse().status)" | tee /tmp/exec; [ "$(grep -c ' 200' /tmp/exec)" = 2 ]; ok $? "Live and Paper answer through the execution interface"
docker ps -a --format '{{.Names}} {{.Status}}' | name
! grep -q FAIL /tmp/checks.md
