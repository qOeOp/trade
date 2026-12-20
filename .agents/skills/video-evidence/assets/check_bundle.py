"""Recompute a video evidence bundle's identity bindings from its bytes; print JSON; exit 1 on any failed check.

usage: python3 -I check_bundle.py BUNDLE --media-dir DIR [--restored]
       python3 -I check_bundle.py --hosts PROBE_JSON
Writes nothing and imports nothing from this repository; needs ffmpeg and ffprobe on PATH. Layout and checks:
references/bundle.md of this skill. "checks" decide "ok" (identity and hash binding, recomputation from the bytes);
"flags" are ASR heuristics for a reader. --restored accepts grid rows whose uncited PNG was not retained (those
rows are still recomputed by sample). --hosts reads a generic extractor's `yt-dlp -J` output and prints each URL it
declares that is not HTTPS on port 443 to a public name (scheme://authority only); the probe gate needs it silent.
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import threading
import unicodedata
import zlib
from pathlib import Path
from typing import Any
from urllib.parse import unquote

TIMEOUT = 600  # seconds per subprocess
FF = ["-hide_banner", "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe"]
MEDIA = ["-format_whitelist", "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm"]  # before every media input: no concat, HLS, text
CONTAINERS = {"mov,mp4,m4a,3gp,3g2,mj2", "matroska,webm"}
CEILING = {"side": 8192, "bytes": 2 << 30, "seconds": 96 * 60}  # the largest source a bundle may hold
ASR = {"repo": "mlx-community/whisper-large-v3-mlx", "revision": "49e6aa286ad60c14352c404340ded53710378a11"}
ENGINE = {"mlx-whisper": "0.4.3", "mlx": "0.32.3", "mlx-metal": "0.32.3"}
NAME = r"[A-Za-z0-9_-][A-Za-z0-9_.-]*"
LAYOUT = re.compile(rf"probe/(identity|page)\.json|media/(receipt\.json|SHA256SUMS)|asr/(transcript|run)\.json|claims\.json"
                    rf"|note\.md|frames/{NAME}/({NAME}\.png|grid\.tsv)|crops/({NAME}\.png|crops\.tsv)|(probe|media|asr|crops|frames(/{NAME})?)/FAILED")
STAGES = ("probe", "media", "asr", "frames", "crops")
PNG_CHUNKS = {b"IHDR", b"PLTE", b"tRNS", b"sRGB", b"gAMA", b"cHRM", b"cICP", b"cLLI", b"mDCV", b"pHYs", b"sBIT", b"IDAT", b"IEND"}
PNG_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}  # by colour type
URL = re.compile(r"[a-z][a-z0-9+.-]*://[^\s\"'<>\\]+", re.I)
URL_SECRET = re.compile(r"[?&/;~,](ip|oi|mid|buvid|upsig|sig|signature|expires?|exp|hmac|token|policy|key-pair-id|acl|hdnts"
                        r"|jsessionid|vd_source|si|spm_id_from|session|auth)[=/~]|^[a-z0-9+.-]+://[^/?#]*@", re.I)
IPV4 = re.compile(r"(?<![\d.])((25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])")
HOME = re.compile(r"(?<![\w/.-])/(Users|home)/[^/\s\"]+")
FAILED_SECRET = re.compile(r"cookie:|set-cookie|authorization:", re.I)
SECRET_KEYS = {"http_headers", "cookies", "cookie", "set-cookie", "authorization"}
GENERIC = ("Generic", "HTML5MediaEmbed")  # extractors whose URLs the host rule covers
URL_HEAD = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*):(?://([^/?#]*))?")
PUBLIC_NAME = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z][a-z0-9-]*")
PRIVATE_NAME = re.compile(r"(^|\.)(localhost|local|lan|internal|test|invalid|home\.arpa)$")
EN = ("zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen"
      "|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|half|percent")
CN = "〇零二两三四五六七八九十百千万亿半俩仨廿卅壹贰叁肆伍陆柒捌玖拾佰仟"
NUMERAL = re.compile(rf"\d|[{CN}]|一[点十百千万亿个只根成倍半手块分秒小天日周月年次]|[十百千万亿]一|\b({EN})\b", re.I)
NUMBER_TOKEN = re.compile(rf"\d[\d.,:%]*|[{CN}一点]+|\b(?:{EN})\b", re.I)
BAD_SPAN = ("loops", "too_dense", "too_sparse", "empty_or_outside")
EXPLICITNESS = ("spoken", "visible_only", "inferred")
HEX64 = re.compile(r"[0-9a-f]{64}")
EXACT = re.compile(r"(-?\d+)\*(\d+)/(\d+)")
GEOMETRY = re.compile(r"(\d+)x(\d+)\+(\d+)\+(\d+)")
ISO_DURATION = re.compile(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?")
JSON_STEP = re.compile(r'\.([A-Za-z_]\w*)|\[(\d+)\]|\["([^"\\]*)"\]', re.A)
MISSING = object()


# ---------- Pure helpers: values in, values out ----------

def sha(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def exact(value):
    """'n*num/den' -> (n, num, den); None when malformed."""
    match = EXACT.fullmatch(str(value).strip())
    if not match or not int(match[2]) or not int(match[3]):
        return None
    return int(match[1]), int(match[2]), int(match[3])


def seconds(key):
    return key[0] * key[1] / key[2]


def children(value):
    """(key or index, child) pairs of a JSON object or array; none for a scalar."""
    if isinstance(value, dict):
        return list(value.items())
    return list(enumerate(value)) if isinstance(value, list) else []


def walk(value):
    """Every JSON object inside value, value first."""
    if isinstance(value, dict):
        yield value
    for _, child in children(value):
        yield from walk(child)


def nonfinite(value, path=()):
    """Paths (keys and list indexes) of every NaN or infinity inside value."""
    if isinstance(value, float) and not math.isfinite(value):
        yield path
    for key, child in children(value):
        yield from nonfinite(child, path + (key,))


def unread(path):
    """True for a transcript value no check reads, i.e. outside language, segments[].{start,end,text,compression_ratio,words}
    and words[].{word,start,end,probability}: whisper's avg_logprob, NaN for a segment it scored no token for, is one."""
    if not path or path[0] not in ("language", "segments"):
        return True
    if path[0] == "segments" and len(path) > 2 and path[2] not in ("start", "end", "text", "compression_ratio", "words"):
        return True
    return len(path) > 4 and path[0] == "segments" and path[2] == "words" and path[4] not in ("word", "start", "end", "probability")


