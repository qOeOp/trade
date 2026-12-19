"""Research lines (`ledger.select_line`, `ledger.open_line`, `ledger.set_targets`, `ledger.read_line`,
`ledger.line_trials`, `ledger.close_line`).

A research line is the user's choice of start candidate (a revision with a precheck that completed cleanly) and
pinned market day, one research_line row named by a slug for the line's direction. Its development
period is the product's rule, not a choice (`development_period`, line-close-history-test-20261110.zh.md 3.1):
the calendar quarters before the last two years the market covers, followed by those two years as the
holdout and the forward segment, so lines opened in one quarter on the same coverage share it.
A new choice is a new line, never an edit.

A line is open from its selection until its line_close row, and several lines may be open at once, on the
same market day and window too: every research trial names its line, so the trials of each stay apart.
Closing a line records the Agent's summary: the line's end and an index for later research.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
import re

from ledger import db, execution, strategies
from ledger import targets as line_targets
from shared import clock
from shared.errors import Refusal
from shared.refusals import refuse


SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
SLUG_LIMIT = 48
SUMMARY_LIMIT = 32 * 1024  # bytes of a line summary; an index, not a report
LINE_COLUMNS = ("l.line_id, l.name, l.start_source_sha256, c.strategy_id, c.revision, l.market_day, "
                "l.universe_rule, l.dev_start, l.dev_end, l.created_at, x.summary AS closed_summary, "
                "x.created_at AS closed_at")
LINES = ("research_line l JOIN candidate c ON c.source_sha256 = l.start_source_sha256 "
         "LEFT JOIN line_close x ON x.line_id = l.line_id")


def _record(row: dict) -> dict:
    return {"line_id": row["line_id"], "name": row["name"], "start": f"{row['strategy_id']}@{row['revision']}",
            "start_sha256": row["start_source_sha256"], "market_day": row["market_day"],
            "universe_rule": row["universe_rule"], "dev_start": row["dev_start"].isoformat(),
            "dev_end": row["dev_end"].isoformat(), "created_at": row["created_at"],
            "closed": row["closed_at"] is not None, "closed_at": row["closed_at"], "summary": row["closed_summary"]}


def lines(conn: db.LedgerConnection, *, open_only: bool = False) -> list[dict]:
    """Every research line the connection sees (or only the open ones), oldest first."""
    where = " WHERE x.line_id IS NULL" if open_only else ""
    return [_record(row) for row in conn.dicts(f"SELECT {LINE_COLUMNS} FROM {LINES}{where} ORDER BY l.line_id")]


def read_line(conn: db.LedgerConnection, line: str | int) -> dict:
    """The research line named `line` (its name, or its line_id), open or closed; LINE_UNKNOWN otherwise."""
    column = "l.line_id" if isinstance(line, int) else "l.name"
    found = conn.dicts(f"SELECT {LINE_COLUMNS} FROM {LINES} WHERE {column} = %s", (line,))
    if not found:
        raise refuse("LINE_UNKNOWN", f"no research line {line!r}", missing=(str(line),))
    return _record(found[0])


def open_line(conn: db.LedgerConnection, line: str | int | None = None) -> dict:
    """The record of the open line `line`, or without one of the only open line: LINE_UNKNOWN or
    LINE_ENDED for a named line that is no line or is closed; RESEARCH_LINE_REQUIRED when no line
    is open and LINE_AMBIGUOUS when several are."""
    if line is None:
        opened = lines(conn, open_only=True)
        if not opened:
            raise refuse("RESEARCH_LINE_REQUIRED", "the ledger has no open research line", missing=("research-line",))
        if len(opened) > 1:
            names = [item["name"] for item in opened]
            raise refuse("LINE_AMBIGUOUS", "several research lines are open: " + ", ".join(names) + "; name one "
                         "with --line", missing=tuple(names))
        return opened[0]
    record = read_line(conn, line)
    if record["closed"]:
        raise refuse("LINE_ENDED", f"{record['name']} is closed", missing=(record["name"],))
    return record


def set_targets(conn: db.LedgerConnection, line_id: int | None, max_drawdown, annual_return) -> dict:
    """Record the user's targets for the open line `line_id`, or the ledger default when it is None.
    The same targets as the ones in force write nothing. Called inside a write (as `line select` does),
    it joins that transaction and sees its uncommitted line."""
    drawdown, annual = line_targets.check(max_drawdown, annual_return)
    if line_id is not None:
        open_line(conn, line_id)
    tip = line_targets.tip(conn, line_id)
    source = "line" if line_id is not None else "default"
    if tip is not None and (tip["max_drawdown"], tip["annual_return"]) == (drawdown, annual):
        return {**line_targets.reading(tip, source), "line_id": line_id, "written": False, "commit": None}
    payload = {"line_id": line_id, "max_drawdown": str(drawdown), "annual_return": str(annual),
               "supersedes": tip["target_id"] if tip is not None else None}

    def insert(c, op):
        c.rows(f"INSERT INTO {line_targets.TABLE} (line_id, max_drawdown, annual_return, supersedes, op_id) "
               "VALUES (%s, %s, %s, %s, %s)", (line_id, drawdown, annual, payload["supersedes"], op))
        return c.one(f"SELECT target_id, line_id, max_drawdown, annual_return, created_at FROM {line_targets.TABLE} "
                     "WHERE op_id = %s", (op,))

    written = db.write(conn, "set_targets", payload, line_targets.TABLE, insert)
    return {**line_targets.reading(written["record"], source), "line_id": line_id,
            "written": not written["replayed"], "commit": written["commit"]}


LISTED = ("line_id", "name", "start", "dev_start", "dev_end", "market_day", "created_at", "closed")


def list_lines(profile: db.LedgerProfile, at: str | None = None, *, every: bool = False, full: bool = False) -> dict:
    """The open line declarations (L11), or with `every` the closed ones too, and their open/closed state at one
    pinned ledger commit, with `full` each with its closing summary (null while open); no market read."""
    with db.read_as_of(profile, at) as conn:
        targets = line_targets.targets_by_line(conn)
        return {"ledger_commit": db.head_commit(conn),
                "lines": [{**{key: line[key] for key in (*LISTED, *(("summary",) if full else ()))}, "targets": targets(line["line_id"])}
                          for line in lines(conn, open_only=not every)]}


QUARTER_STARTS = (1, 4, 7, 10)
HOLDOUT_QUARTERS = 8  # the two years before Q, replayed once when the line closes (user 2026-11-11)
DEVELOPMENT_QUARTERS = 12  # the standard development period, three years (user 2026-11-11)
MINIMUM_DEVELOPMENT = 4  # the shortest one, a year (user 2026-11-11)
VETO_RESERVE = 4  # quarters of veto history kept before any development period longer than MINIMUM_DEVELOPMENT
MINIMUM_COVERAGE = HOLDOUT_QUARTERS + MINIMUM_DEVELOPMENT  # complete quarters of coverage before Q a line needs


def _quarters_after(day: date, count: int) -> date:
    """The quarter start `count` quarters after the quarter start `day` (before it when negative)."""
    months = day.year * 12 + day.month - 1 + 3 * count
    return date(months // 12, months % 12 + 1, 1)


def _quarters_between(first: date, end: date) -> int:
    return ((end.year - first.year) * 12 + end.month - first.month) // 3


def holdout_end(dev_end: date) -> date:
    """The day after the holdout: it follows the development period for HOLDOUT_QUARTERS quarters and ends at Q,
    where the forward segment begins."""
    return _quarters_after(dev_end, HOLDOUT_QUARTERS)


def dev_window(line: Mapping) -> tuple[datetime, datetime]:
    """A line's development window [dev_start, dev_end) as trial-row trading-window datetimes."""
    return (datetime.combine(date.fromisoformat(line["dev_start"]), time()),
            datetime.combine(date.fromisoformat(line["dev_end"]), time()))


