# new.sh: a host installed anew as 0.10.1, which is how a 0.9 host moves
. /host/lib.sh; : > /tmp/checks.md
sh /host/build.sh && sh /host/install.sh; r=$?; ok $r "the new host is installed without a domain, login or port"
docker ps -a --format '{{.Names}} {{.Status}}' | name; [ $r = 0 ] || { docker logs --tail 40 atelier-ledger; exit 1; }
install -D -m 755 /host/new/deploy/remote/live-stop $LS
[ -z "$(docker ps -a --format '{{.Names}}' | grep -E 'web|edge|oauth2|ide')" ] && [ -z "$(docker ps --format '{{.Ports}}' | grep -- '->')" ]; ok $? "it has no Web, login or edge and publishes no port"
tick idle; [ $s = 0 ]; ok $? "a tick with nothing new passes"
golive live-a new; opened live-a "a run is open on the new host"; runner > /tmp/run; tick "with the run open"; runner > /tmp/run2; same /tmp/run /tmp/run2 "a tick leaves it alone"
hoststop live-a "on the new host"
! grep -q FAIL /tmp/checks.md
