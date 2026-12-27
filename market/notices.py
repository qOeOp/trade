"""Lifecycle episodes from the exchange's notices (`market.fetch_notice`, `market.notice_episodes`).

The clocks of a lifecycle bundle are a trust boundary: a PRE_CLOSE chosen by hand could end a replay's exposure before
a loss. So the clocks come only from Binance's official announcements, read through its CMS API, its public exchangeInfo
and fixed rules against the stored trades (`market.trade_halts`); whoever runs the command chooses only which notices
to read.

- A notice names a contract when its title or text holds the contract's symbol or its base asset as a whole word.
- A clock is a date and time the text marks UTC; in "D1 T1 and D2 T2 (UTC)" or "D1 T1, D2 T2, and D3 T3 (UTC)" each is UTC.
- CLOSE of a halt: the one clock, stated by a delisting notice that names the contract and was published before
  it, that lies 0 to 10 minutes before the stored data stop. None or two different ones: the contract is uncovered.
  Only when none does and the stop is the stored data end (no trade after it), delisting notices naming the contract,
  published before the stop, whose every clock after their publication lies after the stop and up to a day after it
  (the archive lacks the settlement day), give the halt its PRE_CLOSE (the first one's publication) and CLOSE at the
  data end, the derived clock (#4677).
- exchangeInfo keeps the deliveryDate of a delisted perpetual: its delisting time. Where it belongs to the contract's
  last halt (up to 10 minutes before the stop or a day after it) and a notice published before the stop states it, it is
  the settlement clock, whatever other clocks the notices state (CLOSE is the data end when that comes first).
  Where it does and no clock is found, a delisting notice of it must have been read: one published from NOTICE_MS before
  it to a day after it that names the contract by its full symbol or states that time (one of a margin or spot pair does
  neither). Without one the contract is `unnoticed` and no bundle is written (registration.record_lifecycle); with one
  it is only uncovered, since no further notice may exist.
- PRE_CLOSE: the publication time of the first notice of that delisting, from which traders know: the earliest
  notice published before CLOSE that is a delisting notice stating the CLOSE clock, or, published inside the episode
  under a title announcing a delisting or settlement, has a sentence naming the contract by its full symbol, saying it is settled or delisted and stating a later clock
  before CLOSE (a delisting postponed since).
- A halt the contract traded again after starts a new episode at the one clock a launch notice naming the contract
  states 0 to 10 minutes before the first traded minute; none or two: uncovered.
- Each span of trading stands alone: it is listed as an episode when the notices give both its start (the contract's
  first span starts with it; a later one at its launch clock) and its end (the CLOSE of the halt ending it; the
  last span may trade on). A span missing either is left out and its halt reported uncovered; the exporter derives
  it from the stored trades (`market.export_catalogs`), beside the contract's listed episodes. Nothing is guessed. No
  settlement price is stated by the notices, so no InstrumentClose is written.

Each notice read is kept as its identity, the SHA-256 of its code, publication time, title and body (canonical JSON)
and the sentences stating the clocks it is cited for (one not cited: every sentence stating a clock); the next
market day's bundle reads them all again.
"""

from __future__ import annotations

from collections.abc import Mapping
import contextlib
from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import html
import json
import os
import re
import time
from pathlib import Path
from typing import Any

from market import sources
from shared.errors import Refusal
from shared.files import atomic_write
from shared.refusals import refuse


API = "https://www.binance.com/bapi/composite/v1/public/cms/article/detail/query?articleCode={}"
PAGE = "https://www.binance.com/en/support/announcement/{}"
DELIVERIES_API = "https://fapi.binance.com/fapi/v1/exchangeInfo"
DELIVERIES = "deliveries"  # the name exchangeInfo's delisting times are read under, beside the announcements' codes
CODE = re.compile(r"[0-9a-f]{32}")
FILE = re.compile(r"binance-([0-9a-f]{32})\.json")
PACE_S = 3  # between two requests to the CMS API
LIMITED_S = 15 * 60  # the longest one read waits as Binance's answers ask; those of 2026-12-27 ended within 210 s
LEAD_MS = 10 * 60_000  # a stated clock lies at most this long before the data stop or the first trade
LATE_MS = 24 * 60 * 60_000  # a settlement after the stored data end lies at most this long after it
NOTICE_MS = 30 * LATE_MS  # a delisting is announced at most this long before it, to tell whether its notice was read
DELISTING = re.compile(r"delist|settle|terminat|remov|swap|migrat|merg|rebrand|redenominat|suspend", re.I)
LAUNCH = re.compile(r"launch", re.I)
_DATE_TIME = re.compile(r"(\d{4})-(\d{2})-(\d{2})\s*(?:at\s*)?\(?\s*(\d{1,2}):(\d{2})(?::\d{2})?(?:\s*(AM|PM)\b)?", re.I)
_UTC = re.compile(r"\s*\(?\s*UTC\b(?!\s*[+-]\s*0*[1-9])", re.I)  # UTC, UTC+0, not UTC+8
_JOIN = re.compile(r"\s*(?:,\s*and|,|and)\s*", re.I)
_BLOCKS = frozenset({"p", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "br", "div"})