def covered_from(selection: list[str] | None, members: list[tuple[str, str]],
                 tracks: Sequence[list[tuple[str, str]]] = ()) -> date | None:
    """The first day from which every instrument of a replay selection has market coverage in every month, from the
    market day's universe (YYYY-MM, symbol) rows, each kept only when every one of `tracks` (the (YYYY-MM, symbol)
    months a contract table the replay requires holds: TRACKS) holds it too. A month not kept after the first kept
    one is a hole a replay across it refuses (engine QUOTES_MISSING), so coverage starts after the last one; months
    after the latest month a table holds for any contract are not yet held and are not holes. For the pool
    (`selection` None) the months whose every member is kept, otherwise each symbol's kept months, taking the
    latest start; None when there is no such month or one of the symbols never has one."""
    kept = set(members).intersection(*map(set, tracks))
    last = min((max((month for month, _ in track), default="") for track in tracks),
               default=max((month for month, _ in members), default=""))
    if selection is None:
        months: dict[str, set[str]] = {}
        for month, symbol in members:
            months.setdefault(month, set()).add(symbol)
        found = _after_holes(sorted(months), {month for month in months
                                              if all((month, symbol) in kept for symbol in months[month])}, last)
        return None if found is None else date.fromisoformat(found + "-01")
    listed: dict[str, list[str]] = {}
    for month, symbol in sorted(set(members)):
        listed.setdefault(symbol, []).append(month)
    starts = [_after_holes(listed.get(symbol, []), {month for month, held in kept if held == symbol}, last)
              for symbol in selection]
    ready = [start for start in starts if start is not None]
    if not ready or len(ready) != len(selection):
        return None
    return date.fromisoformat(max(ready) + "-01")


def _after_holes(months: list[str], held: set[str], last: str) -> str | None:
    """The first of the sorted `months` (YYYY-MM) in `held` with no month missing from `held` between it and `last`;
    None when there is none."""
    found = [month for month in months if month in held]
    holes = [month for month in months if found and found[0] < month <= last and month not in held]
    return next((month for month in found if not holes or month > holes[-1]), None)


def _calendar(first: str, last: str) -> list[str]:
    """The YYYY-MM months from `first` to `last`, both included."""
    start, stop = (int(month[:4]) * 12 + int(month[5:]) - 1 for month in (first, last))
    return [f"{index // 12:04d}-{index % 12 + 1:02d}" for index in range(start, stop + 1)]


