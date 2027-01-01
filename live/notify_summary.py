"""The daily Telegram summary's text (live.notify sends it): each environment's wallet, open positions and fills."""

from __future__ import annotations

from datetime import datetime, UTC

from ledger import native_reports
from live import runs


def demo(run: dict) -> bool:
    """A run on Binance Demo Trading (its manifest's config.environment): never the real account."""
    return (run.get("config") or {}).get("environment") == "demo"


def title(run: dict) -> str:
    return "Demo" if demo(run) else "Live"


def timestamp(value) -> int | None:
    return int(value) if isinstance(value, str) and value.isdigit() else None


def wallet_of(facts: list[dict]) -> tuple[int, str, str] | None:
    """The newest observed USDT wallet among the runs read: (observed_ns, wallet, run_id)."""
    observed = [(ns, account["usdt_wallet"], run["run_id"]) for run in facts
                if (account := run.get("account")) and account.get("usdt_wallet") is not None
                and (ns := timestamp(account.get("observed_ns"))) is not None]
    return max(observed) if observed else None


def summary(facts: list[dict], day: str) -> str:
    """One section per environment with a run active on `day`: the real account's and Binance Demo Trading's wallets,
    positions and fills never add up."""
    sections = []
    for environment in ("Live", "Demo"):
        group = [run for run in facts if title(run) == environment]
        if any(active(run, day) for run in group):
            sections.append(_section(group, day, environment))
    return "\n\n".join(sections)


def _section(facts: list[dict], day: str, environment: str) -> str:
    wallet = wallet_of(facts)
    when = datetime.fromtimestamp(wallet[0] // 10**9, UTC).strftime("%Y-%m-%d %H:%M UTC") if wallet else ""
    lines = [f"{environment} daily summary for {day} (UTC)"
             + (", Binance Demo Trading, not the real account" if environment == "Demo" else ""),
             f"Wallet: {wallet[1]} USDT, observed {when} by run {wallet[2]}" if wallet else "Wallet: no account observation"]
    open_rows, unread = [], []
    for run in facts:
        if _unread(run) or _ended_unread(run, day):
            unread.append(run["run_id"])
        if (run.get("host") or {}).get("state") in runs.ENDED:
            continue  # an ended run's flat end is proven; its events are not positions now
        if _unread(run):
            journal = _evidence(run, "native").get("state")
            writing = journal == "changed" or journal == "missing" and (run.get("host") or {}).get("state") == "running"
            open_rows.append(f"{run['run_id']} " + ("not known yet, its events were being written" if writing else
                                                    "unknown, its events cannot be read") + ": check Binance")
        latest: dict[str, dict] = {}
        for row in run.get("positions") or []:
            if row.get("position_id"):
                latest[row["position_id"]] = row
        open_rows += [f"{run['run_id']} {row.get('instrument_id') or row['position_id']} {row.get('side') or '?'} "
                      f"{row.get('quantity') or '?'}" for row in latest.values() if row.get("event_type") != "PositionClosed"]
    lines.append("Open positions (no recorded close): " + ("; ".join(open_rows) if open_rows else "none"))
    fills = sum((run.get("daily_fills") or {}).get(day, 0) for run in facts)
    lines.append(f"Fills: {fills}" + (f", without those of {', '.join(unread)}, which could not be read" if unread else ""))
    return "\n".join(lines)


def _evidence(run: dict, source: str) -> dict:
    """How views.observed read one of the run's records: its state and its latest row's time."""
    return next((row for row in run.get("evidence") or [] if row["source"] == source), {})


def _ended_unread(run: dict, day: str) -> bool:
    """Whether the run traded, ended flat and may have filled on `day`, while its journal could not be read: it was
    archived, the last thing its lifecycle records, no earlier than that day, or is not archived yet."""
    host = (run.get("host") or {}).get("state")  # None beside a damaged journal: views.observed then asks no host
    last = timestamp(_evidence(run, "lifecycle").get("observed_ns"))
    return (run.get("daily_fills") is None
            and (host in runs.FLAT.values() or host is None and _evidence(run, "native").get("state") not in {None, "missing"})
            and ((run.get("custody") or {}).get("archived") is not True
                 or last is None or native_reports.utc_day(last) >= day))


def _unread(run: dict) -> bool:
    """Whether the run's journal could not be read while it may hold the account."""
    host = run.get("host") or {}
    return (run.get("positions") is None and host.get("state") not in {"prepared", *runs.ENDED}
            and host.get("account_owned") is not False)


def active(run: dict, day: str) -> bool:
    """Whether the run was running, filled or ended on `day` (UTC): a minute's result, a fill, a start or its end
    that day. One whose journal or minutes are unread counts, so a summary is never left out for want of a read."""
    minutes = run.get("minute_results")
    if _unread(run) or (run.get("host") or {}).get("state") == "running" and not minutes:
        return True
    times = [timestamp(minute) for minute, _ in minutes or []]
    times += [timestamp(row.get("observed_ns")) for row in run.get("restarts") or []]
    times.append(timestamp((run.get("terminal") or {}).get("observed_ns")))
    if _ended_unread(run, day):  # its lifecycle's last row, its archive, tells the day it ended
        times.append(timestamp(_evidence(run, "lifecycle").get("observed_ns")))
    return day in (run.get("daily_fills") or {}) or any(type(ns) is int and native_reports.utc_day(ns) == day for ns in times)
