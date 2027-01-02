# run.sh OUT CASE: on a throwaway runner, one isolated engine that is a release host, and this checkout's version released on it
# as 0.10.1. CASE: up (a 0.10.0 host takes it), stay (a 0.9.11 host does not), new (a host installed anew as it)
set -eu; out=$1; mode=$2; cd "$(dirname "$0")"; root=$(git rev-parse --show-toplevel); mkdir -p $out/logs; arch=$(dpkg --print-architecture)
rev=$(git -C $root rev-parse HEAD); git -C $root branch -f under-test $rev
case $mode in up) from=v0.10.0 ;; stay) from=v0.9.11 ;; new) from=$rev ;; esac
sh_() { docker exec mvhost "$@"; }
for built in $(git -C $root rev-list $rev); do  # the execution image a release names beside the service: the last one built of its history
  image=$(docker buildx imagetools inspect --format '{{json .Manifest}}' ghcr.io/qoeop/trade-runtime:exec-sha-$built 2> /dev/null | jq -er .digest) && break
done; echo "ghcr.io/qoeop/trade-runtime@$image" > h/pair; echo "execution image of $built: $image"
bash repo.sh $root
docker build -q --target service -f $root/deploy/Dockerfile -t under-test $root
mkdir -p h/app h/new live/old live/new; git -C $root archive $from | tar -x -C h/app; git -C $root archive $rev deploy | tar -x -C h/new
for which in old new; do cp live/rt/* live/$which/; done
git -C $root archive $([ $mode = stay ] && echo v0.9.11 || echo $from) tests | tar -x -C live/old; git -C $root archive $rev tests | tar -x -C live/new
docker run -d --name mvhost --privileged -v e-data:/var/lib/docker -e DOCKER_TLS_CERTDIR= docker:29-dind dockerd --host=unix:///var/run/docker.sock > /dev/null
for i in $(seq 90); do sh_ docker info > /dev/null 2>&1 && break; sleep 2; done
sh_ sh -c 'apk add -q python3 git bash coreutils openssl ca-certificates shadow util-linux procps'
docker save under-test | docker exec -i mvhost docker load
docker cp -q h mvhost:/host; docker cp -q live mvhost:/live; docker cp -q channel.git mvhost:/channel.git
sh_ sh -ec 'chown -R root:root /host /channel.git /live; mv /usr/local/bin/docker /usr/local/bin/docker.real; cp /host/bin/docker /usr/local/bin/docker; cp /host/bin/admit /host/bin/systemctl /usr/local/bin/; cp /host/bin/git /bin/git; chmod 755 /usr/local/bin/* /bin/git'
status=0
docker exec -e MODE=$mode mvhost timeout 3000 sh /host/$mode.sh || status=$?
{ echo "### $mode ($arch), $rev"; echo; echo '| | check |'; echo '|---|---|'; sh_ cat /tmp/checks.md; } > $out/logs/checks.md
docker cp -q mvhost:/var/lib/trade-release/live-root/runs $out/logs/runs || true
sh_ sh -c 'for c in $(docker ps -a --format "{{.Names}}"); do echo "##### $c"; docker logs --tail 60 $c 2>&1; done' > $out/logs/containers.log || true
exit $status
