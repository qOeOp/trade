# stay.sh: a 0.9.11 host with a Live run hears of 0.10.1 and stays; the new version's live-stop stops its run too
. /host/lib.sh; : > /tmp/checks.md
sh /host/build.sh && sh /host/install.sh || { ok 1 "the 0.9.11 host is installed"; exit 1; }
ok 0 "the 0.9.11 host is installed"; tick "0.9.11 idle"; tick "again"
install -D -m 755 /host/new/deploy/remote/live-stop $LS
golive live-a; opened live-a "a run is open on 0.9.11"; runner > /tmp/run; state $(docker ps -aq --filter name=trade-) > /tmp/all
admit 0.10.1; tick "0.10.1 released"; [ "$(wc -l < /tg/telegram.log)" = 1 ]; ok $? "one message tells of 0.10.1: $(grep -o 'Version[^"]*' /tg/telegram.log | head -1 | cut -c1-260)"
tick "2nd"; tick "3rd"; state $(docker ps -aq --filter name=trade-) > /tmp/all2; same /tmp/all /tmp/all2 "no container of the host was replaced or restarted, the run's neither"
[ "$(readlink $S/control/current)" = $OLD ]; ok $? "the host is still on 0.9.11"
docker stop trade-release-live-$OLD > /dev/null
hoststop live-a "on the 0.9.11 host, its control down"
tick "after"; [ "$(readlink $S/control/current)" = $OLD ] && [ "$(controls)" = "trade-release-live-<0.9.11> " ]; ok $? "idle too it stays on 0.9.11, its control started again"
! grep -q FAIL /tmp/checks.md
