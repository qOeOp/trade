#!/usr/bin/env bash
# Assemble only the two native builds of one revision; no image or historical digest is removed.
# The optional fourth argument prefixes the revision tags (`exec-` for the execution image).
set -euo pipefail
image="$1"
revision="$2"
alias="$3"
prefix="${4:-}"
tags=(--tag "$image:${prefix}sha-$revision")
if [ "$alias" = "${prefix}main" ] || [[ "$alias" = release-* ]]; then
  # Main builds of different commits run at the same time, so an older one can finish last: move `main` (or
  # `exec-main`, or a release branch's `release-0.N`) only to a revision equal to or ahead of the one it names now (its org.opencontainers.image.revision).
  inspect() { docker buildx imagetools inspect --format '{{json .Image}}' "$1" 2>/dev/null || true; }
  label() { jq -r '."linux/amd64".config.Labels."org.opencontainers.image.revision" // empty' || true; }
  order() {  # $revision against revision $1: ahead, identical, behind or diverged (no revision: ahead)
    if [ -z "$1" ]; then echo ahead; else gh api "repos/$GITHUB_REPOSITORY/compare/$1...$revision" --jq .status; fi
  }
  named="$(inspect "$image:$alias")"
  current="$(label <<< "$named")"
  status="$(order "$current")"
  reason="$revision is $status of it"
  if [ "${image##*/}" = trade-runtime ] && [ -z "$prefix" ]; then
    # The replay image `main` names a content, not a commit: research identifies runs by its digest, and a build
    # whose layers and configuration equal it in all but the revision label (a push checked while an earlier build
    # was still running, #4582) would move every run's identity for nothing, so `main` keeps its digest and label.
    # `main-built`, which replay-changed.py compares with, moves forward to every main build, and `main` moves only
    # to a build ahead of it too: a build of an older commit finishing last (a change since reverted) stays out.
    built="$(inspect "$image:$alias-built" | label)"
    latest="$(order "$built")"
    if [ "$latest" = ahead ] || [ "$latest" = identical ]; then
      tags+=(--tag "$image:$alias-built")
    else
      status="$latest" reason="$revision is $latest of the last build, $built"
    fi
    content='{config: (.config | .Labels |= del(."org.opencontainers.image.revision")), rootfs, architecture, os}'
    platforms="[.\"linux/amd64\", .\"linux/arm64\"] | map($content)"
    new="$(for arch in amd64 arm64; do inspect "$image:sha-$revision-$arch"; done | jq -cS -s "map($content)")" \
      || new=""
    if [ -n "$current" ] && [ "$new" = "$(jq -cS "$platforms" <<< "$named")" ]; then
      status=same reason="$revision built the same image"
    fi
  fi
  if [ "$status" = ahead ] || [ "$status" = identical ]; then
    tags+=(--tag "$image:$alias")
  else
    echo "$image:$alias stays at $current: $reason"
  fi
elif [ -n "$alias" ]; then
  tags+=(--tag "$image:$alias")
fi
# A rerun of a build a channel already admitted leaves its index alone: builds are not byte-reproducible, and a
# workstation finds its own CPU's image of the admitted amd64 digest in this index (deploy/images.py native, #5029).
admitted() {  # whether a deploy-ready or main-ready record names the amd64 image of the existing index
  local raw child error
  error="$(mktemp)"
  if ! raw="$(docker buildx imagetools inspect --raw "$image:${prefix}sha-$revision" 2>"$error")"; then
    if grep -qi 'not found' "$error"; then return 1; fi  # a first build: no index yet
    echo "cannot read $image:${prefix}sha-$revision to tell whether a channel admits it: $(tail -c 300 "$error")" >&2
    exit 1
  fi
  child="$(jq -r '.manifests[]? | select(.platform.architecture == "amd64") | .digest // empty' <<< "$raw" || true)"
  [ -n "$child" ] || return 1
  git fetch --quiet --no-tags "https://github.com/$GITHUB_REPOSITORY.git" \
    +refs/heads/deploy-ready:refs/channels/deploy-ready +refs/heads/main-ready:refs/channels/main-ready \
    || { echo "cannot read the channels to tell whether $image@$child is admitted" >&2; exit 1; }
  [ -n "$(git log -1 --format=%H -S "$image@$child" refs/channels/deploy-ready refs/channels/main-ready -- release.json)" ]
}
if admitted; then
  echo "$image:${prefix}sha-$revision stays: a channel admits its amd64 image"
else
  docker buildx imagetools create "${tags[@]}" \
    "$image:${prefix}sha-$revision-arm64" "$image:${prefix}sha-$revision-amd64"
fi
# ghcr may not serve a tag the moment it is pushed: read it back a few times before failing.
manifest=""
for attempt in 1 2 3 4 5; do
  if manifest="$(docker buildx imagetools inspect --raw "$image:${prefix}sha-$revision")" && [ -n "$manifest" ]; then
    break
  fi
  manifest=""
  if [ "$attempt" -lt 5 ]; then sleep 3; fi
done
if [ -z "$manifest" ]; then
  echo "$image:${prefix}sha-$revision was pushed but ghcr served no manifest after 5 reads" >&2
  exit 1
fi
printf '%s' "$manifest" | python3 -c '
import json,sys
manifest=json.load(sys.stdin)
platforms={(x["platform"]["os"],x["platform"]["architecture"]) for x in manifest["manifests"]}
assert platforms=={("linux","arm64"),("linux","amd64")}, platforms
print("Published native arm64 and amd64 manifest")
'
