# Acquire

Needs `yt-dlp` with `yt-dlp-ejs` and `deno` (YouTube's JS solver), `ffmpeg`, `jq`, `curl` and `rsync` (frames also `magick`, notes
`pandoc`); the receipt records the yt-dlp version, and upgrading yt-dlp and yt-dlp-ejs (together) is the user's call.

## Name and dedupe before acquiring

`ID` is the bare platform ID: a YouTube video ID, a Bilibili BV ID (`<BV>_p<N>` for one part of a
multi-part video), a page's record ID taken from its URL before probing (a TradingView idea's), or for a
direct file `printf %s "${URL%%[?#]*}" | shasum -a 256 | cut -c1-16`. `<site>` is `youtube`, `bilibili`, `direct`,
`local` or a page's domain name in letters and digits (`tradingview`). `bundle "<site>-<ID>"` (env.sh) refuses anything outside
`[A-Za-z0-9_-]` and sets `KEY`, `W` and `B`. Search
every form a source has (IDs and a media file's name stem `STEM`), as fixed strings:

    for s in "$ID" ${STEM:+"$STEM"}; do ls -d -- "$ROOT"/bundles/*"$s"* 2>/dev/null || true
      grep -l -F -e "$s" -- "$ROOT"/bundles/*/media/receipt.json "$ROOT"/bundles/*/probe/page.json 2>/dev/null || true; done

and the ledger's evidence bundles: the `ledger_sql` tool, `SELECT bundle FROM evidence_bundle WHERE bundle LIKE
'%<ID>%'` with the ID written out.

If the ledger cannot be read, report `skipped: <its error line>` and go on.

## Probe and gate (metadata only)

    bundle "<site>-<ID>"; rm -rf "$W"; mkdir -p "$W" "$B"; cd "$W"; S="$B/.stage-probe"; mkdir "$S"
    yt-dlp --ignore-config --no-plugin-dirs --no-playlist -J -- "$URL" > probe.raw.json 2> probe.err || true
    jq -f "$A/identity.jq" probe.raw.json > "$S/identity.json" || true; [ -s "$S/identity.json" ] || rm "$S/identity.json"
    gate=$(jq -r 'if (._type == "video") and ((.live_status // "not_live") | IN("not_live", "was_live")) and ((.duration // 0) <= 5760)
      and ((.id | test("_p[0-9]+$") | not) or (.webpage_url | test("[?&]p=[0-9]+"))) then "true"
      else "refused: \(._type), \(.live_status), \(.duration) s" end' "$S/identity.json" 2>&1 || true)
    hosts=$(python3 -I "$A/check_bundle.py" --hosts probe.raw.json 2>&1 || true)
    if [ "$gate" != true ] || [ -n "$hosts" ]; then err=$(grep -m1 ERROR probe.err || true); rm -rf "$W"   # raw JSON goes
      fail probe "gate: ${gate:-no metadata} $hosts $err" "yt-dlp -J $URL"; fi
    mv "$S" "$B/probe"

More than 96 minutes fails the gate, as it would the checker. So does a playlist, channel or multi-part video:
list it (metadata only), pick one entry explicitly (Bilibili `?p=N`) and probe that; stop on live or upcoming. Never script repeated search, probe or API
calls (`412`), even over a fixed list or with pauses: probe one chosen entry per run.

    yt-dlp --ignore-config --no-plugin-dirs --yes-playlist --flat-playlist -I 1:50 -J -- "$URL" | jq -r '.entries[].url'

**Generic pages and direct files** (extractor `Generic` or `HTML5MediaEmbed`): the gate needs `check_bundle.py --hosts`
silent. These extractors know no author, time or duration (HTTP Last-Modified is not publication); the page's
own record gives them. `PAGE` is the page the user named, or for a direct file the page that links it, never a
media URL. A record's duration over 96 minutes stops too. Without exactly one record, they stay unknown and `not_truncated` reports `undeclared`.

    bundle "<site>-<ID>"; cd "$W"; curl -fsSL --proto '=https' --proto-redir '=https' --max-filesize 20M -o page.html -- "$PAGE"
    python3 -I "$A/page_record.py" page.html "$(jq -r .url probe.raw.json)" > page.tmp && mv page.tmp "$B/probe/page.json"

## Download

    cd "$W"; case $(jq -r .extractor_key "$B/probe/identity.json") in
      Generic | HTML5MediaEmbed) SRC=(--load-info-json probe.raw.json) ;; *) SRC=(-- "$URL") ;; esac
    if [[ $KEY == bilibili-* && -e .cookies.tmp ]]; then SRC=(--cookies .cookies.tmp "${SRC[@]}"); fi   # custody.md, Cookies
    ulimit -f 2097152; yt-dlp --ignore-config --no-plugin-dirs --no-playlist \
      -f '(b[height>=?720][protocol=https])/(bv[height>=720][protocol=https]+ba[protocol=https])' \
      -S 'res:1080,vcodec:avc,acodec:m4a' -k --fixup never --write-info-json \
      --max-filesize 2G --no-progress -o 'source.%(ext)s' "${SRC[@]}" > download.log 2>&1 || echo "ERROR: yt-dlp exit $?" >> download.log
    err=$(grep -m1 -E '^ERROR|larger than max-filesize' download.log || true); [ -z "$err" ] || fail media "$err" "yt-dlp (Download) $URL"

The selector is atomic: one progressive file of at least 720p, else a 720p+ video part plus an audio
part, else `Requested format is not available`; never the comma form `bv,ba`. `--fixup never` keeps
the server bytes and `-k` keeps the parts. `ulimit -f` (KiB) stops any file at 2 GiB, also a stream of
unknown length (`File too large`: stop). A generic download reads the probed formats, never the page again.
Before any rerun and after an interrupt (`pgrep -fl '[y]t-dlp|[f]fmpeg'`),
`rm -f source.* *.part *.ytdl` in `W` (yt-dlp reuses a file it holds; `probe.raw.json` stays). Then custody.md.
A generic source stopped before its download completed has lost `probe.raw.json` with `W`: rerun the
probe stage (`rm -rf "$B/probe"`, then probe and page record) before downloading.

## Failures (the line `fail` kept; to stop, `rm -rf "$W"`)

| Symptom | Action |
|---|---|
| YouTube `HTTP Error 403: Forbidden` | Rerun the same command at most twice, then ask the user. |
| `Got error: ... more expected`, `Read timed out`, `Giving up after 10 retries` | If yt-dlp still completed, custody's decode check decides. Otherwise, or when it fails, the CDN cut the transfer: clear `W` as above, wait a minute, rerun at most twice; then ask the user about the network path. |
| `Requested format is not available` | `-F` with the fixed flags. Only storyboards or m3u8: the JS solver or a PO token, ask the user. Every real format below 720p: stop. |
| YouTube `Sign in to confirm your age` | Stop: cookies are for Bilibili only. |
| `This video is unavailable`, `live stream recording is not available`, `only available for registered users` | Stop. |
| `Unsupported URL` after `Falling back on generic information extractor` | Stop: the page holds no video. |
| Bilibili `deleted or geo-restricted` | Stop: invalid ID or blocked region. |
| Bilibili `412`, `rate limit`, `Request is blocked` | Wait and rerun once; cookies or another network path need the user. |
| `Format(s) ... are missing; you have to become a premium member` | Ignore when 720p+ was selected. |
| `only the preview will be extracted`, `Only preview format` | The checker's `not_truncated` fails: not the source. |
| Checker `readable_json:asr/transcript.json`, `non-finite number at` a field it reads | The engine wrote it: report the line and stop; never edit the transcript. |