def resolve(doc, path):
    """A jq-style path (.a.b[0]["c d"]) into doc; MISSING when it does not resolve."""
    steps = list(JSON_STEP.finditer(str(path)))
    if not steps or "".join(step[0] for step in steps) != path:
        return MISSING
    for step in steps:
        if step[2] is not None:
            index = int(step[2])
            doc = doc[index] if isinstance(doc, list) and index < len(doc) else MISSING
        else:
            key = step[1] if step[1] is not None else step[3]
            doc = doc[key] if isinstance(doc, dict) and key in doc else MISSING
        if doc is MISSING:
            return MISSING
    return doc


def bare(url):
    return unquote(re.sub(r"[?#].*", "", str(url)))


def declared_seconds(value):
    """A page's duration, seconds or ISO 8601 (PT5M32S); None when it is neither."""
    if number(value):
        return float(value)
    match = ISO_DURATION.fullmatch(str(value))
    if not match or not any(match.groups()):
        return None
    return sum(float(part or 0) * unit for part, unit in zip(match.groups(), (86400, 3600, 60, 1), strict=True))


def page_media(page, url):
    """(page record holds the media URL, the one duration declared beside it)."""
    held, found = False, set()
    for obj in walk(page):
        if url and any(isinstance(v, str) and bare(v) == bare(url) for v in obj.values()):
            held = True
            found |= {declared_seconds(obj[key]) for key in ("duration", "video_duration") if key in obj}
    return held, (found.pop() if len(found) == 1 else None)


def ascii_lower(text):
    return "".join(ch.lower() if ch.isascii() else ch for ch in text)


def refused_url(url):
    """The one host rule for generic pages: None for HTTPS on port 443 to a public name, else scheme://authority with
    any userinfo masked. Tabs, newlines and a trailing dot are removed first; a host whose last label does not start
    with a letter is an IP literal (0x7f.1, 127.1)."""
    url = re.sub(r"[\t\r\n]", "", str(url))
    head = URL_HEAD.match(url)
    scheme, authority = (head[1], head[2] or "") if head else (url, "")
    host = ascii_lower(re.sub(r":[0-9]*$", "", re.sub(r"^.*@", "", authority)).removesuffix("."))
    port_ok = not re.search(r":[0-9]*$", authority) or authority.endswith(":443")
    if (ascii_lower(scheme) == "https" and "@" not in authority and port_ok
            and PUBLIC_NAME.fullmatch(host) and not PRIVATE_NAME.search(host)):
        return None
    return f"{scheme}://{re.sub(r'^[^@]*@', 'USERINFO@', authority)}"


def refused_hosts(path):
    """--hosts: each URL a generic extractor's probe declares that the host rule refuses; any other probe gives none."""
    try:
        doc = json.loads(Path(path).read_text())
    except (OSError, ValueError, UnicodeDecodeError) as error:
        return [f"unreadable probe: {error}"[:200]]
    if not isinstance(doc, dict):
        return ["unreadable probe: not an object"]
    if doc.get("extractor_key") not in GENERIC:
        return []
    urls = [doc.get("webpage_url"), doc.get("url")]
    for key in ("formats", "requested_formats"):
        entries = doc.get(key)  # jq's .formats[]? walks an array or an object's values
        entries = list(entries.values()) if isinstance(entries, dict) else entries if isinstance(entries, list) else []
        if any(entry is not None and not isinstance(entry, dict) for entry in entries):
            return [f"unreadable probe: {key} holds a non-object"]
        urls += [entry.get("url") for entry in entries if entry]
    refused = (refused_url(url) for url in urls if isinstance(url, str))
    return [line for line in refused if line]


def leaks(text, doc=None, failed=False):
    """Signed or tokenized URLs, IP-bearing URLs, local home paths and secret keys; FAILED text also any IP or header."""
    hits = [url for url in URL.findall(text) if URL_SECRET.search(url) or IPV4.search(url)]
    hits += [match[0] for match in HOME.finditer(text)]
    if failed:
        hits += [match[0] for pattern in (FAILED_SECRET, IPV4) for match in pattern.finditer(text)]
    return hits + [key for obj in walk(doc or {}) for key in obj if key.casefold() in SECRET_KEYS]