@dataclass(frozen=True)
class Notice:
    code: str
    published_ms: int
    title: str
    text: str
    sha256: str


def fetch_notice(code: str) -> bytes:
    """market.fetch_notice: the CMS API response of one announcement (SOURCE_UNREACHABLE when Binance gives none)."""
    if not CODE.fullmatch(code):
        raise refuse("LIFECYCLE_INPUT", f"{code!r} is not a Binance announcement code (32 hexadecimal digits)",
                     missing=(code,))
    return _get(API.format(code), f"announcement {code}", code)


def fetch_deliveries() -> bytes:
    """The response of Binance's public exchangeInfo."""
    return _get(DELIVERIES_API, "exchangeInfo", DELIVERIES)


def _get(url: str, what: str, name: str) -> bytes:
    """Read as the imports read Binance: a rate limit (418, 429) or a server error is waited out as it asks, up to
    LIMITED_S in all, and a dropped connection is asked again."""
    try:
        return sources._get(url, longest=LIMITED_S)
    except sources._NotPublished as exc:
        raise refuse("SOURCE_UNREACHABLE", f"{what} answered 404", missing=(name,)) from exc
    except Refusal as exc:
        raise refuse("SOURCE_UNREACHABLE", f"{what} could not be read: {exc.message}", missing=(name,)) from exc


def _fetch(name: str) -> bytes:
    return fetch_deliveries() if name == DELIVERIES else fetch_notice(name)


def _parse(name: str, raw: bytes) -> Any:
    return parse_deliveries(raw) if name == DELIVERIES else parse_notice(name, raw)


def _known(name: str) -> bool:
    return name == DELIVERIES or CODE.fullmatch(name) is not None


def read_notices(codes: list[str]) -> dict[str, Any]:
    """{code: Notice} of each code, and under DELIVERIES (when named) parse_deliveries' times, read one after another,
    PACE_S seconds apart; the first one that cannot be read (_get) stops it. Where CACHE names a directory (a service
    without internet: the MCP service), each is read from the response the market-import service fetched there (serve),
    and those not fetched yet are NOTICE_PENDING, all of them named."""
    cache = os.environ.get(CACHE)
    if cache:
        return _cached(Path(cache), codes)
    found: dict[str, Any] = {}
    for index, code in enumerate(codes):
        if index:
            time.sleep(PACE_S)
        found[code] = _parse(code, _fetch(code))
    return found


# A service without internet (the MCP service) asks the market-import service, which reaches Binance, for the
# answers it needs, and reads the responses market-import fetched, so the clocks still come only from Binance. The
# request file (REQUESTS) maps each code to an attempt; market-import answers each attempt once in the cache
# (CACHE, serve), read-only where it is read: binance-<code>-<attempt>.json, the response, or .refused.json, the
# refusal. A refusal is reported once and the next read asks again; a response older than FRESH_S is fetched again,
# as Binance is read afresh for each bundle without the cache. Both are the service's settings, never a caller's.
CACHE = "TRADE_NOTICE_CACHE"
REQUESTS = "TRADE_NOTICE_REQUESTS"
REQUEST_POLL = 5
FRESH_S = 24 * 3600


def _answer(cache: Path, code: str, attempt: int, refused: bool = False) -> Path:
    return cache / f"binance-{code}-{attempt}.{'refused.' if refused else ''}json"


def _requested(path: Path) -> dict[str, int]:
    try:
        codes = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {code: attempt for code, attempt in codes.items() if _known(code) and type(attempt) is int
            and attempt >= 0} if isinstance(codes, dict) else {}


