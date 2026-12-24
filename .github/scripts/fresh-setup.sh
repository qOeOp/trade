#!/usr/bin/env bash
# A first install the way a distribution machine gets one: the service image of this build run as the setup container
# (deploy/setup.py, docs/plans/product-distribution-20261208.zh.md §4.2, §15.2), from an empty data directory to
# healthy services, then the same release again, which changes nothing. Run by the fresh-install job of
# .github/workflows/ide-image.yml with this build's images.
#
#   fresh-setup.sh IDE_IMAGE SERVICE_IMAGE RUNTIME_IMAGE   (each name@sha256:digest)
#
# The release is passed as JSON text, as the entry container passes the release list's entry (entry/docker_api.py
# start_setup); this build's images are not a release. The ledger is the runner's own, new and kept on this computer
# (no DoltHub); market-import starts too and waits, with no range, for one (market_follow). It removes what it made
# when it ends.
set -euo pipefail

ide="$1" service_image="$2" runtime="$3"
D="${RUNNER_TEMP:?}/trade-setup-data"
project=trade-ide
existing=$(docker ps -aq --filter "label=com.docker.compose.project=$project")  # set -e: a failing docker ps stops here
if [ -e "$D" ] || [ -n "$existing" ]; then
  echo "fresh-setup: $D or compose project $project exists; this needs an empty host state" >&2
  exit 2
fi
mkdir -p "$D"
release="$RUNNER_TEMP/release.json"
revision="$(git rev-parse HEAD)"
version="$(uv run --frozen python -c 'from shared.version import product_version; print(product_version())')"
uv run --frozen python - "$release" "$version" "$revision" "$ide" "$service_image" "$runtime" <<'EOF'
import json, sys
from deploy.generation import line
path, version, revision, ide, service, runtime = sys.argv[1:]
json.dump({"version": version, "revision": revision, "line": line(version), "TRADE_IDE_IMAGE": ide,
           "TRADE_SERVICE_IMAGE": service, "TRADE_RUNTIME_IMAGE": runtime}, open(path, "w"))
EOF

finish() {
  code=$?
  definition="$D/deploy/$revision/compose.yaml"
  compose=(docker compose -p "$project" --env-file "$D/deploy/.env" -f "$definition" --profile mcp)
  if [ "$code" != 0 ]; then
    docker logs trade-setup 2>&1 | tail -100 || true
    [ -f "$definition" ] && { "${compose[@]}" ps -a || true; "${compose[@]}" logs --no-color --tail 200 || true; }
  fi
  docker rm --force trade-setup >/dev/null 2>&1 || true
  [ -f "$definition" ] && "${compose[@]}" down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$D"  # the services wrote as the runner's user, the data directory's owner
  exit "$code"
}
trap finish EXIT

# What an entry container does (deploy/setup.py, §4.2): the setup container in the background under its fixed name,
# as the data directory's owner, with the Docker socket's group, the data directory at its own path, no capabilities,
# no new privileges and a read-only root but for a tmpfs /tmp (entry/docker_api.py start_setup).
setup() {
  local task="$1" action="${2:-prepare}"
  docker run -d --name trade-setup --label "trade.setup=$action" --user "$(id -u):$(id -g)" --group-add "$(stat -c %g /var/run/docker.sock)" -e HOME=/tmp \
    --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp \
    -v /var/run/docker.sock:/var/run/docker.sock --mount "type=bind,source=$D,target=$D" \
    --entrypoint python "$service_image" -m deploy.setup "$action" --data "$D" --task "$task" --release "$(cat "$release")" \
    >/dev/null
  test "$(docker wait trade-setup)" = 0 || { echo "fresh-setup: the setup container failed ($task)" >&2; exit 1; }
  uv run --frozen python -c 'import json, sys; from entry.docker_api import SOCKET, remove_setup, setup_container; \
    held = setup_container(SOCKET); print(json.dumps(held.state)); \
    assert held.kind == sys.argv[1] and held.state["state"] == "done" and held.state["message"] == sys.argv[2], held; \
    remove_setup(SOCKET, held.id)' "$action" "$3"
}

echo "::group::check, which changes nothing"
setup check-1 check first
test ! -e "$D/deploy/.env"
test ! -e "$D/deploy/current"
echo "::endgroup::"

echo "::group::a first install from an empty data directory"
setup install-1 prepare first
test "$(readlink "$D/deploy/current")" = "$revision"
grep -qx 'TRADE_RESEARCH_ORIGIN=local' "$D/deploy/.env"
for service in ide ledger paper docker-api mcp; do
  state="$(docker inspect --format '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' \
    "$project-$service-1")"
  echo "$service: $state"
  case "$state" in "running healthy" | "running ") ;; *) exit 1 ;; esac
  # The one-manager check (deploy/setup.py manager) reads this label: compose must set it to the setup's env file.
  test "$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project.environment_file"}}' \
    "$project-$service-1")" = "$D/deploy/.env"
done
# market-import, with no range yet: running, not restarting, and the scope directory mcp writes is the owner's.
test "$(docker inspect --format '{{.State.Status}}' "$project-market-import-1")" = running
test "$(stat -c %u "$D/market-scope")" = "$(id -u)"
curl --fail --silent --show-error --max-time 30 -o /dev/null "http://127.0.0.1:${TRADE_IDE_PORT:-8765}/"
# The ledger kept here: no remote.
docker exec "$project-ledger-1" python -c 'import json; from ledger import db, publish; \
  where = publish.where(db.load_profile("research")); print(json.dumps(where)); assert where["remote"] is None'
echo "::endgroup::"

echo "::group::the same release again: nothing to move"
ids() { for service in ide ledger paper docker-api mcp market-import; do docker inspect --format '{{.Id}}' "$project-$service-1"; done; }
before="$(ids)"
setup install-2 prepare same
test "$(ids)" = "$before"
echo "::endgroup::"
