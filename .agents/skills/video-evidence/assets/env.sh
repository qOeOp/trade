# Sourced first by every recipe: SKILL_DIR=<directory this skill was loaded from>; . "$SKILL_DIR/assets/env.sh"
# Fails fast; works from any directory, in or outside this repository.
set -euo pipefail
umask 077
A=$(cd "${SKILL_DIR:?set SKILL_DIR to the directory this skill was loaded from}/assets" && pwd -P)
ROOT=${VIDEO_EVIDENCE_ROOT:-$HOME/.local/share/video-evidence}
mkdir -p "$ROOT/sha256" "$ROOT/bundles" "$ROOT/work"
ROOT=$(cd "$ROOT" && pwd -P)
case "$ROOT/" in
  /tmp/* | /private/tmp/* | /var/folders/* | "$(cd "${TMPDIR:-/tmp}" && pwd -P)"/*)
    echo "VIDEO_EVIDENCE_ROOT must not be a temporary directory: $ROOT" >&2; exit 1 ;;
esac
if git -C "$ROOT" rev-parse --git-dir > /dev/null 2>&1; then
  echo "VIDEO_EVIDENCE_ROOT must not be inside a Git checkout: $ROOT" >&2; exit 1
fi
CHECK="$A/check_bundle.py"
MLX_VENV=${MLX_VENV:-$HOME/.local/share/video-evidence/mlx-venv}
# Before every identity-file input of ffmpeg or ffprobe: only these containers, only local files.
FMT=(-protocol_whitelist file,pipe -format_whitelist mov,mp4,m4a,3gp,3g2,mj2,matroska,webm)
# bundle <site>-<ID>: the only way a recipe names KEY, W (scratch) and B (bundle). Source text never becomes a path.
bundle() {
  [[ $1 =~ ^[a-z0-9]+-[A-Za-z0-9_-]{1,64}$ ]] || { echo "refused KEY (want <site>-<ID>, ID in [A-Za-z0-9_-]): $1" >&2; exit 1; }
  KEY=$1; W="$ROOT/work/$KEY"; B="$ROOT/bundles/$KEY"
}
# fail STAGE LINE COMMAND: keep LINE and COMMAND (without scratch and home paths, and cut at a URL's query or fragment) as STAGE's FAILED
# beside what the stage wrote, and stop. A stage a reviewer reruns in scratch (S under W) keeps it there.
fail() {
  case ${S:-} in "$W"/*) ;; *) S="$B/.stage-$1" ;; esac
  mkdir -p "$S"
  local kept; kept=$(printf '%s\n%s\n' "$2" "$3" | LC_ALL=C tr -d '\r' | LC_ALL=C sed -E "s|$W/||g; s|$HOME|~|g; s|(://[^?#]*)#.*|\1|; s/[?][^ ].*//")
  printf '%s\n' "$kept" > "$S/FAILED"
  case $S in "$W"/*) ;; *) mv "$S" "$B/$1" ;; esac
  echo "$1 failed: $kept" >&2; exit 1
}
