#!/usr/bin/env bash
# Prepare a throwaway hosted runner for rehearse-setup.py: nothing is published.
#
#   [BASE=release/0.N] rehearse-host.sh DIRECTORY REVISION VERSION   (REVISION: a commit whose images CI built; VERSION: the next
#                                                  release's number, which these images are given)
#
# - The images of the newest released version and of REVISION are copied by digest into a registry on this runner, which
#   then answers as ghcr.io. REVISION's get what the release's bump changes in them, the version (pyproject.toml, uv.lock,
#   entry/VERSION), as a layer: they are main's own images otherwise. A pull request's also get main's replay runtime.
# - The services and the two execution runtimes trust this run's own authority, so Paper can run on the fake venue
#   (rehearse-host.py), and the runtimes take its market WebSocket without TLS: one line of engine/realtime.py.
# - DNS in containers names this runner for ghcr.io, raw.githubusercontent.com and Binance's two USD-M hosts.
set -euo pipefail
dir="$1" revision="$2" version="$3"
arch="$(dpkg --print-architecture)" upstream=ghcr.io/qoeop local=localhost:5000/qoeop
[ "${GITHUB_ACTIONS:-}" = true ] || { echo "rehearse-host: only on a throwaway GitHub runner" >&2; exit 2; }
mkdir -p "$dir"
root="$(git rev-parse --show-toplevel)"
sudo apt-get install -y -q dnsmasq-base skopeo > "$dir/apt.log" 2>&1
docker run -d --restart always --name rehearsal-registry -p 127.0.0.1:5000:5000 \
  registry:2@sha256:a3d8aaa63ed8681a604f1dea0aa03f100d5895b6a58ace528858a7b332415373 > /dev/null

curl -fsS --retry 3 https://raw.githubusercontent.com/qOeOp/atelier/main/releases.json > "$dir/published.json"
# The newest release of VERSION's line or, for a line's first version, of any.
old="$(jq -c --arg line "v0.$(cut -d. -f2 <<< "$version")" '[.releases[] | select(.withdrawn | not)]
  | (map(select(.line == $line)) | last) // last' "$dir/published.json")"
oldrev="$(jq -r .revision <<< "$old")" oldversion="$(jq -r .version <<< "$old")"
copy() {  # SOURCE NAME [TAG]: whole, by digest
  for _ in 1 2 3; do
    skopeo copy -q --all --preserve-digests --dest-tls-verify=false "docker://$1" "docker://$local/$2:${3:-copy-${1##*:}}" \
      && return; sleep 5
  done; return 1
}
pair="$(docker run --rm --entrypoint cat "$upstream/trade-service:sha-$revision-$arch" /etc/trade/replay-runtime)"
for main in $(git -C "$root" rev-list --first-parent -40 "origin/${BASE:-main}"); do  # a pull request's image is paired with none
  [ -z "$pair" ] || break
  pair="$(docker run --rm --entrypoint cat "$upstream/trade-service:sha-$main-$arch" /etc/trade/replay-runtime 2> /dev/null)" || true
done
oldpair="$(docker run --rm --entrypoint cat "$(jq -r .TRADE_SERVICE_IMAGE <<< "$old")" /etc/trade/replay-runtime)"
running=()
background() { "$@" & running+=($!); }
background copy "$(jq -r .TRADE_IDE_IMAGE <<< "$old")" trade-ide
background copy "$pair" trade-runtime
[ "$pair" = "$oldpair" ] || background copy "$oldpair" trade-runtime
for pin in $(sed -nE 's/^ *image: .*(ghcr\.io\/qoeop\/trade-docker-api@sha256:[0-9a-f]{64}).*/\1/p' "$root/deploy/compose.yaml" \
    <(git -C "$root" show "$oldrev:deploy/compose.yaml") | sort -u); do background copy "$pin" trade-docker-api; done
for job in "${running[@]}"; do wait "$job"; done

# The certificate the names answer with is one the rehearsal's own authority signed: Nautilus takes no authority's own.
newkey=(-newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 2)
openssl req -x509 "${newkey[@]}" -subj "/CN=setup rehearsal authority" -addext "basicConstraints=critical,CA:TRUE" \
  -addext "keyUsage=critical,keyCertSign,cRLSign" \
  -keyout "$dir/ca.pem" -out "$dir/ca.crt" 2> /dev/null
openssl req -x509 -CA "$dir/ca.crt" -CAkey "$dir/ca.pem" "${newkey[@]}" -subj "/CN=setup rehearsal" \
  -addext "basicConstraints=critical,CA:FALSE" -addext "extendedKeyUsage=serverAuth" -addext "authorityKeyIdentifier=keyid" \
  -addext "subjectAltName=DNS:ghcr.io,DNS:raw.githubusercontent.com,DNS:fapi.binance.com,DNS:fstream.binance.com" \
  -keyout "$dir/key.pem" -out "$dir/host.crt" 2> /dev/null