# The contract table each market input of a replay reads (quotes are inferred from agg_trade at use), which its runner
# then requires in every UTC month it trades (engine QUOTES_MISSING, TRADES_MISSING, METRICS_MISSING).
TRACKS = {"include_quotes": "agg_trade", "include_trades": "agg_trade", "include_metrics": "metrics"}


def run_covered(conn: db.LedgerConnection, trial_id: int, market: Mapping, *, listed: bool = False,
                known: dict | None = None) -> date | None:
    """covered_from of a trial's recorded selection and market inputs (execution.recorded_inputs) on `market`
    (registration.seams.coverage: the market day's universe `members`, `tracks(table)` and `listed(symbol)`).
    With `listed`, as a replay of named contracts needs it, which reads no universe: from the latest of each
    contract's listed day and, for each required table, the first month it holds the contract after the last month
    it misses between held ones; None when one has none. `known` holds
    the answers of one caller on one `market` by selection, required tables and `listed`, so runs that read the
    same inputs are covered once."""
    return inputs_covered(execution.recorded_inputs(execution.recorded_coverage(conn, trial_id)), market,
                          listed=listed, known=known)


def inputs_covered(given: Mapping, market: Mapping, *, listed: bool = False, known: dict | None = None) -> date | None:
    """covered_from of market inputs `given` as registration.inputs.market_inputs takes them (`selection` and the
    TRACKS flags) on `market`: run_covered of a run that recorded them."""
    symbols = given["selection"].get("symbols")
    tables = tuple(table for key, table in TRACKS.items() if given[key])
    key = (None if symbols is None else tuple(symbols), tables, listed and symbols is not None)
    if known is not None and key in known:
        return known[key]
    found = _covered(symbols, tables, market, key[2])
    if known is not None:
        known[key] = found
    return found


def _covered(symbols, tables: tuple[str, ...], market: Mapping, listed: bool) -> date | None:
    tracks = [market["tracks"](table) for table in tables]
    if not listed:
        return covered_from(None if symbols is None else list(symbols), market["members"], tracks)
    starts = []
    for symbol in symbols:
        firsts = []
        for track in tracks:
            held = {month for month, name in track if name == symbol}
            firsts.append(_after_holes(_calendar(min(held), max(held)), held, max(held)) if held else None)
        day = market["listed"](symbol)
        if day is None or None in firsts:
            return None
        starts += [day, *(date.fromisoformat(f"{month}-01") for month in firsts if month is not None)]
    return max(starts, default=None)


