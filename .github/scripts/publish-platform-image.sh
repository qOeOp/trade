#!/usr/bin/env bash
# Assemble only the two native builds of one revision; no image or historical digest is removed.
# The optional fourth argument prefixes the revision tags (`exec-` for the execution image).
# With PAIR_RECORD set (the replay image's main build), it also writes there the replay image this revision pairs with
# in release-ready's channel record, decided where the tags are: see the end.
set -euo pipefail
image="$1"
revision="$2"
alias="$3"
prefix="${4:-}"
tags=(--tag "$image:${prefix}sha-$revision")
# The digest of the index `$1` names: the bytes the registry serves, saved to a file so no newline is lost.
digest_of() {
  local file
  file="$(mktemp)"
  if ! docker buildx imagetools inspect --raw "$1" > "$file" || [ ! -s "$file" ]; then
    rm -f "$file"
    echo "cannot read the index $1 names" >&2
    return 1
  fi
  echo "sha256:$(sha256sum "$file" | cut -d' ' -f1)"
  rm -f "$file"
}
if [ -n "${PAIR_RECORD:-}" ] && { [ "${image##*/}" != trade-runtime ] || [ -n "$prefix" ] || [ "$alias" != main ]; }; then
  echo "PAIR_RECORD is for the replay image's main build only" >&2
  exit 1
fi
if [ "$alias" = "${prefix}main" ]; then
  # Main builds of different commits run at the same time, so an older one can finish last: move `main` (or
  # `exec-main`) only to a revision equal to or ahead of the one it names now (its org.opencontainers.image.revision).
  inspect() { docker buildx imagetools inspect --format '{{json .Image}}' "$1" 2>/dev/null || true; }
  label() { jq -r '."linux/amd64".config.Labels."org.opencontainers.image.revision" // empty' || true; }
  order() {  # $revision against revision $1: ahead, identical, behind or diverged (no revision: ahead)
    if [ -z "$1" ]; then echo ahead; else gh api "repos/$GITHUB_REPOSITORY/compare/$1...$revision" --jq .status; fi
  }
  # Read before its content, so a `main` moved meanwhile reads as another digest, never as this content's.
  if [ -n "${PAIR_RECORD:-}" ] && ! kept="$(digest_of "$image:$alias" 2>/dev/null)"; then
    kept=""  # A first build has no `main`; any other failure leaves an equal build unpaired, never wrongly paired.
    echo "cannot read $image:$alias before publishing: an equal build pairs with no replay image" >&2
  fi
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
    built="$(inspect "$image:main-built" | label)"
    latest="$(order "$built")"
    if [ "$latest" = ahead ] || [ "$latest" = identical ]; then
      tags+=(--tag "$image:main-built")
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
# A record's replay runtime names the index itself (the pair above), so a record naming it holds the index too.
admitted() {  # whether a deploy-ready or main-ready record names the amd64 image of the existing index, or the index
  local raw child error index
  error="$(mktemp)"
  if ! raw="$(docker buildx imagetools inspect --raw "$image:${prefix}sha-$revision" 2>"$error")"; then
    if grep -qi 'not found' "$error"; then return 1; fi  # a first build: no index yet
    echo "cannot read $image:${prefix}sha-$revision to tell whether a channel admits it: $(tail -c 300 "$error")" >&2
    exit 1
  fi
  child="$(jq -r '.manifests[]? | select(.platform.architecture == "amd64") | .digest // empty' <<< "$raw" || true)"
  [ -n "$child" ] || return 1
  index=""  # Only a replay main build's index can be a pair; other publishes read nothing more.
  if [ -n "${PAIR_RECORD:-}" ]; then index="$(digest_of "$image:${prefix}sha-$revision")" || exit 1; fi
  git fetch --quiet --no-tags "https://github.com/$GITHUB_REPOSITORY.git" \
    +refs/heads/deploy-ready:refs/channels/deploy-ready +refs/heads/main-ready:refs/channels/main-ready \
    || { echo "cannot read the channels to tell whether $image@$child is admitted" >&2; exit 1; }
  [ -n "$(git log -1 --format=%H -S "$image@$child" refs/channels/deploy-ready refs/channels/main-ready -- release.json)" ] \
    || { [ -n "$index" ] \
         && [ -n "$(git log -1 --format=%H -S "$image@$index" refs/channels/deploy-ready refs/channels/main-ready -- release.json)" ]; }
}
if admitted; then
  echo "$image:${prefix}sha-$revision stays: a channel admits it or its amd64 image"
else
  docker buildx imagetools create "${tags[@]}" \
    "$image:${prefix}sha-$revision-arm64" "$image:${prefix}sha-$revision-amd64"
  created=1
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
# The pair is the index `main` names once its content is this revision's, as research resolves it (runtime/image.py
# resolve): this build's own index when `main` moved to it, or the index `main` kept when this build equals it in
# all but the revision label (#4582); none when `main` holds another content, from a later build or since one.
if [ -n "${PAIR_RECORD:-}" ]; then
  own="$(digest_of "$image:sha-$revision")"
  now="$(digest_of "$image:main")"
  # Like `sha-`, a `main` this build just moved may be served late: read it again before pairing with none.
  if [ -n "${created:-}" ] && { [ "$status" = ahead ] || [ "$status" = identical ]; }; then
    for attempt in 2 3 4 5; do
      [ "$now" != "$own" ] || break
      sleep 3
      now="$(digest_of "$image:main")"
    done
  fi
  pair=""
  if [ "$now" = "$own" ] || { [ "$status" = same ] && [ "$now" = "${kept:-}" ]; }; then
    pair="$image@$now"
  fi
  jq -n --arg revision "$revision" --arg pair "$pair" \
    '{revision: $revision, replay: (if $pair == "" then null else $pair end)}' > "$PAIR_RECORD"
  echo "$revision pairs with replay image ${pair:-none}"
fi
