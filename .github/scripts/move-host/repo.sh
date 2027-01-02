# repo.sh CHECKOUT REVISION: the public repository as the host reads it: tags, main with REVISION released as 0.10.1, release/0.9
set -euo pipefail; W=$1; cd "$(dirname "$0")"; rm -rf channel.git; git init -q --bare channel.git
C() { env -u GIT_DIR git --git-dir channel.git -c user.name=t -c user.email=t@t "$@"; }
C fetch -q "file://$(git -C $W rev-parse --path-format=absolute --git-common-dir)" refs/tags/v0.9.11:refs/tags/v0.9.11 refs/tags/v0.10.0:refs/tags/v0.10.0 refs/heads/under-test:refs/heads/main
V11=$(C rev-parse 'v0.9.11^{commit}'); V10=$(C rev-parse 'v0.10.0^{commit}')
bump() { b=$(C show $1:pyproject.toml | sed "s/^version = \".*\"/version = \"$2\"/" | C hash-object -w --stdin)
  t=$(C ls-tree $1 | awk -v b=$b -F'\t' '$2=="pyproject.toml"{print "100644 blob " b "\t" $2; next}{print}' | C mktree); C commit-tree $t -p $1 -m "chore(release): v$2"; }
V12=$(bump $V11 0.9.12); NEW=$(bump main 0.10.1)
C update-ref refs/heads/release/0.9 $V12; C update-ref refs/heads/main $NEW
C config uploadpack.allowFilter true; C config uploadpack.allowAnySHA1InWant true
printf '0.9.11 %s\n0.9.12 %s\n0.10.0 %s\n0.10.1 %s\n' $V11 $V12 $V10 $NEW > h/revs; cat h/revs
curl -fsS --retry 3 https://raw.githubusercontent.com/qOeOp/atelier/main/releases.json > h/published.json
python3 - <<P
import json
r=dict(l.split() for l in open("h/revs")); p={x["version"]:x for x in json.load(open("h/published.json"))["releases"]}
v={n:{"revision":r[n],"image":p[n]["TRADE_IDE_IMAGE"],"service":p[n]["TRADE_SERVICE_IMAGE"],"runtime":p[n]["TRADE_RUNTIME_IMAGE"]} for n in ("0.9.11","0.10.0")}
# The new version's IDE image does not exist: a host that asked for it would fail.
v["0.10.1"]={"revision":r["0.10.1"],"image":"ghcr.io/qoeop/trade-ide@sha256:"+"0"*64,"service":"under-test","runtime":open("h/pair").read().strip()}
json.dump(v,open("h/versions.json","w"),indent=1)
P
