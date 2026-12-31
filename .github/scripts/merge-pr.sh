#!/usr/bin/env bash
# Set a release's pull request to merge once its checks pass, wait for it and print the merged commit.
#   merge-pr.sh URL (--squash | --merge)
set -euo pipefail
gh pr merge "$1" --auto "$2" >&2
for _ in $(seq 180); do
  state="$(gh pr view "$1" --json state,mergeCommit --jq '.state + " " + (.mergeCommit.oid // "")')"
  case "$state" in
    MERGED\ *) echo "${state#MERGED }"; exit 0 ;;
    CLOSED\ *) echo "::error::$1 was closed without merging" >&2; exit 1 ;;
  esac
  sleep 60
done
echo "::error::$1 did not merge within three hours" >&2; exit 1