def _cached(cache: Path, codes: list[str]) -> dict[str, Any]:
    """read_notices from the cache: every code without a fresh response of its attempt is asked for (again, after a
    refusal), then the first refusal of an attempt is raised, else NOTICE_PENDING, naming all of them."""
    for code in codes:
        if not _known(code):
            raise refuse("LIFECYCLE_INPUT", f"{code!r} is not a Binance announcement code (32 hexadecimal digits)",
                         missing=(code,))
    requests = Path(os.environ[REQUESTS])
    asked = _requested(requests)
    found: dict[str, Any] = {}
    pending, refusals = [], []
    for code in codes:
        attempt = asked.get(code)
        response = None if attempt is None else _answer(cache, code, attempt)
        try:
            if response is not None and time.time() - response.stat().st_mtime < FRESH_S:
                found[code] = _parse(code, response.read_bytes())
                continue
        except FileNotFoundError:
            pass
        pending.append(code)
        refused = None if attempt is None else _answer(cache, code, attempt, refused=True)
        if refused is not None and refused.is_file():
            refusals.append(json.loads(refused.read_text(encoding="utf-8")))
        if attempt is None or refused is not None and refused.is_file() or response is not None and response.exists():
            asked[code] = 0 if attempt is None else attempt + 1
    if not pending:
        return found
    atomic_write(requests, json.dumps(asked, sort_keys=True).encode("utf-8"))
    if refusals:
        raise refuse(refusals[0]["code"], f"market-import could not fetch it (asked again): {refusals[0]['message']}",
                     missing=tuple(pending))
    raise refuse("NOTICE_PENDING", f"{len(pending)} answers of Binance are not fetched yet: market-import fetches them, "
                 f"{PACE_S} s apart", missing=tuple(pending))


def serve(requests: Path, cache: Path, *, stopped=lambda: False, sleep=time.sleep, log=print) -> None:
    """market-import's side, until `stopped`: every REQUEST_POLL seconds, answer each requested attempt not answered
    yet, PACE_S seconds apart, from Binance into `cache` (the response once it parses as what was asked for, else
    the refusal), and remove the code's earlier attempts. Nothing a fetch raises stops it."""
    while not stopped():
        for code, attempt in _requested(requests).items():
            response, refused = _answer(cache, code, attempt), _answer(cache, code, attempt, refused=True)
            if response.exists() or refused.exists():
                continue
            try:
                raw = _fetch(code)
                _parse(code, raw)
                atomic_write(response, raw)
            except Refusal as exc:
                with contextlib.suppress(OSError):
                    atomic_write(refused, json.dumps({"code": exc.code, "message": exc.message}).encode("utf-8"))
            except Exception as exc:  # a full disk, or what fetch_notice does not refuse: asked again next poll
                log(f"notice {code} not fetched: {type(exc).__name__}: {exc}")
            for earlier in cache.glob(f"binance-{code}-*.json"):
                if earlier.name.split("-")[2].split(".")[0] != str(attempt):
                    earlier.unlink(missing_ok=True)
            sleep(PACE_S)
        sleep(REQUEST_POLL)


