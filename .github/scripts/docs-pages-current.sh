#!/usr/bin/env bash
# Prints true when GITHUB_SHA contains the latest commit on main that changes the documentation
# site, false when a later main commit changes it (that commit's own docs-pages run deploys it).
# The site's paths are docs-pages.yml's own on.push.paths, read with ci-paths.py. Needs a checkout
# with full history, run from its root.
set -euo pipefail

specs=$(python3 -c 'import runpy
selector = runpy.run_path(".github/scripts/ci-paths.py")
with open(".github/workflows/docs-pages.yml", encoding="utf-8") as source:
    print("\n".join(map(selector["pathspec"], selector["push_paths"](source.read()))))')
git fetch --quiet origin main
set -f  # the pathspecs are git's globs, not the shell's
IFS=$'\n'
newest=$(git log -1 --format=%H FETCH_HEAD -- $specs)
if git merge-base --is-ancestor "$newest" "$GITHUB_SHA"; then
  echo true
else
  echo false
fi
