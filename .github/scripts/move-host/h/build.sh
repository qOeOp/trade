# The new version: this checkout's service image under that version; a pull of it is answered from this engine's copy
# (bin/docker). And the loopback runtimes the Live runs use: `old` on the host's first version, `new` on the new one's.
set -eu
python3 - <<'P'
import json, subprocess
def run(*a): return subprocess.run(['docker.real', *a], check=True, capture_output=True, text=True).stdout.strip()
o = json.load(open('/host/versions.json')); v = '0.10.1'
run('build', '-q', '--build-arg', 'BASE=under-test', '--build-arg', 'VER=' + v, '--build-arg', 'REV=' + o[v]['revision'], '-t', f'keep/service:{v}', '/host/ctx')
d = run('image', 'inspect', '-f', '{{index .RepoDigests 0}}', f'keep/service:{v}').split('@')[1]
run('tag', f'keep/service:{v}', f'keep/i:{d[7:19]}'); o[v]['service'] = f'ghcr.io/qoeop/trade-service@{d}'
json.dump(o, open('/host/versions.json', 'w'), indent=1)
P
. /host/lib.sh
docker build -q -t ghcr.io/qoeop/trade-runtime:loop-old --build-arg BASE="$(of $FIRST runtime)" /live/old
docker build -q -t ghcr.io/qoeop/trade-runtime:loop-new --build-arg BASE="$(of 0.10.1 runtime)" /live/new
