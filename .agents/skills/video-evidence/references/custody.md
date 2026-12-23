# Custody and receipt

Run after a completed download, with the same `bundle "<KEY>"` as the download. Identity files
are the raw server bytes: `source.f<format_id>.*` per part when `format_id` holds `+`, else `source.<ext>`.

    cd "$W"; S="$B/.stage-media"; mkdir "$S"; I="$W/source.info.json"; fids=$(jq -r .format_id "$I")
    if [[ $fids == *+* ]]; then files=$(for f in ${fids//+/ }; do ls source.f"$f".* || exit 1; done) || fail media "a part of $fids is missing" "custody"; else files="source.$(jq -r .ext "$I")"; fi
    for F in $files; do err=$(ffmpeg -nostdin -v error "${FMT[@]}" -i "$F" -f null - 2>&1 | head -2 || true)
      if [ -n "$err" ]; then rm -f source.*; fail media "decode: $err" "ffmpeg -i $F -f null -"; fi; done
    jq -f "$A/receipt.jq" "$I" > "$S/receipt.json"
    jq -e -n --slurpfile i "$I" --slurpfile p "$B/probe/identity.json" '$i[0].id == $p[0].id' > /dev/null \
      || { rm -f source.*; fail media "the download's ID is not the probe's" "custody ID check"; }
    for F in $files; do
      sha=$(shasum -a 256 "$F" | cut -c1-64); dst="$ROOT/sha256/$sha.${F##*.}"
      if [ -e "$dst" ]; then echo "already held: $dst"
      else cp "$F" "$ROOT/sha256/.stage-$sha" && echo "$sha  $ROOT/sha256/.stage-$sha" | shasum -a 256 -c --status \
        && mv -n "$ROOT/sha256/.stage-$sha" "$dst"; fi
      echo "$sha  $F" >> "$S/SHA256SUMS"
    done
    if [ -e .cookies.tmp ]; then awk -F'\t' 'NF == 7 && length($7) >= 8 {print $7}' .cookies.tmp > .cookie-values
      if [ -s .cookie-values ] && grep -rlF -f .cookie-values "$S" "$B/probe"; then
        rm -rf "$S"; fail media "a cookie value was kept" "custody cookie check"; fi; fi
    mv "$S" "$B/media" && rm -rf "$W"

"already held" means the same bytes as an earlier source. A local file skips the download: check
`[ -f "$F" ] && [ ! -L "$F" ]` (if it fails, stop and ask; never use a link's target), decode-check and
hash it into `sha256/` the same way, list it as `source.<ext>`, use `bundle "local-<first 16 hex of its
SHA-256>"` and write `probe/identity.json` as `{"_type": "video", "id": "<16 hex>", "extractor_key": "local",
"webpage_url": "<origin the user gave, or unknown>"}`; only a local file has no receipt.

Backup (whenever `VIDEO_EVIDENCE_BACKUP` is set) after
the last stage and after every change to `claims.json`; the loop must print nothing:

    BK=${VIDEO_EVIDENCE_BACKUP:?set VIDEO_EVIDENCE_BACKUP to a second directory}; mkdir -p "$BK/sha256"
    rsync -a --ignore-existing "$ROOT/sha256/" "$BK/sha256/" && rsync -a "$ROOT/bundles" "$BK/"
    for r in "$ROOT" "$BK"; do for f in "$r"/sha256/*.*; do echo "$(basename "${f%.*}")  $f" | shasum -a 256 -c --status || echo "BAD $f"; done; done

Cookies: only a file the user supplied for this, only for Bilibili: after the probe,
`cp -- <file> "$W/.cookies.tmp"` (yt-dlp rewrites the copy), and in the Download block replace the `case` line's result
with `SRC=(--cookies .cookies.tmp -- "$URL")`. Never record its path. The custody block above refuses a stage
that holds one of its values (values under 8 characters are too common to test).

Retained subset (what `--restored` checks; research keeps less: research-round hypothesis.md), copied from `B` into an empty directory `R`;
then run the checker on `R` with `--restored` and the backup's `sha256/`:

    cd "$B"; mkdir -p "$W"; jq -r '.claims[].evidence.frames // [] | .[] | "\(.pts)\t\(.decoded_sha256)"' claims.json > "$W/keys"
    [ ! -f crops/crops.tsv ] || cut -f4,5 crops/crops.tsv >> "$W/keys"   # crop parents
    jq -r '.claims[].evidence.crops // [] | .[]' claims.json > "$W/crops"
    { ls probe/*.json media/receipt.json media/SHA256SUMS asr/*.json claims.json check.json frames/grid/grid.tsv crops/crops.tsv 2> /dev/null || true
      for d in frames/*/; do awk -F'\t' -v d="$d" 'NR == FNR {k[$0]; next} ($2 "\t" $3) in k {print d "grid.tsv"; print d $1}' "$W/keys" "${d}grid.tsv"; done
      [ ! -f crops/crops.tsv ] || awk -F'\t' 'NR == FNR {c[$1]; next} $2 in c {print "crops/" $1}' "$W/crops" crops/crops.tsv
    } | sort -u | rsync -a --files-from=- . "${R:?an empty directory}/"; rm -rf "$W"