build="$dir/build"; mkdir -p "$build"
cp "$dir/ca.crt" "$build/"
current="$(git -C "$root" show "$revision:pyproject.toml" | sed -nE '0,/^version = /s/^version = "([^"]*)"$/\1/p')"
for file in pyproject.toml uv.lock; do git -C "$root" show "$revision:$file" > "$build/$file"; done
sed -i "0,/^version = \"$current\"\$/s//version = \"$version\"/" "$build/pyproject.toml"
sed -i "/^name = \"trade-research\"\$/{n;s/\"$current\"/\"$version\"/}" "$build/uv.lock"
echo "$version" > "$build/VERSION"
printf '%s' "$pair" > "$build/replay-runtime"
derived() {  # FROM TAG-NAME COPY-LINES: prints ghcr.io's name of the pushed image
  local tag="$local/$2:$4"
  printf 'FROM %s\n%b\n' "$1" "$3" | docker build -q --provenance=false -t "$tag" -f - "$build" > /dev/null
  docker push -q "$tag" > /dev/null
  echo "$upstream/$2@$(skopeo inspect --tls-verify=false --format '{{.Digest}}' "docker://$tag")"
}
bumped='COPY pyproject.toml uv.lock /opt/trade/'
# Nautilus's market WebSocket trusts the public authorities built into it alone, so the runtimes take it without TLS.
plain='s|environment=binance, proxy_url=proxy_url,|&\\n        base_url_ws="ws://fstream.binance.com:443/ws",|'
trusting='USER root\nCOPY --chmod=0644 ca.crt /rehearsal-ca.crt\nENV SSL_CERT_FILE=/rehearsal-ca.crt'
installed='\nRUN cp /rehearsal-ca.crt /usr/local/share/ca-certificates/ && update-ca-certificates'  # its children get no such variable
plainly="\nRUN sed -i '$plain' /opt/trade/engine/realtime.py && grep -q base_url_ws /opt/trade/engine/realtime.py"
ide="$(derived "$upstream/trade-ide:sha-$revision-$arch" trade-ide "$bumped" new)"
service="$(derived "$upstream/trade-service:sha-$revision-$arch" trade-service "$bumped\nCOPY replay-runtime /etc/trade/\n$trusting$installed" new)"
oldservice="$(derived "$(jq -r .TRADE_SERVICE_IMAGE <<< "$old")" trade-service "$trusting$installed" old)"
derived "$upstream/trade-entry:sha-$revision-$arch" trade-entry 'COPY VERSION /opt/trade-entry/entry/VERSION' new > "$dir/entry-new"
derived "$upstream/trade-entry:sha-$oldrev" trade-entry 'LABEL rehearsal=old' old > "$dir/entry-old"
execution=exec-main
if [ "${BASE:-main}" != main ]; then  # a release branch moves no tag: its execution image is its last build's
  for built in $(git -C "$root" rev-list "$revision"); do
    execution="exec-sha-$built"; docker manifest inspect "$upstream/trade-runtime:$execution" > /dev/null 2>&1 && break
  done
fi
runtime="$(derived "$upstream/trade-runtime:$execution" trade-runtime "$trusting$plainly" new)"
oldruntime="$(derived "$(jq -r .TRADE_RUNTIME_IMAGE <<< "$old")" trade-runtime "$trusting$plainly" old)"
later="0.$(($(cut -d. -f2 <<< "$version") + 1)).0"
jq --argjson old "$old" --arg oldruntime "$oldruntime" --arg oldservice "$oldservice" --arg version "$version" --arg revision "$revision" \
  --arg line "v${version%.*}" --arg ide "$ide" --arg service "$service" --arg runtime "$runtime" --arg later "$later" -n '
  {old: ($old + {TRADE_RUNTIME_IMAGE: $oldruntime, TRADE_SERVICE_IMAGE: $oldservice}),
   new: ($old + {version: $version, line: $line, revision: $revision, TRADE_IDE_IMAGE: $ide, TRADE_SERVICE_IMAGE: $service,
                 TRADE_RUNTIME_IMAGE: $runtime})}
  | .later = (.new + {version: $later, line: ("v" + ($later | sub("\\.0$"; ""))), revision: ("0" * 40)})' > "$dir/releases.json"
jq . "$dir/releases.json"
echo "released: $oldversion ($oldrev); main: $revision as $version"

# From here on this runner's ghcr.io, release list and Binance are its own. The images above leave Docker, so every
# pull of the rehearsal is a real one.
docker rmi -f $(docker images -q | sort -u | grep -v "$(docker inspect -f '{{.Image}}' rehearsal-registry | cut -c8-19)") > /dev/null 2>&1 || true
docker builder prune -af > /dev/null
echo "127.0.0.1 ghcr.io" | sudo tee -a /etc/hosts > /dev/null
sudo mkdir -p /etc/docker/certs.d/ghcr.io
sudo cp "$dir/ca.crt" /etc/docker/certs.d/ghcr.io/ca.crt
settings="$(sudo cat /etc/docker/daemon.json 2> /dev/null || echo '{}')"
jq '. + {dns: ["172.17.0.1"]}' <<< "$settings" | sudo tee /etc/docker/daemon.json > /dev/null
sudo systemctl restart docker
upstream_dns="$(resolvectl dns | grep -oE '([0-9]+\.){3}[0-9]+' | head -1)"
addresses=(); for name in ghcr.io raw.githubusercontent.com fapi.binance.com fstream.binance.com; do addresses+=("--address=/$name/172.17.0.1"); done
sudo dnsmasq --no-resolv --server="$upstream_dns" --listen-address=172.17.0.1 --bind-dynamic "${addresses[@]}" \
  --log-facility="$dir/dnsmasq.log"
sudo sh -c "nohup python3 '$root/.github/scripts/rehearse-host.py' '$dir/host.crt' '$dir/key.pem' '$dir/list.json' > '$dir/host.log' 2>&1 &"
timeout 60 sh -c "until grep -q serving '$dir/host.log'; do sleep 1; done" || { cat "$dir/host.log"; exit 1; }
timeout 60 sh -c 'until curl -fs http://127.0.0.1:5000/v2/ > /dev/null; do sleep 1; done'
docker images; df -h /