def parse_deliveries(raw: bytes) -> dict[str, int]:
    """{symbol: deliveryDate in ms} of the perpetuals exchangeInfo gives a delisting time, past or scheduled
    (SOURCE_SHAPE when it is no exchangeInfo)."""
    from engine import delisting  # the Paper and Live reading of the same field; it loads the adapters
    try:
        rows = json.loads(raw.decode("utf-8"))["symbols"]
        times = {row["symbol"]: row["deliveryDate"] for row in rows if row["contractType"] in delisting.PERPETUALS}
        if not times or any(type(at) is not int for at in times.values()):
            raise ValueError("no perpetual, or one without its deliveryDate")
    except (UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
        raise refuse("SOURCE_SHAPE", f"exchangeInfo lacks its contracts' delivery dates ({exc})",
                     missing=(DELIVERIES,)) from exc
    return {symbol: at for symbol, at in times.items() if 1 <= at < delisting.UNSCHEDULED_MS}


def parse_notice(code: str, raw: bytes) -> Notice:
    """The announcement `code` of one API response (LIFECYCLE_INPUT when it is not that announcement)."""
    try:
        answer = json.loads(raw.decode("utf-8"))
        data = answer["data"]
        if not answer.get("success") or data["code"] != code:
            raise ValueError("not this announcement")
        published, title, body = data["publishDate"], data["title"], data["body"]
        if type(published) is not int or not isinstance(title, str) or not isinstance(body, str):
            raise ValueError("no publication time, title or body")
    except (UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
        raise refuse("LIFECYCLE_INPUT", f"announcement {code} is no published Binance announcement ({exc})",
                     missing=(code,)) from exc
    # The hash covers the announcement's own fields: the response also lists the catalog's newest announcements.
    own = json.dumps({"code": code, "publishDate": published, "title": title, "body": body}, sort_keys=True,
                     ensure_ascii=False, separators=(",", ":"))
    return Notice(code, published, title, re.sub(r"\s+", " ", _text(body)).strip(),
                  hashlib.sha256(own.encode("utf-8")).hexdigest())


def _text(body: str) -> str:
    try:
        tree = json.loads(body)
    except ValueError:
        return html.unescape(re.sub(r"<[^>]+>", " ", body))

    def walk(node) -> str:
        if isinstance(node, list):
            return "".join(walk(child) for child in node)
        if not isinstance(node, dict):
            return ""
        own = node.get("text")
        return (own if isinstance(own, str) else "") + walk(node.get("child") or []) + (" " if node.get("tag") in _BLOCKS else "")
    return html.unescape(walk(tree))


def clocks(text: str) -> list[tuple[int, int, int]]:
    """(start, end, UTC milliseconds) of each clock the text marks UTC, in text order."""
    found = [match for match in _DATE_TIME.finditer(text)]
    utc = [False] * len(found)
    for index in range(len(found) - 1, -1, -1):
        after = found[index].end()
        if _UTC.match(text, after):
            utc[index] = True
        elif index + 1 < len(found) and utc[index + 1]:
            joined = _JOIN.match(text, after)
            utc[index] = joined is not None and joined.end() == found[index + 1].start()
    out = []
    for match, marked in zip(found, utc, strict=True):
        if not marked:
            continue
        year, month, day, hour, minute = (int(match.group(i)) for i in range(1, 6))
        meridiem = (match.group(6) or "").upper()
        hour = hour % 12 + 12 if meridiem == "PM" else (hour % 12 if meridiem == "AM" else hour)
        try:
            at = datetime(year, month, day, hour, minute, tzinfo=UTC)
        except ValueError:
            continue
        out.append((match.start(), match.end(), int(at.timestamp()) * 1000))
    return out


def _names(notice: Notice, symbol: str) -> bool:
    base = symbol.removesuffix("USDT")
    pattern = re.compile(r"(?<![A-Z0-9])(?:" + re.escape(symbol) + "|" + re.escape(base) + r")(?![A-Z0-9])")
    return bool(pattern.search(notice.title) or pattern.search(notice.text))


def _settles(notice: Notice, symbol: str, low: int, high: int) -> set[int]:
    """The clocks in (low, high) of the notice's sentences that name the contract by its full symbol and say it is
    settled or delisted."""
    name = re.compile(r"(?<![A-Z0-9])" + re.escape(symbol) + r"(?![A-Z0-9])")
    marks = clocks(notice.text)
    return {at for begin, end in _sentences(notice.text) if name.search(notice.text, begin, end)
            and re.search(r"settle|delist", notice.text[begin:end], re.I)
            for start, _, at in marks if begin <= start < end and low < at < high}


def _stated(notice: Notice) -> set[int]:
    return {at for _, _, at in clocks(notice.text)}


def _one(candidates: set[int], what: str) -> tuple[int | None, str | None]:
    if len(candidates) == 1:
        return next(iter(candidates)), None
    return None, (f"no notice states a {what}" if not candidates else
                  f"the notices state {len(candidates)} different {what}s")


def _iso(ms: int | None) -> str | None:
    return None if ms is None else datetime.fromtimestamp(ms / 1000, UTC).isoformat()


def _status(instrument_id: str, action: str, ns: int, reason: str) -> dict:
    return {"type": "InstrumentStatus", "instrument_id": instrument_id, "action": action, "ts_event": ns,
            "ts_init": ns, "reason": reason, "trading_event": None, "is_trading": None, "is_quoting": None,
            "is_short_sell_restricted": None}


def notice_episodes(halts: Mapping[str, list[tuple[int, int | None]]], notices: Mapping[str, Notice],
                    deliveries: Mapping[str, int], market_day: str) -> dict:
    """market.notice_episodes: {manifest, files, uncovered, unnoticed, unused} of the halted contracts
    (`market.trade_halts`, in ms), the notices read and exchangeInfo's delisting times (`parse_deliveries`), by the rules
    of this module. `manifest` is the native-lifecycle-v1 body (None when no contract is covered), `files` the notice
    files it cites, `uncovered` {symbol: [{stop, resume, reason}]}, `unnoticed` {symbol: delisting time} of the contracts
    exchangeInfo shows delisted whose notice was not read, and `unused` the codes no episode cites."""
    from market.lifecycle import native_symbol
    episodes: list[dict] = []
    uncovered: dict[str, list[dict]] = {}
    unnoticed: dict[str, str | None] = {}
    cited: dict[str, set[int]] = {}  # code -> the clocks it is cited for
    for symbol in sorted(halts):
        named = [notice for notice in notices.values() if _names(notice, symbol)]
        stating = {notice.code: _stated(notice) for notice in named}
        built: list[dict] = []
        quoted: dict[str, set[int]] = {}
        start: int | None = 0  # the span's start in ns, None when no notice gives it
        start_sources: list[str] = []
        problems = []
        for number, (stop, resume) in enumerate(halts[symbol], start=1):
            instrument_id = native_symbol(symbol, number)
            delisted = deliveries.get(symbol) if resume is None else None
            if delisted is not None and not -LATE_MS <= stop - delisted <= LEAD_MS:
                delisted = None  # another delisting's: the stored trades stopped for another reason
            stated = {at for notice in named if DELISTING.search(notice.title + " " + notice.text)
                      for at in stating[notice.code] if notice.published_ms < at and 0 <= stop - at <= LEAD_MS}
            close, why = _one({delisted} if delisted in stated else stated,
                              "settlement clock 0 to 10 minutes before the data stop")
            exact: dict[str, set[int]] = {}
            if delisted is not None and delisted > stop:  # the stored data ends before the settlement
                exact = {notice.code: {delisted} for notice in named if delisted in stating[notice.code]
                         and notice.published_ms < stop and DELISTING.search(notice.title + " " + notice.text)}
                if exact:
                    close, why = _one(set(), "settlement clock before the data stop")
                    exact |= {notice.code: clocks for notice in named if notice.code not in exact  # postponed since
                              and start is not None and notice.published_ms >= start // 1_000_000
                              and re.search(r"delist|settle", notice.title, re.I)
                              and (clocks := _settles(notice, symbol, notice.published_ms, delisted))}
            firsts: list[tuple[int, str]] = []
            earlier: dict[str, set[int]] = {}
            # The stored data ends before the settlement: the last stop, with no clock before it but delisting notices
            # published before it whose every later clock lies up to a day after it (the archive lacks that day).
            late = {notice.code: {at for at in stating[notice.code] if 0 < at - stop <= LATE_MS} for notice in named
                    if resume is None and close is None and why is not None and why.startswith("no notice")
                    and notice.published_ms < stop and DELISTING.search(notice.title + " " + notice.text)
                    and not any(notice.published_ms < at and not 0 < at - stop <= LATE_MS for at in stating[notice.code])}
            late = {code: clocks for code, clocks in late.items() if clocks}
            late = {code: late.get(code, set()) | exact.get(code, set()) for code in {*late, *exact}}
            if late:
                close, why, earlier = stop, None, late
            if close is None and delisted is not None and not any(
                    delisted - NOTICE_MS <= notice.published_ms <= delisted + LATE_MS
                    and DELISTING.search(notice.title + " " + notice.text)
                    and (delisted in stating[notice.code] or symbol in notice.title + " " + notice.text) for notice in named):
                unnoticed[symbol] = _iso(delisted)
            if close is not None and start is None:
                close, why = None, "no notice states the launch clock that starts the span this halt ends"
            if close is not None and start is not None and late:
                firsts = sorted((notices[code].published_ms, code) for code in late)
            elif close is not None and start is not None:
                # The notices of this delisting: those stating the settlement clock, and earlier ones naming the
                # contract itself that announced a clock it was postponed from (published inside the episode).
                earlier = {notice.code: _settles(notice, symbol, notice.published_ms, close) for notice in named
                           if notice.published_ms >= start // 1_000_000 and close not in stating[notice.code]
                           and re.search(r"delist|settle", notice.title, re.I)}
                firsts = sorted((notice.published_ms, notice.code) for notice in named
                                if notice.published_ms < close and (
                                    (close in stating[notice.code] and DELISTING.search(notice.title + " " + notice.text))
                                    or earlier.get(notice.code)))
            if firsts and start is not None and firsts[0][0] < start // 1_000_000:
                close, why = None, "the earliest notice stating the settlement clock precedes the relaunch"
            if close is None:
                problems.append({"stop": _iso(stop), "resume": _iso(resume), "reason": why})
            else:
                assert start is not None  # a close is kept only for a span whose start a notice gives
                for _, code in firsts:
                    quoted.setdefault(code, set()).update({close} if close in stating[code] else earlier[code])
                built.append({"symbol": symbol, "instrument_id": instrument_id, "start_ns": start,
                              "events": [_status(instrument_id, "PRE_CLOSE", firsts[0][0] * 1_000_000,
                                                 "delisting announced"),
                                         _status(instrument_id, "CLOSE", close * 1_000_000,
                                                 "data end before the delisting settlement" if late
                                                 else "delisting settlement")],
                              "sources": [f"binance-{code}.json" for code in
                                          sorted({*start_sources, *(code for _, code in firsts)})]})
                for code in start_sources:
                    quoted.setdefault(code, set()).add(start // 1_000_000)
            start, start_sources = None, []
            if resume is not None:
                relaunch, why = _one({at for notice in named if LAUNCH.search(notice.title) for at in stating[notice.code]
                                      if (stop if close is None else close) < at and 0 <= resume - at <= LEAD_MS},
                                     "launch clock 0 to 10 minutes before the first traded minute")
                if relaunch is None:
                    problems.append({"stop": _iso(stop), "resume": _iso(resume), "reason": why})
                else:
                    start = relaunch * 1_000_000
                    start_sources = sorted(notice.code for notice in named if LAUNCH.search(notice.title)
                                           and relaunch in stating[notice.code])
        if halts[symbol] and halts[symbol][-1][1] is not None and start is not None:  # trades on after its relaunch
            instrument_id = native_symbol(symbol, len(halts[symbol]) + 1)
            built.append({"symbol": symbol, "instrument_id": instrument_id, "start_ns": start, "events": [],
                          "sources": [f"binance-{code}.json" for code in start_sources]})
            for code in start_sources:
                quoted.setdefault(code, set()).add(start // 1_000_000)
        if problems:
            uncovered[symbol] = problems
        episodes += built
        for code, at in quoted.items():
            cited.setdefault(code, set()).update(at)
    # Every notice read is kept, cited or not: a delisting announced before a market day often halts only after it,
    # and the next bundle reads again only the notices this one keeps.
    files = {f"binance-{code}.json": _notice_file(notices[code], cited.get(code)) for code in sorted(notices)}
    manifest = None if not episodes else {"format": "native-lifecycle-v1", "market_day": market_day,
                                          "episodes": episodes}
    return {"manifest": manifest, "files": files, "uncovered": uncovered, "unnoticed": unnoticed,
            "unused": sorted(set(notices) - set(cited))}


def _sentences(text: str) -> list[tuple[int, int]]:
    spans, begin = [], 0
    for split in re.finditer(r"(?<=[.!?])\s+(?=[A-Z])", text):
        spans.append((begin, split.start()))
        begin = split.end()
    return spans + [(begin, len(text))]


def _notice_file(notice: Notice, cited: set[int] | None) -> bytes:
    """The kept notice: identity, content hash and each sentence stating a clock it is cited for (one not cited:
    each sentence stating a clock)."""
    marks = [(start, end) for start, end, at in clocks(notice.text) if cited is None or at in cited]
    excerpts = [notice.text[low:high].strip()[:600] for low, high in _sentences(notice.text)
                if any(low <= start < high for start, _ in marks)]
    body = {"source": PAGE.format(notice.code), "article_code": notice.code, "title": notice.title,
            "published_ms": notice.published_ms,
            "published_utc": datetime.fromtimestamp(notice.published_ms / 1000, UTC).isoformat(timespec="milliseconds"),
            "retrieved_from": API.format(notice.code), "content_sha256": notice.sha256, "excerpts": excerpts}
    return (json.dumps(body, indent=1, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