def development_period(today: date, latest_complete_day: date, covered: date | None) -> tuple[date, date]:
    """[first day, day after the last) of a line's development period (line-close-history-test-20261110.zh.md
    3.1). Q is the last calendar quarter end before `today` and within `latest_complete_day`; the holdout is the
    HOLDOUT_QUARTERS quarters ending at Q and the development period the quarters right before it. With C the
    complete quarters the instruments are covered (from `covered`, covered_from) before Q, the period takes what
    is left after the holdout and VETO_RESERVE quarters of veto history, between MINIMUM_DEVELOPMENT and
    DEVELOPMENT_QUARTERS (user 2026-11-21): MINIMUM_DEVELOPMENT up to C = 16, one more quarter per quarter of
    coverage up to DEVELOPMENT_QUARTERS from C = 24, and LINE_HISTORY_SHORT under MINIMUM_COVERAGE."""
    last = min(today - timedelta(days=1), latest_complete_day)
    after = last + timedelta(days=1)
    end = after if after.day == 1 and after.month in QUARTER_STARTS else date(last.year, 3 * ((last.month - 1) // 3) + 1, 1)
    first = None if covered is None else (covered if covered.day == 1 and covered.month in QUARTER_STARTS
                                          else _quarters_after(date(covered.year, 3 * ((covered.month - 1) // 3) + 1, 1), 1))
    quarters = 0 if first is None else max(_quarters_between(first, end), 0)
    if quarters < MINIMUM_COVERAGE:
        raise refuse("LINE_HISTORY_SHORT", f"the instruments have {quarters} complete quarters of market coverage "
                                           f"before {end}; a line needs at least {MINIMUM_COVERAGE}",
                     expected=f"coverage from {_quarters_after(end, -MINIMUM_COVERAGE)} or earlier")
    dev_end = _quarters_after(end, -HOLDOUT_QUARTERS)
    length = min(DEVELOPMENT_QUARTERS, max(MINIMUM_DEVELOPMENT, quarters - HOLDOUT_QUARTERS - VETO_RESERVE))
    return _quarters_after(dev_end, -length), dev_end


def check_replay_window(conn: db.LedgerConnection, line: str | None, trade_start_ns: int, end_ns: int,
                        latest_complete_day: date, covered: date | None = None, today: date | None = None) -> None:
    """Where an explore or precheck replay may trade (line-close-history-test-20261110.zh.md 3.2, B5): with `line`,
    inside that open line's development period; without one (only a start candidate's precheck), inside the period
    a line opened today on its instruments would get (`covered`: covered_from of the replay's selection) and before
    the holdout of every open line, which begins at its period's end. The holdout, the history before the period
    and the forward segment are replayed only when a line closes. WINDOW_OUTSIDE_DEVELOPMENT otherwise;
    LINE_HISTORY_SHORT when no line could open on the instruments; LINE_UNKNOWN or LINE_ENDED for a named line
    that is no open line."""
    if line is not None:
        record = open_line(conn, line)
        first, end = date.fromisoformat(record["dev_start"]), date.fromisoformat(record["dev_end"])
        allowed = f"line {record['name']}'s development period"
    else:
        if today is None:
            (today,), = conn.rows("SELECT DATE(UTC_TIMESTAMP())")
        first, end = development_period(today, latest_complete_day, covered)
        allowed = "the development period a line opened today would get"
        held = [item for item in lines(conn, open_only=True) if date.fromisoformat(item["dev_end"]) < end]
        if held:
            earliest = min(held, key=lambda item: item["dev_end"])
            end = date.fromisoformat(earliest["dev_end"])
            allowed += f", before the holdout of the open line {earliest['name']}"
    if not clock.day_ns(first) <= trade_start_ns < end_ns <= clock.day_ns(end):
        raise refuse("WINDOW_OUTSIDE_DEVELOPMENT", f"the trading window must lie inside {allowed}: from {first} to "
                                                   f"{end} (exclusive)", expected=f"{first} <= trade window <= {end}")


def select_line(conn: db.LedgerConnection, market_at: str | None, start: str, *, slug: str, market: Callable[[str], dict],
                precheck: Callable[[db.LedgerConnection, str], int | None],
                targets: tuple[float, float] | None = None, today: date | None = None) -> dict:
    """Append the user's chosen line named `slug`; the same choice as an open line under that name is a replay, as
    a closed one LINE_ENDED. Another choice under a name already taken is LINE_CONFLICT: the Agent names the direction more precisely.
    `targets` (maximum drawdown, minimum annual return) are the user's for this line, written in the same commit;
    without them the line reads the ledger default.

    `market(market_at)` returns {market_day, universe_rule, latest_complete_day, covered} (the market day, its
    universe rule and latest complete day, and `covered(conn, trial_id)`: run_covered on the market there); the
    development period follows from that day, `today` (default the ledger server's UTC date) and the coverage of
    the start's latest precheck that completed cleanly (its instruments and the data it required; LINE_HISTORY_SHORT
    when too short). `precheck(conn, source_sha256)` is clean_precheck, that precheck's trial
    ID or None (SOURCE_PRECHECK_REQUIRED). Its source review is the first registration's (require_precheck), not the
    line's (ceremony audit B4).
    """
    if targets is not None:
        line_targets.check(*targets)
    if not isinstance(slug, str) or len(slug) > SLUG_LIMIT or not SLUG.fullmatch(slug):
        raise refuse("LINE_SLUG_INVALID", f"invalid line slug {slug!r}",
                     expected=f"lowercase ASCII words joined by hyphens, at most {SLUG_LIMIT} characters")
    try:
        candidate = strategies.read_candidate(conn, start)
    except Refusal as exc:
        if exc.code == "UNKNOWN_CANDIDATE":
            raise refuse("START_NOT_FOUND", f"no candidate {start} to start the line from", missing=(start,)) from exc
        raise
    try:
        facts = market(market_at or "head")
    except Refusal as exc:
        raise refuse("MARKET_DAY_UNRESOLVED", f"market reference {market_at!r} did not resolve ({exc.code})",
                     missing=(str(market_at),)) from exc
    if not facts.get("market_day") or not facts.get("universe_rule"):
        raise refuse("MARKET_DAY_UNRESOLVED", f"market reference {market_at!r} has no market day with a universe rule",
                     missing=(str(market_at),))
    latest_day = facts.get("latest_complete_day")
    if latest_day is None:
        raise refuse("MARKET_DAY_UNRESOLVED", f"market reference {market_at!r} has no complete day",
                     missing=(str(market_at),))
    if today is None:
        (today,), = conn.rows("SELECT DATE(UTC_TIMESTAMP())")
    trial_id = precheck(conn, candidate["source_sha256"])
    if trial_id is None:
        raise refuse("SOURCE_PRECHECK_REQUIRED", f"{start} has no precheck that completed cleanly", missing=(start,))
    covered = facts["covered"](conn, trial_id)
    window_start, window_end = development_period(today, latest_day, covered)
    assert covered is not None  # development_period refuses a start the market never covered
    choice = {"name": slug, "start_source_sha256": candidate["source_sha256"], "market_day": facts["market_day"],
              "universe_rule": facts["universe_rule"], "dev_start": window_start.isoformat(),
              "dev_end": window_end.isoformat()}

    def insert(c, operation):
        if precheck(c, candidate["source_sha256"]) != trial_id:  # sealed since the read: the window came from another
            raise refuse("CONCURRENT_WRITE", f"a precheck of {start} was sealed while the line was being chosen")
        if c.rows("SELECT 1 FROM research_line WHERE name = %s", (slug,)):
            raise refuse("LINE_CONFLICT", f"a line named {slug} already exists with another choice; name this "
                                          "direction with another slug", missing=(slug,))
        c.rows("INSERT INTO research_line (name, start_source_sha256, market_day, universe_rule, dev_start, dev_end, "
               "op_id) VALUES (%s, %s, %s, %s, %s, %s, %s)", (*choice.values(), operation))
        (line_id,), = c.rows("SELECT LAST_INSERT_ID()")
        if targets is not None:
            set_targets(c, line_id, *targets)
        return {"line_id": line_id}

    def replay(c, row):
        open_line(c, row["line_id"])  # LINE_ENDED for a closed line, not a replay that drops new targets (#4064)
        if targets is not None:
            set_targets(c, row["line_id"], *targets)
        return {"line_id": row["line_id"]}

    written = db.write(conn, "select_line", choice, "research_line", insert, replay)
    line = read_line(conn, written["record"]["line_id"])
    # a replay states the years the line opened with: the precheck read then, not a later one (line_covered)
    opening = opening_precheck(conn, line) if written["replayed"] else None
    opened = (facts["covered"](conn, opening) if opening is not None else None) or covered
    return {"line": line["name"], "line_id": line["line_id"], "market_day": line["market_day"],
            "universe_rule": line["universe_rule"], "op_id": written["op_id"], "created": not written["replayed"],
            "targets": line_targets.targets_for(conn, line["line_id"]), "veto_years": veto_years(
                date.fromisoformat(line["dev_start"]), date.fromisoformat(line["dev_end"]), opened)}


def line_trials(conn: db.LedgerConnection, line: str | int, since_commit: str | None = None) -> dict:
    """Research trials of a line, invalid and interrupted ones included. With `since_commit`, only trials added
    after it."""
    record = read_line(conn, line)
    found = [trial_id for (trial_id,) in conn.rows("SELECT trial_id FROM trial WHERE purpose = 'research' AND "
                                                   "line_id = %s ORDER BY trial_id", (record["line_id"],))]
    if since_commit is not None:
        since = db.resolve_commit(conn, since_commit)
        added = {trial_id for (trial_id,) in conn.rows(
            "SELECT to_trial_id FROM dolt_diff(%s, %s, 'trial') WHERE diff_type = 'added'", (since, "WORKING"))}
        found = [trial_id for trial_id in found if trial_id in added]
    return {"trials": found, "count": len(found)}


# The closing history test

def veto_year_start(end: date) -> date:
    """The first day of the veto year ending at `end` (exclusive), a quarter start: the same day a year earlier. A
    veto year is cut from the development period's start, not the calendar: the user's 2026-11-21 reserve of four
    quarters before a longer period is one whole year, which a calendar cut gave only when the period started in
    January (0.5.0 release run, 2026-11-22: market from 2020-01, period 2021-10, no whole veto year)."""
    return date(end.year - 1, end.month, end.day)


def veto_years(dev_start: date, dev_end: date, covered: date) -> list[dict]:
    """The veto years of a line's closing history test as `line select` states them: history_segments cut at the
    start's coverage (`covered`, covered_from of the data its precheck required), each {year (label), start, end,
    whole}. A part year without a passed run blocks a passing verdict, else it counts in none: a line with no whole
    year is judged on its holdout alone (report.history); the Agent learns it before research starts."""
    return [{"year": item["label"], "start": item["start"].isoformat(), "end": item["end"].isoformat(),
             "whole": item["start"] == veto_year_start(item["end"])}
            for item in history_segments(dev_start, dev_end, covered, dev_end) if item["kind"] == "veto"]


def history_segments(dev_start: date, dev_end: date, first_day: date, after_last: date) -> list[dict]:
    """The trade segments of a line's closing history test (line-close-history-test-20261110.zh.md 3.4): the veto
    segments, each year (four quarters) counted back from the development period's start, the earliest cut at the
    market's `first_day` and each labelled by its first month (YYYY-MM); the period itself again, as the control; the holdout, the HOLDOUT_QUARTERS quarters after the
    period as one segment; and the forward segment from the holdout's end to `after_last` (the day after the
    market's latest complete day). The holdout and forward segment are cut at `after_last` and left out when
    empty. Each is {kind (veto | control | holdout | forward), label, start, end}, end exclusive."""
    segments: list[dict] = []
    end = dev_start
    while first_day < end:
        start = veto_year_start(end)
        segments.insert(0, {"kind": "veto", "label": f"{start:%Y-%m}", "start": max(start, first_day), "end": end})
        end = start
    segments.append({"kind": "control", "label": "development", "start": dev_start, "end": dev_end})
    held = holdout_end(dev_end)
    if dev_end < after_last:
        segments.append({"kind": "holdout", "label": "holdout", "start": dev_end, "end": min(held, after_last)})
    if held < after_last:
        segments.append({"kind": "forward", "label": "forward", "start": held, "end": after_last})
    return segments


SHORT_DAYS = 90  # about three months: a segment with fewer days left to trade is read on its drawdown alone
FUNDING_INTERVAL = timedelta(hours=8)  # Binance's usual funding interval; a shorter one holds a funding history sooner


def trade_window(segment: Mapping, earliest: datetime, warmup: timedelta) -> dict | None:
    """The window history_plan replays `segment` (history_segments) in: the run's `warmup` before a trade start no
    earlier than the segment's start or than `earliest` (the run's coverage start plus that warm-up), {input_start,
    trade_start, trade_end}; None when nothing of the segment is left to trade."""
    start = max(datetime.combine(segment["start"], time()), earliest)
    end = datetime.combine(segment["end"], time())
    return {"input_start": start - warmup, "trade_start": start, "trade_end": end} if start < end else None


def declared_holds(input_start: datetime, data_start: datetime, declared: Mapping[str, int]) -> datetime:
    """By dates alone, the first instant a source's declared WARMUP (`declared`, {period: bars, FUNDING:
    settlements} as engine.load.load_strategy reads it) can hold in a replay whose input starts at `input_start` on
    a market holding its contracts from `data_start`: n bars of a period P once floor(T, P) is n P after the first
    bar's open (engine.warmup.history_range), the 1-MINUTE bars and n funding settlements (the nth settled, one
    each FUNDING_INTERVAL) from the window's input, a longer period's klines from the contract's start, as an
    export holds them. Holes and a contract's later listing are not read, so the engine may start later; a contract
    settling more often holds its funding sooner."""
    from engine import warmup
    epoch, microsecond = datetime(1970, 1, 1), timedelta(microseconds=1)
    window, data = ((moment - epoch) // microsecond * 1000 for moment in (input_start, data_start))  # ns
    held = window
    for period, count in declared.items():
        funding = period == warmup.FUNDING
        step = FUNDING_INTERVAL // microsecond * 1000 if funding else warmup.period_ns(period)
        origin = window if funding or period == "1-MINUTE" else data
        if count > 0:  # the first bar opens, and the first settlement settles, at the first step from the origin
            held = max(held, -(-origin // step) * step + (count - funding) * step)
    return epoch + timedelta(microseconds=held // 1000)


def warmup_reach(dev_start: date, dev_end: date, first_day: date, after_last: date, covered: date | None,
                 warmup: timedelta, declared: Mapping[str, int]) -> list[dict]:
    """The segments of a line's closing history test (history_segments on the market's `first_day` and
    `after_last`) that a source declaring `declared` cannot trade, or trades fewer than SHORT_DAYS days of, because
    its history starts before the market's data or the window's input, by dates alone (#5437): each window as
    history_plan plans it (trade_window from the inputs' coverage start `covered`, else `first_day`, plus the run's
    `warmup`), traded from declared_holds there. Each {kind, label, start, end, trade_from (None when nothing is
    left), days}; a segment the calendar or the run's coverage and warm-up alone leave short, or without a window,
    is not named. A report, refusing nothing: `line history` marks such a veto year untradable or reads it on its drawdown
    alone."""
    data_start = datetime.combine(max(first_day, covered or first_day), time())
    found = []
    for segment in history_segments(dev_start, dev_end, first_day, after_last):
        window = trade_window(segment, data_start + warmup, warmup)
        if window is None:  # no segment to replay (history_plan), whatever the source declares
            continue
        held = max(window["trade_start"], declared_holds(window["input_start"], data_start, declared))
        trade_from = held if held < window["trade_end"] else None
        days = 0 if trade_from is None else (window["trade_end"] - trade_from).days
        if days < SHORT_DAYS and (trade_from is None or trade_from > window["trade_start"]):
            found.append({"kind": segment["kind"], "label": segment["label"], "start": segment["start"].isoformat(),
                          "end": segment["end"].isoformat(),
                          "trade_from": None if trade_from is None else trade_from.isoformat(), "days": days})
    return found


def history_participants(conn: db.LedgerConnection, line_id: int) -> list[dict]:
    """The participants of a line's closing history test: every source with a passed research run on the line
    written before the line's first history trial (all of them while it has none), each with its latest such
    run, oldest source first. The test replays and judges those whose run carries economic evidence
    (report.history.candidates)."""
    return conn.dicts(
        "SELECT t.source_sha256, MAX(t.trial_id) AS trial_id FROM trial t JOIN run r ON r.trial_id = t.trial_id "
        "WHERE t.purpose = 'research' AND t.line_id = %s AND r.status = 'passed' AND t.trial_id < COALESCE("
        "(SELECT MIN(h.trial_id) FROM trial h WHERE h.purpose = 'history' AND h.line_id = %s), t.trial_id + 1) "
        "GROUP BY t.source_sha256 ORDER BY MIN(t.trial_id)", (line_id, line_id))


def require_not_closing(conn: db.LedgerConnection, line_id: int, why: str = "it has a history trial") -> None:
    """LINE_ENDED once the line's closing has begun: its first history trial fixed the candidates of its closing
    history test, so it takes no new research registration (the user's option B, 2026-11-11) and no research run
    of a grid point registered before (the user, 2026-11-11). `why` ends the message."""
    if conn.rows("SELECT 1 FROM trial WHERE purpose = 'history' AND line_id = %s LIMIT 1", (line_id,)):
        name = read_line(conn, line_id)["name"]
        raise refuse("LINE_ENDED", f"the closing of {name} has begun: {why}", missing=(name,))


class HistoryBinder:
    """The binder ledger.open_trial calls for a history trial: the line must still be open (LINE_ENDED), and a trial
    on another image than its research run's is on the one image the line's test moved to (HISTORY_IMAGE_FIXED), so
    two `line history --runtime` at once cannot move it to two."""

    def __init__(self, line_id: int):
        self.line_id = line_id
        self.registration = {"history_line_id": line_id}

    def __call__(self, conn: db.LedgerConnection, row) -> dict:
        record = open_line(conn, self.line_id)
        own, moved = run_images(conn, self.line_id).get(row["source_sha256"]), closing_image(conn, self.line_id)
        if own not in (None, row["image_ref"]) and moved not in (None, row["image_ref"]):
            raise image_fixed(record["name"], row["image_ref"], moved)
        return {"line_id": self.line_id}


def history_trials(conn: db.LedgerConnection, line_id: int) -> list[dict]:
    """The line's history trials with their run's status and failure_reasons (None while it has no run), in trial
    order."""
    return conn.dicts("SELECT t.trial_id, t.source_sha256, t.image_ref, t.input_start, t.trade_start, t.trade_end, r.status, "
                      "r.failure_reasons FROM trial t LEFT JOIN run r ON r.trial_id = t.trial_id WHERE t.purpose = 'history' AND t.line_id = %s "
                      "ORDER BY t.trial_id", (line_id,))


def clean_precheck(conn: db.LedgerConnection, source_sha256: str, sealed_by: str | None = None) -> int | None:
    """The trial ID of the source's latest precheck that completed cleanly (execution.completed_cleanly), of those
    whose capture was sealed by commit `sealed_by` when given; None without one. select_line's `precheck`."""
    sealed = ("" if sealed_by is None else " AND trial_id IN (SELECT to_trial_id FROM dolt_diff_trial_capture WHERE "
              "diff_type = 'added' AND to_commit IN (SELECT commit_hash FROM dolt_log(%s)))")
    ids = [trial_id for (trial_id,) in conn.rows("SELECT trial_id FROM trial WHERE source_sha256 = %s AND purpose = "
                                                 f"'precheck'{sealed}", (source_sha256, *([sealed_by] if sealed else [])))]
    captures = execution.read_captures(conn, ids, listing=True)
    for trial_id in sorted(ids, reverse=True):
        capture = captures[trial_id]
        if isinstance(capture, Refusal) and capture.code != "EXECUTION_IDENTITY":
            raise capture
        if not isinstance(capture, Refusal) and execution.completed_cleanly(capture):
            return trial_id
    return None


def image_fixed(name: str, image: str, moved: str | None) -> Refusal:
    return refuse("HISTORY_IMAGE_FIXED", f"the closing history test of {name} already moved to {moved}",
                  missing=(image,), expected=moved)


def run_images(conn: db.LedgerConnection, line_id: int) -> dict[str, str]:
    """The image_ref of the research run each of the line's history_participants is replayed from, by source."""
    runs = {item["trial_id"]: item["source_sha256"] for item in history_participants(conn, line_id)}
    return {runs[trial_id]: image for trial_id, image in conn.rows_in(
        "SELECT trial_id, image_ref FROM trial WHERE trial_id IN ()", sorted(runs))}


def closing_image(conn: db.LedgerConnection, line_id: int) -> str | None:
    """The corrected image the line's closing history test moved to (`line history --runtime`, #5317): the one of its
    first history trial on another image than its participant's research run (HistoryBinder lets no second one in);
    None while each replays on its own."""
    own = run_images(conn, line_id)
    return next((row["image_ref"] for row in history_trials(conn, line_id)
                 if own.get(row["source_sha256"], row["image_ref"]) != row["image_ref"]), None)


def opening_precheck(conn: db.LedgerConnection, record: Mapping) -> int | None:
    """The precheck `line select` read the line's coverage from: its start's latest clean precheck sealed by the
    commit that added the line, so a later precheck does not move it (clean_precheck); None without one."""
    added = conn.rows("SELECT to_commit FROM dolt_diff_research_line WHERE to_line_id = %s AND diff_type = 'added' "
                      "LIMIT 1", (record["line_id"],))
    return clean_precheck(conn, record["start_sha256"], added[0][0] if added else None)


def line_covered(conn: db.LedgerConnection, record: Mapping, market: Mapping) -> date | None:
    """The line's coverage start: run_covered of its opening_precheck on `market`; None without one."""
    trial_id = opening_precheck(conn, record)
    return None if trial_id is None else run_covered(conn, trial_id, market)


def history_plan(conn: db.LedgerConnection, line_id: int, first_day: date, after_last: date,
                 market: Mapping, participants: list[dict], image: str | None = None) -> list[dict]:
    """Every pair of participant and segment of the line's closing history test (`participants`: the
    history_participants the test replays; history_segments), participant by participant: the segment with the
    participant's `source_sha256`, its research run `trial_id`, `window` (input_start, trade_start, trade_end: the
    run's warm-up before a trade start no earlier than the segment's or than the run's coverage start plus that
    warm-up; None when nothing of the segment is left to trade), `done` (the latest history trial with a run that
    covers it, or None), `status` (that run's), `image` (the one it replays on) and `moved` (not its run's own). That is the research run's, unless
    the test moves (`image`) or has moved (closing_image) to a corrected one: then every segment of every participant
    is replayed there, a run on an earlier image covers none of them, and the period is also replayed on the research
    run's own image (labelled so), which alone can reproduce that run. The run's coverage start is the later of the market's
    `first_day` and its run_covered on `market` (registration.seams.coverage, `listed`: from the pool's first
    universe month, or its named contracts' listing, holding the data the run required), the first day when there
    is none: a year before it is no veto year to replay. A forward segment is covered by any history run trading from the holdout's end: its end moves with
    the market. A veto segment's `uncovered` is true when the line's coverage (line_covered) holds its year whole but
    the participant's does not: the run required data or named contracts the line's start did not, so that year
    reads nothing of it."""
    record = read_line(conn, line_id)
    dev_start, dev_end = date.fromisoformat(record["dev_start"]), date.fromisoformat(record["dev_end"])
    segments = history_segments(dev_start, dev_end, first_day, after_last)
    ran = [row for row in history_trials(conn, line_id) if row["status"] is not None]
    moved = image or closing_image(conn, line_id)
    line_from = max(first_day, line_covered(conn, record, market) or first_day)
    starts = {row["trial_id"]: row for row in conn.rows_in(
        "SELECT trial_id, image_ref, input_start, trade_start FROM trial WHERE trial_id IN ()",
        sorted({participant["trial_id"] for participant in participants}), dicts=True)}
    known: dict = {}
    plan = []
    for participant in participants:
        trial = starts[participant["trial_id"]]  # a participant is a run's trial
        warmup = trial["trade_start"] - trial["input_start"]
        covered = run_covered(conn, participant["trial_id"], market, listed=True, known=known) or first_day
        earliest = datetime.combine(max(first_day, covered), time()) + warmup
        own_from = max(first_day, covered)
        own = [row for row in reversed(ran) if row["source_sha256"] == participant["source_sha256"]]
        here = moved or trial["image_ref"]
        for segment, on in [*((segment, here) for segment in segments), *(
                ({**segment, "label": f"{segment['label']} on the run's own image"}, trial["image_ref"]) for segment in segments
                if segment["kind"] == "control" and here != trial["image_ref"])]:
            window = trade_window(segment, earliest, warmup)
            start, end = (window["trade_start"], window["trade_end"]) if window else (None, None)
            if segment["kind"] == "forward":
                done = next((row for row in own if row["image_ref"] == on and row["trade_start"] >= datetime.combine(
                    holdout_end(dev_end), time())), None)
            else:
                done = next((row for row in own if window is not None and row["image_ref"] == on
                             and (row["trade_start"], row["trade_end"]) == (start, end)), None)
            year = veto_year_start(segment["end"])
            uncovered = segment["kind"] == "veto" and line_from <= year < own_from
            plan.append({**segment, "source_sha256": participant["source_sha256"], "uncovered": uncovered, "image": on,
                         "moved": on != trial["image_ref"], "trial_id": participant["trial_id"], "window": window,
                         "done": done["trial_id"] if done else None, "status": done["status"] if done else None})
    return plan


# Closing lines

def close_line(profile: db.LedgerProfile, line: str, summary: bytes,
               market_days: Callable[[str], tuple[date, date, Mapping]],
               candidates: Callable[[db.LedgerConnection, int], list[dict]] = history_participants) -> dict:
    """End the line `line` with the Agent's summary (UTF-8, at most SUMMARY_LIMIT bytes, stored without
    surrounding blank space); the same summary again is a replay, another one LINE_CLOSED (a closing is never
    replaced). HISTORY_INCOMPLETE until every segment of its closing history test (history_plan, with
    `market_days(the line's market day)`: the market's first day, the day after its latest complete day and
    registration.seams.coverage there, where `line history` runs by default, #4549) has a history run.
    `candidates` gives the participants the test replays: every one by default; the product passes those whose
    run carries economic evidence (report.history.candidates)."""
    with db.connect(profile, "writer") as conn:
        record = read_line(conn, line)
        days = market_days(str(record["market_day"]))  # an unknown line and the market are refused before the summary
        try:
            text = summary.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise refuse("LINE_SUMMARY_INVALID", "the summary is not UTF-8", expected="UTF-8 text") from exc
        text = text.strip()
        if not text or len(summary) > SUMMARY_LIMIT:
            raise refuse("LINE_SUMMARY_INVALID", "the summary is empty or too long",
                         expected=f"1 to {SUMMARY_LIMIT} bytes of UTF-8 text")
        if record["closed"]:
            if record["summary"] != text:
                raise refuse("LINE_CLOSED", f"{record['name']} is already closed", missing=(record["name"],))
        else:
            left = [item for item in history_plan(conn, record["line_id"], *days,
                                                  candidates(conn, record["line_id"]))
                    if item["window"] is not None and item["done"] is None]
            if left:
                raise refuse("HISTORY_INCOMPLETE", f"{len(left)} segments of the closing history test of "
                                                   f"{record['name']} have no history run; run `line history` first",
                             missing=tuple(f"{item['source_sha256'][:12]}:{item['label']}" for item in left[:20]))

        def insert(c, op):
            c.rows("INSERT INTO line_close (line_id, summary, op_id) VALUES (%s, %s, %s)",
                   (record["line_id"], text, op))
            return {"line_id": record["line_id"]}

        written = db.write(conn, "close_line", {"line_id": record["line_id"], "summary": text}, "line_close", insert)
        closed = read_line(conn, record["line_id"])
    return {"line": closed["name"], "line_id": closed["line_id"], "closed_at": closed["closed_at"],
            "ledger_commit": written["commit"], "replayed": written["replayed"]}