def png_plain(path):
    """None when the PNG holds only an image: allowed chunks, little metadata, IDAT inflating to exactly the pixels."""
    raw = path.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR" or len(raw) < 33:
        return "not a PNG"
    width, height, depth, kind, _, _, interlace = struct.unpack(">IIBBBBB", raw[16:29])
    pos, idat, meta, chunk = 8, [], 0, b""
    while pos + 12 <= len(raw):
        length, chunk = struct.unpack(">I4s", raw[pos:pos + 8])
        if chunk not in PNG_CHUNKS or pos + 12 + length > len(raw):
            return f"chunk {chunk!r}"
        if chunk == b"IDAT":
            idat.append(raw[pos + 8:pos + 8 + length])
        else:
            meta += length
        pos += 12 + length
    channels = PNG_CHANNELS.get(kind)
    in_ceiling = 0 < width <= CEILING["side"] and 0 < height <= CEILING["side"]
    if chunk != b"IEND" or pos != len(raw) or meta > 4096 or not channels or interlace or not in_ceiling:
        return "chunk layout"
    size, inflate = height * (1 + (width * channels * depth + 7) // 8), zlib.decompressobj()
    try:
        pixels = inflate.decompress(b"".join(idat), size + 1)
    except zlib.error as error:
        return str(error)
    return None if len(pixels) == size and inflate.eof and not inflate.unused_data else "IDAT is not exactly the image"


def framehash_rows(text):
    return [row.replace(" ", "").split(",") for row in text.splitlines() if row and not row.startswith("#")]


def whisper_argv(language):
    """The argv transcribe.md runs, as run.json records it; the reviewer reruns this, never the recorded one."""
    return ["mlx_whisper", "audio.wav", "--model", f"{ASR['repo']}@{ASR['revision']}", "--language", str(language),
            "--task", "transcribe", "--temperature", "0", "--condition-on-previous-text", "False", "--word-timestamps",
            "True", "--output-format", "json", "--output-dir", ".", "--output-name", "transcript", "--verbose", "False"]


def whisper_segment(segment):
    words = segment.get("words") if isinstance(segment, dict) else None
    return (isinstance(words, list) and number(segment.get("start")) and number(segment.get("end"))
            and isinstance(segment.get("text"), str) and number(segment.get("compression_ratio"))
            and all(isinstance(w, dict) and isinstance(w.get("word"), str) and number(w.get("start"))
                    and number(w.get("end")) and number(w.get("probability")) for w in words))


def asr_schema(doc):
    """Name the transcript schema; never default a missing key. Whisper: compression_ratio and words on every segment."""
    segments = doc.get("segments")
    return "whisper" if isinstance(segments, list) and segments and all(map(whisper_segment, segments)) else None


def letters(text):
    return len(re.sub(r"\s", "", text))


def segment_id(index):
    return f"E{index + 1:03d}"


def spoken_numbers(text):
    """The number tokens of a segment; 一 counts only before a unit."""
    return [token[0] for token in NUMBER_TOKEN.finditer(text)
            if NUMERAL.search(token[0]) or NUMERAL.match(text, token.start(), token.end() + 1)]


def asr_flags(segments, duration):
    words = [word for segment in segments for word in segment["words"]]
    span = [segment["end"] - segment["start"] for segment in segments]
    size = [letters(segment["text"]) for segment in segments]
    text = [segment["text"] for segment in segments]
    every = range(len(segments))
    flags = {
        "tail_gap_s": round(duration - max((word["end"] for word in words), default=0), 2),
        "gaps_over_3s": [[a["end"], b["start"]] for a, b in zip(words, words[1:], strict=False) if b["start"] - a["end"] > 3],
        "loops": [i for i in every if segments[i]["compression_ratio"] > 2.4],
        "repeats": [i for i in range(2, len(segments)) if size[i] >= 2 and text[i] == text[i - 1] == text[i - 2]],
        "too_dense": [i for i in every if size[i] >= 6 and size[i] / max(span[i], 0.1) > 20],
        "too_sparse": [i for i in every if span[i] > 8 and size[i] / span[i] < 1.5],
        "empty_or_outside": [i for i in every if size[i] == 0 or segments[i]["end"] <= segments[i]["start"]
                             or segments[i]["end"] > duration + 0.5],
        "numbers_to_verify": [[segment_id(i), segments[i]["start"], spoken_numbers(text[i])] for i in every
                              if NUMERAL.search(text[i])],
    }
    for key in BAD_SPAN + ("repeats",):
        flags[key] = [segment_id(i) for i in flags[key]]
    return flags


def norm(text):
    """NFKC and casefold; keeps letters, digits and the signs that change a number (12.5, -5, 12%, 1,000, 4:30)."""
    text, kept = unicodedata.normalize("NFKC", str(text)).casefold(), []
    for i, ch in enumerate(text):
        before, after = text[i - 1:i].isdigit(), text[i + 1:i + 2].isdigit()
        if (ch.isalnum() and ch != "_") or (ch in ".,:/" and before and after) or (ch in "+-" and after) or (ch == "%" and before):
            kept.append(ch)
    return "".join(kept)


def numbers(text):
    """Whole numbers, normalized: Arabic decimals (trailing fractional zeros dropped, so 506.0 is 506; a % is kept,
    so 12% is not 12), Chinese-numeral runs, English number words."""
    tokens = (norm(t) for t in NUMBER_TOKEN.findall(unicodedata.normalize("NFKC", str(text))) if NUMERAL.search(t))
    return {re.sub(r"^(\d+)(?:\.0+|(\.\d*?[1-9])0+)(%?)$", r"\1\2\3", t) for t in tokens}


def quoted(quote, texts):
    """The quote lies in the joined texts without cutting a number: each of its numbers is a whole number of one
    text, and a digit at either end never continues into a digit or separator of the same text (52.8 is not 2.8)."""
    q, parts = norm(quote), [norm(t) for t in texts]
    joined, bounds = "".join(parts), {sum(map(len, parts[:k])) for k in range(len(parts) + 1)}

    def cuts(inner, outer, at):
        return at not in bounds and inner.isdigit() and (outer.isdigit() or outer in ".,:/")

    def clean(at):
        end = at + len(q)
        return not cuts(q[0], joined[at - 1:at], at) and not cuts(q[-1], joined[end:end + 1], end)

    hits = [at for at in range(len(joined) - len(q) + 1) if q and joined.startswith(q, at)]
    return numbers(quote) <= set().union(*map(numbers, texts)) and any(map(clean, hits))


def runs_of(indexes):
    """Sorted segment indexes cut into runs of consecutive ones: a quote lies inside one run, in transcript order."""
    runs = []
    for j in sorted(set(indexes)):
        if runs and runs[-1][-1] == j - 1:
            runs[-1].append(j)
        else:
            runs.append([j])
    return runs


def listed(doc, key):
    return doc.get(key) if isinstance(doc.get(key), list) else []


# ---------- The checker: one bundle, one report ----------

class Checker:
    def __init__(self, bundle, media_dir, restored):
        self.bundle, self.media_dir, self.restored = bundle, media_dir, restored
        self.report: dict[str, Any] = {"checks": [], "flags": {}, "stages": {}}
        self.packet_cache = {}

    def check(self, stage, name, ok, detail=None):
        self.report["checks"].append({"stage": stage, "check": name, "ok": bool(ok), **({"detail": detail} if detail else {})})
        return bool(ok)

    def rel(self, path):
        return path.relative_to(self.bundle).as_posix()

    # ----- tools -----

    def run(self, cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT).stdout
        except subprocess.TimeoutExpired:
            self.check("checker", "deadline:" + cmd[0], False, f"{TIMEOUT} s")
        except OSError as error:
            self.check("checker", "tool:" + cmd[0], False, str(error)[:200])
        return ""

    def run_json(self, cmd):
        try:
            return json.loads(self.run(cmd) or "{}")
        except ValueError:
            return {}

    def probe(self, path):
        return self.run_json(["ffprobe", *FF[2:], *MEDIA, "-show_entries", "format=format_name:stream=codec_type,width,height"
                              ":stream_disposition=attached_pic", "-of", "json", str(path)])

    def packets(self, path, stream):
        """((num, den) time base, pts of every packet the demuxer keeps) for stream, e.g. 'v:0'."""
        if (path, stream) not in self.packet_cache:
            doc = self.run_json(["ffprobe", *FF[2:], *MEDIA, "-select_streams", stream, "-show_entries",
                                 "stream=time_base:packet=pts,flags", "-of", "json", str(path)])
            base = re.fullmatch(r"(\d+)/(\d+)", str((doc.get("streams") or [{}])[0].get("time_base")))
            pts = [p["pts"] for p in doc.get("packets", []) if isinstance(p.get("pts"), int) and "D" not in str(p.get("flags"))]
            time_base = (int(base[1]), int(base[2])) if base and int(base[2]) else None
            self.packet_cache[path, stream] = time_base, pts
        return self.packet_cache[path, stream]

    def last_packet(self, path, stream):
        time_base, pts = self.packets(path, stream)
        return max(pts) * time_base[0] / time_base[1] if time_base and pts else None

    def frame_hashes(self, path, key, geometries):
        """One decode at key: [decoded-frame hash, its rgb24 hash, rgb24 hash per crop]; None if no frame has that pts."""
        select = f"select='gte(t\\,{seconds(key) - 0.0005:.6f})',trim=end_frame=1"
        chains = [f"[0:v:0]{select}[o0]", f"[0:v:0]{select},format=rgb24[o1]"]  # separate chains keep the decoder's format
        chains += [f"[0:v:0]{select},format=rgb24,crop={w}:{h}:{x}:{y}[o{i + 2}]" for i, (w, h, x, y) in enumerate(geometries)]
        maps = [arg for i in range(len(chains)) for arg in ("-map", f"[o{i}]")]
        text = self.run(["ffmpeg", *FF, "-ss", f"{max(0.0, seconds(key) - 1):.6f}", "-t", "2", "-copyts", *MEDIA, "-i", str(path),
                         "-an", "-filter_complex", ";".join(chains), *maps, "-fps_mode", "passthrough", "-enc_time_base", "demux",
                         "-c:v", "rawvideo", "-f", "framehash", "-hash", "sha256", "-"])
        base = re.search(r"#tb 0: (\d+)/(\d+)", text)
        rows = {int(row[0]): row for row in framehash_rows(text)}
        if not base or 0 not in rows or int(rows[0][2]) * int(base[1]) * key[2] != key[0] * key[1] * int(base[2]):
            return None
        return [rows[i][5] if i in rows else None for i in range(len(chains))]

    def png_rgb(self, path):
        rows = framehash_rows(self.run(["ffmpeg", *FF, "-f", "png_pipe", "-i", str(path), "-map", "0:v:0", "-pix_fmt", "rgb24",
                                        "-c:v", "rawvideo", "-f", "framehash", "-hash", "sha256", "-"]))
        return rows[0][5] if len(rows) == 1 else None

    def pcm(self, path):
        """SHA-256 and seconds of the 16 kHz mono s16le PCM that the ASR recipe feeds the engine, streamed."""
        proc = subprocess.Popen(["ffmpeg", *FF, *MEDIA, "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        timer, digest, size = threading.Timer(TIMEOUT, proc.kill), hashlib.sha256(), 0
        timer.start()
        for block in iter(lambda: proc.stdout.read(1 << 20), b""):
            digest.update(block)
            size += len(block)
        proc.wait()
        timer.cancel()
        if proc.returncode != 0:
            self.check("asr", "pcm_decoded", False, f"ffmpeg exit {proc.returncode} (killed after {TIMEOUT} s if negative)")
            return None, 0.0
        return digest.hexdigest(), size / 32000

    def load(self, path, tolerate=None):
        """Strict JSON: duplicate keys and non-finite numbers are refused, except at paths tolerate() accepts (counted in flags)."""
        def pairs(items):
            if len({key for key, _ in items}) != len(items):
                raise ValueError("duplicate key")
            return dict(items)
        try:
            value = json.loads(path.read_text(), object_pairs_hook=pairs)
            if not isinstance(value, dict):
                raise ValueError("not an object")
            bad = list(nonfinite(value))
            for where in bad:
                if not (tolerate and tolerate(where)):
                    raise ValueError("non-finite number at " + "".join(f"[{k}]" if isinstance(k, int) else f".{k}" for k in where))
            counts = {}
            for where in bad:
                key = next(k for k in reversed(where) if isinstance(k, str))
                counts[key] = counts.get(key, 0) + 1
            if counts:
                self.report["flags"]["non_finite_unread"] = counts
            return value
        except (OSError, ValueError, UnicodeDecodeError) as error:
            self.check("bundle", f"readable_json:{self.rel(path)}", False, str(error)[:200])
            return {}

    # ----- the bundle's files -----

    def layout_checks(self):
        """Regular files only, stages, and the layout allowlist: strict JSON, plain PNG or UTF-8 text, nothing else.
        Returns (files, parsed JSON documents by path), or None when a link or FIFO could redirect every read."""
        b = self.bundle
        entries = [Path(root, name) for root, dirs, names in os.walk(b) for name in dirs + names]  # never follows a link
        special = [self.rel(p) for p in entries if not (stat.S_ISDIR(p.lstat().st_mode) or stat.S_ISREG(p.lstat().st_mode))]
        if not self.check("bundle", "regular_files_only", not special, special):
            return None
        files = sorted(p for p in entries if p.is_file() and self.rel(p) != "check.json")
        for stage in STAGES:
            failed = b / stage / "FAILED"
            if failed.exists():
                self.report["stages"][stage] = "failed: " + " ".join(failed.read_text(errors="replace").split())[:300]
            else:
                self.report["stages"][stage] = "present" if (b / stage).is_dir() else "absent"
        self.check("bundle", "no_incomplete_stage", not list(b.glob(".stage*")), [p.name for p in b.glob(".stage*")])
        docs = {}
        for p in files:
            rel = self.rel(p)
            if not self.check("bundle", "layout:" + rel, LAYOUT.fullmatch(rel)) or p.stat().st_size >= 8 << 20:
                continue
            if p.suffix == ".json":
                docs[rel] = self.load(p, unread if rel == "asr/transcript.json" else None)
            elif p.suffix == ".png":
                problem = png_plain(p)
                self.check("bundle", "png_plain:" + rel, not problem, problem)
            else:
                raw = p.read_bytes()
                self.check("bundle", "text_file:" + rel, b"\0" not in raw and not raw.decode("utf-8", "replace").count("\ufffd"))
        return files, docs

    def probe_checks(self, files, docs):
        """No signed URL or secret in kept text; the identity names one finite video; generic pages pass the host rule."""
        kept = sorted(r for r in docs if r.startswith(("probe/", "media/")) or r in ("asr/run.json", "claims.json"))
        kept += sorted(self.rel(p) for p in files if p.name == "FAILED")
        for rel in kept:
            hit = leaks((self.bundle / rel).read_text(errors="replace"), docs.get(rel), rel.endswith("FAILED"))
            self.check("probe", f"no_signed_url_or_cookie:{rel}", not hit, hit[:3])
        ident = docs.get("probe/identity.json")
        if not self.check("probe", "identity_present", ident is not None, "probe/identity.json"):
            return
        self.check("probe", "identity_keys", all(ident.get(k) for k in ("id", "webpage_url", "extractor_key")))
        one_part = not re.search(r"_p\d+$", str(ident.get("id"))) or re.search(r"[?&]p=\d+", str(ident.get("webpage_url")))
        self.check("probe", "single_finite_video", ident.get("_type", "video") == "video"
                   and ident.get("live_status") in (None, "not_live", "was_live") and one_part)
        if ident.get("extractor_key") in GENERIC:
            urls = [ident.get("webpage_url"), (docs.get("media/receipt.json") or {}).get("media_url")]
            self.check("probe", "public_https_host", all(refused_url(u) is None for u in urls if u), "HTTPS on 443 to a public name")

    # ----- media -----

    def media_checks(self, docs):
        """Identity files listed in SHA256SUMS: bytes, container, streams, ceilings, completeness and declared size.
        Returns (video identity files, audio-bearing ones, every listed digest)."""
        ident, receipt, page = (docs.get(k) for k in ("probe/identity.json", "media/receipt.json", "probe/page.json"))
        sums = self.bundle / "media/SHA256SUMS"
        if sums.is_file() and (ident or {}).get("extractor_key") != "local":
            self.check("media", "receipt_present", receipt is not None, "media/receipt.json (only a local file has none)")
        if receipt is not None and ident is not None:
            self.check("media", "receipt_matches_probe", receipt.get("id") == ident.get("id"))
        requested = (receipt or {}).get("requested_formats") or [receipt or {}]
        formats = {str(f.get("format_id")): f for f in requested if isinstance(f, dict)}
        declared = (ident or {}).get("duration")
        if page is not None and receipt is not None:  # a generic page or direct file: duration from the page record
            held, found = page_media(page, receipt.get("media_url"))
            self.check("media", "page_holds_media", held, "probe/page.json holds media/receipt.json media_url")
            declared = declared if number(declared) else found
        videos, audios, digests = {}, {}, set()
        for line in sums.read_text().splitlines() if sums.is_file() else []:
            digest, _, name = line.partition("  ")
            if not self.check("media", "sums_line", HEX64.fullmatch(digest) and re.fullmatch(NAME, name), line[:120]):
                continue
            digests.add(digest)
            path = self.media_dir / f"{digest}{Path(name).suffix}"
            self.media_file_checks(name, digest, path, receipt, formats, declared, videos, audios)
        return videos, audios, digests

    def media_file_checks(self, name, digest, path, receipt, formats, declared, videos, audios):
        if not self.check("media", "present:" + name, path.is_file() and not path.is_symlink(), path.name):
            return
        self.check("media", "sha256:" + name, sha(path) == digest)
        self.check("media", "max_bytes:" + name, path.stat().st_size <= CEILING["bytes"], path.stat().st_size)
        info = self.probe(path)
        kind = info.get("format", {}).get("format_name")
        if not self.check("media", "container:" + name, kind in CONTAINERS, kind):
            return  # never decode anything else (concat, hls, text)
        streams = info.get("streams", [])
        vids = [s for s in streams if s.get("codec_type") == "video"]
        auds = [s for s in streams if s.get("codec_type") == "audio"]
        self.check("media", "one_stream_per_kind:" + name, len(vids) <= 1 and len(auds) <= 1, f"{len(vids)} video, {len(auds)} audio")
        real = [s for s in vids[:1] if not (s.get("disposition") or {}).get("attached_pic")]  # what [0:v:0] decodes
        if real:
            w, h = real[0].get("width") or 0, real[0].get("height") or 0
            self.check("media", "max_side_pixels:" + name, 0 < w <= CEILING["side"] and 0 < h <= CEILING["side"], f"{w}x{h}")
            self.check("media", "hd_floor:" + name, min(w, h) >= 720 and w * h >= 1280 * 720, f"{w}x{h}")
            videos[digest] = path
        if auds:
            audios[digest] = path
        end = self.last_packet(path, "v:0" if real else "a:0")  # the last packet the demuxer reaches, not the header
        self.check("media", "duration_ceiling:" + name, end is not None and end <= CEILING["seconds"], end)
        if receipt is None:
            return  # a local file: nothing was downloaded or declared
        self.check("media", "not_truncated:" + name, number(declared) and end is not None and end >= declared - 1,
                   f"last packet {end} vs {declared if number(declared) else 'undeclared'}")
        named = re.fullmatch(r"source\.f([^.]+)\.[^.]+", name)
        fid = named[1] if named else str(receipt.get("format_id"))
        if self.check("media", "format_known:" + name, fid in formats, fid) and number(formats[fid].get("filesize")):
            size = path.stat().st_size
            self.check("media", "exact_size:" + name, size == formats[fid]["filesize"], f"{size} vs {formats[fid]['filesize']}")

    # ----- ASR -----

    def asr_checks(self, docs, audios):
        """The transcript's input is the bundle's audio identity file; returns (segments, indexes flagged unreadable)."""
        doc, run_doc = docs.get("asr/transcript.json") or {}, docs.get("asr/run.json") or {}
        schema = asr_schema(doc)
        self.check("asr", "schema_known", schema, "whisper keys (segments with compression_ratio, words with word/probability)")
        segments = doc["segments"] if schema else []
        self.check("asr", "transcript_nonempty", doc.get("language") and segments)
        model = run_doc.get("model") if isinstance(run_doc.get("model"), dict) else {}
        versions = run_doc.get("versions") if isinstance(run_doc.get("versions"), dict) else {}
        lang = run_doc.get("detected_language") if isinstance(run_doc.get("detected_language"), str) else ""
        self.check("asr", "run_identity", HEX64.fullmatch(str(run_doc.get("pcm_sha256"))) and lang
                   and isinstance(run_doc.get("argv"), list) and all(model.get(k) for k in ("repo", "revision", "weights_sha256")))
        self.check("asr", "engine_pinned", {k: model.get(k) for k in ASR} == ASR and {k: versions.get(k) for k in ENGINE} == ENGINE,
                   f"{model.get('repo')}@{model.get('revision')}, " + ", ".join(f"{k} {versions.get(k)}" for k in ENGINE))
        self.check("asr", "argv_is_recipe", run_doc.get("argv") == whisper_argv(lang), "transcribe.md argv with detected_language")
        self.check("asr", "detected_language", lang == doc.get("language"), f"{lang} detected vs {doc.get('language')} transcribed")
        if not self.check("asr", "input_is_audio_identity_file", len(audios) == 1, f"{len(audios)} audio-bearing identity files"):
            return segments, set()
        pcm_sha, length = self.pcm(next(iter(audios.values())))  # recompute the ASR input from the identity file
        self.check("asr", "pcm_recomputed", pcm_sha and pcm_sha == run_doc.get("pcm_sha256"), f"{length:.3f} s")
        if schema != "whisper" or not pcm_sha:
            return segments, set()
        flags = asr_flags(segments, length)
        self.report["flags"].update(flags)
        return segments, {int(e[1:]) - 1 for key in BAD_SPAN for e in flags[key]}

    # ----- frames and crops -----

    def frame_rows(self, vsha, videos):
        """frames/<dir>/grid.tsv rows: (n, num, den) -> {decoded, pngs, where}."""
        rows, dirs = {}, sorted(d for d in self.bundle.glob("frames/*") if d.is_dir())
        if dirs:  # a bundle checked after its media or asr stage has no frames yet
            self.check("frames", "has_grid", (self.bundle / "frames/grid").is_dir(), "frames/grid, the coverage grid")
        for d in dirs:
            tsv = d / "grid.tsv"
            grid = [row.split("\t") for row in tsv.read_text().splitlines() if row] if tsv.is_file() else []
            self.check("frames", "has_grid_tsv:" + d.name, grid)
            for row in grid:
                self.grid_row(d, row, rows)
            self.check("frames", "pngs_have_rows:" + d.name, all(p.name in {row[0] for row in grid} for p in d.glob("*.png")))
            keys = [key for key in (exact(row[1]) for row in grid if len(row) == 4) if key]
            if d.name == "grid" and keys:
                self.grid_coverage(videos[vsha], keys)
        return rows

    def grid_row(self, d, row, rows):
        key, where = exact(row[1]) if len(row) == 4 else None, f"{d.name}/{row[0]}"
        if not self.check("frames", "row_shape:" + where, key and re.fullmatch(NAME + r"\.png", row[0])
                          and HEX64.fullmatch(row[2]) and HEX64.fullmatch(row[3])):
            return
        if key in rows:  # the same frame listed in two directories must agree
            self.check("frames", "rows_agree:" + where, rows[key]["decoded"] == row[2], rows[key]["where"])
        entry = rows.setdefault(key, {"decoded": row[2], "pngs": [], "where": where})
        if (d / row[0]).is_file():
            if self.check("frames", "png_sha256:" + where, sha(d / row[0]) == row[3]):
                entry["pngs"].append(d / row[0])
        elif not self.restored:
            self.check("frames", "png_present:" + where, False)

    def grid_coverage(self, video, keys):
        """The coverage grid keeps the last frame and a row in every 6 s the video's packets reach."""
        tail = self.last_packet(video, "v:0")
        self.check("frames", "tail_frame_kept", tail is not None and max(map(seconds, keys)) >= tail - 1e-3, f"last packet {tail}")
        time_base, pts = self.packets(video, "v:0")
        if time_base:
            num, den = time_base
            missing = sorted({p * num // (den * 6) for p in pts if p >= 0} - {n * kn // (kd * 6) for n, kn, kd in keys})
        else:
            missing = [0]
        self.check("frames", "grid_covers_6s", not missing, missing and f"no row in the 6 s from {missing[0] * 6} s ({len(missing)} such)")

    def crop_rows(self, vsha, rows):
        """crops/crops.tsv: file, SHA-256, parent media, parent n*num/den, parent decoded SHA-256, WxH+X+Y (unscaled).
        Returns (crop SHA-256 -> (parent key, file or None), parent key -> [(geometry, crop SHA-256)])."""
        crops, need, tsv = {}, {}, self.bundle / "crops/crops.tsv"
        for line in tsv.read_text().splitlines() if tsv.is_file() else []:
            row = line.split("\t")
            key, geometry = (exact(row[3]), GEOMETRY.fullmatch(row[5])) if len(row) == 6 else (None, None)
            if not self.check("crops", "row_shape:" + row[0], key and geometry and HEX64.fullmatch(row[1])
                              and re.fullmatch(NAME + r"\.png", row[0])):
                continue
            path = self.bundle / "crops" / row[0]
            crops[row[1]] = (key, path if path.is_file() else None)
            if crops[row[1]][1] or not self.restored:
                self.check("crops", "crop_sha256:" + row[0], crops[row[1]][1] and sha(path) == row[1])
            if self.check("crops", "parent_is_frame:" + row[0], row[2] == vsha and key in rows and rows[key]["decoded"] == row[4]):
                need.setdefault(key, []).append((tuple(int(g) for g in geometry.groups()), row[1]))
        return crops, need

    # ----- claims -----

    def claims_checks(self, docs, segments, bad, rows, crops, vsha):
        """claims.json {transcript_sha256, claims[]}: claim i is C<i+1>. Returns the frame keys the claims cite."""
        cited, groups = set(), {}
        if not (self.bundle / "claims.json").exists():
            return cited
        top, page = docs.get("claims.json") or {}, docs.get("probe/page.json")
        self.check("cite", "claims_have_media", (self.bundle / "media/SHA256SUMS").is_file(), "claims cite a bundle whose media is listed")
        transcript = self.bundle / "asr/transcript.json"
        binding = {"transcript": sha(transcript) if transcript.exists() else None,
                   "page": sha(self.bundle / "probe/page.json") if page is not None else None,
                   "top": top, "page_doc": page, "segments": segments, "bad": bad, "rows": rows, "crops": crops, "vsha": vsha}
        for i, claim in enumerate(listed(top, "claims")):
            where = f"C{i + 1}"
            cited |= self.claim_checks(where, claim if isinstance(claim, dict) else {}, binding)
            if isinstance(claim, dict) and claim.get("exclusive_group") is not None:
                groups.setdefault(str(claim["exclusive_group"]), []).append(where)
        for name, members in sorted(groups.items()):
            self.check("cite", "exclusive_group:" + name, len(members) >= 2, members)
        return cited

    def claim_checks(self, where, claim, binding):
        """One claim's evidence: segments, sidecars, frames and crops that exist and bind, quotes and numbers they carry."""
        segments, rows, crops, vsha = binding["segments"], binding["rows"], binding["crops"], binding["vsha"]
        evidence = claim.get("evidence") if isinstance(claim.get("evidence"), dict) else {}
        named, frames, cut, side = (listed(evidence, k) for k in ("segments", "frames", "crops", "sidecars"))
        ids = [int(e[1:]) - 1 for e in named if re.fullmatch(r"E\d+", str(e))]
        self.check("cite", "segments_exist:" + where, len(ids) == len(named) and all(0 <= j < len(segments) for j in ids))
        if ids:
            self.check("cite", "transcript_bound:" + where, binding["top"].get("transcript_sha256") == binding["transcript"])
        self.check("cite", "has_evidence:" + where, ids or frames or cut or side)
        values = [resolve(binding["page_doc"], s.get("json_path")) if isinstance(s, dict) and s.get("sha256") == binding["page"]
                  else MISSING for s in side]
        self.check("cite", "sidecars_resolve:" + where, MISSING not in values, "{sha256 of probe/page.json, json_path that resolves}")
        cited, pts = set(), []
        for f in frames:
            key = exact(f.get("pts")) if isinstance(f, dict) else None
            label = f.get("pts") if isinstance(f, dict) else f
            if self.check("cite", f"frame_tuple:{where}:{label}",
                          key and f.get("media_sha256") == vsha and key in rows and rows[key]["decoded"] == f.get("decoded_sha256"),
                          "must be a {media_sha256, pts, decoded_sha256} row of a frames/*/grid.tsv"):
                cited.add(key)
                pts.append(seconds(key))
        if self.check("cite", "crops_exist:" + where, all(x in crops and crops[x][1] for x in cut)):
            pts += [seconds(crops[x][0]) for x in cut]
        spans, mode = [segments[j] for j in sorted(set(ids)) if 0 <= j < len(segments)], claim.get("explicitness")
        self.check("cite", "explicitness:" + where, mode in EXPLICITNESS and (mode != "spoken" or ids)
                   and (mode != "visible_only" or frames or cut or side), mode)
        lo, hi = (min(s["start"] for s in spans) - 0.5, max(s["end"] for s in spans) + 0.5) if spans else (None, None)
        inside = [p for p in pts if spans and lo <= p <= hi]
        if mode != "visible_only" and pts:
            self.check("cite", "frame_in_cited_span:" + where, spans and len(inside) == len(pts), f"span {lo}..{hi}, frames {pts}")
        if claim.get("quote"):
            self.check("cite", "quote_in_segments:" + where, any(quoted(claim["quote"], [segments[j]["text"] for j in run])
                                                                 for run in runs_of(ids) if all(0 <= j < len(segments) for j in run)))
        spoken = "".join(s["text"] for s in spans)
        value = "" if claim.get("value") is None else str(claim["value"])
        if NUMERAL.search(f"{claim.get('quote') or spoken} {value}"):
            by_frame = pts if mode == "visible_only" else inside
            self.check("cite", "number_has_frame_or_label:" + where, by_frame or side or claim.get("asr_only") is True,
                       "an in-span frame or crop, a page sidecar, or asr_only")
            tokens = numbers(value)
            if tokens and not by_frame:  # no picture confirms it: each number is a whole number of the speech or page data
                texts = [json.dumps(v, ensure_ascii=False) for v in values if v is not MISSING]
                texts += [s["text"] for s in spans] if claim.get("asr_only") is True else []
                self.check("cite", "value_in_evidence:" + where, tokens <= set().union(*map(numbers, texts)), value)
        flagged = sorted(binding["bad"] & set(ids))
        if flagged:
            self.check("cite", "flagged_span_limited:" + where, claim.get("limitations"),
                       f"{[segment_id(j) for j in flagged]} are flagged; record a limitation")
        return cited

    # ----- recomputation from the media -----

    def recompute_frames(self, vsha, videos, rows, crops, crop_need, cited):
        """Decode every cited or cropped frame, the first and last grid rows and 3 rows sampled from the media hash."""
        for key in sorted(cited | set(crop_need)):
            self.check("frames", f"png_present:cited@{key[0]}*{key[1]}/{key[2]}", rows[key]["pngs"], rows[key]["where"])
        must = cited | set(crop_need)
        if rows:
            keys = sorted(rows, key=seconds)
            grid = [k for k in keys if rows[k]["where"].startswith("grid/")] or keys
            must |= {grid[0], grid[-1]} | {keys[int(vsha[8 * i:8 * i + 8], 16) % len(keys)] for i in range(3)}
        for key in sorted(must):
            need = crop_need.get(key, [])
            got = self.frame_hashes(videos[vsha], key, [geometry for geometry, _ in need])
            self.check("frames", f"recomputed:{vsha[:12]}@{key[0]}*{key[1]}/{key[2]}", got and got[0] == rows[key]["decoded"],
                       rows[key]["where"])
            for png in rows[key]["pngs"]:
                self.check("frames", f"png_pixels:{png.parent.name}/{png.name}", got and self.png_rgb(png) == got[1])
            for i, (_, crop_sha) in enumerate(need):
                if crops[crop_sha][1]:
                    self.check("crops", "crop_pixels:" + crops[crop_sha][1].name, got and self.png_rgb(crops[crop_sha][1]) == got[i + 2])

    def run_all(self):
        layout = self.layout_checks()
        if layout is None:
            return  # a link or FIFO could redirect or block every read below
        files, docs = layout
        self.probe_checks(files, docs)
        videos, audios, digests = self.media_checks(docs)
        has_transcript = (self.bundle / "asr/transcript.json").exists()
        segments, bad = self.asr_checks(docs, audios) if has_transcript else ([], set())
        vsha = next(iter(videos)) if len(videos) == 1 else None  # frames bind to the bundle's single video identity file
        if any(d.is_dir() for d in self.bundle.glob("frames/*")):
            self.check("frames", "bound_to_video_identity", vsha, f"{len(videos)} video identity files in SHA256SUMS")
        rows = self.frame_rows(vsha, videos) if vsha else {}
        crops, crop_need = self.crop_rows(vsha, rows)
        cited = self.claims_checks(docs, segments, bad, rows, crops, vsha)
        self.recompute_frames(vsha, videos, rows, crops, crop_need, cited)
        self.report["files"] = [{"path": self.rel(p), "sha256": sha(p), "bytes": p.stat().st_size} for p in files]
        big = [f["path"] for f in self.report["files"] if f["sha256"] in digests or f["bytes"] >= 8 << 20]
        self.check("retain", "no_media_or_large_file_in_bundle", not big, big)


def main():
    class Args(argparse.ArgumentParser):
        def error(self, message):
            print(json.dumps({"ok": False, "checks": [{"stage": "checker", "check": "usage", "ok": False, "detail": message}]}))
            sys.exit(2)
    parser = Args(description=__doc__.split("\n")[0])
    parser.add_argument("bundle", type=Path, nargs="?")
    parser.add_argument("--media-dir", type=Path)
    parser.add_argument("--restored", action="store_true")
    parser.add_argument("--hosts", type=Path, metavar="PROBE_JSON")
    args = parser.parse_args()
    if args.hosts:
        if args.bundle or args.media_dir or args.restored:
            parser.error("--hosts takes no bundle")
        print("\n".join(refused_hosts(args.hosts)), end="")
        return
    if not args.bundle or not args.media_dir:
        parser.error("BUNDLE and --media-dir DIR are required")
    checker = Checker(args.bundle, args.media_dir, args.restored)
    raw = Path(__file__).read_bytes()
    checker.report["checker_git_blob"] = hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()
    try:  # the build that recomputed the frames, and which executables PATH resolved
        tools = [shutil.which(t) for t in ("ffmpeg", "ffprobe")]
        checker.report["ffmpeg"] = checker.run(["ffmpeg", "-version"]).split("\n")[0] + "; sha256 " + ", ".join(
            f"{t} {sha(p)[:16] if p else 'missing'}" for t, p in zip(("ffmpeg", "ffprobe"), tools, strict=True))
        checker.run_all()
    except Exception as error:  # a named failure, never a traceback
        checker.check("checker", "internal_error", False, f"{type(error).__name__}: {error}"[:300])
    report = checker.report
    report["ok"] = all(c["ok"] for c in report["checks"])
    print(json.dumps(report, ensure_ascii=False, indent=1))
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
