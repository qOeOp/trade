"""Telegram notices of retained Live run facts, sent by the control; never a venue call or a run effect.

Private files under LIVE_ROOT/notify (0700), written only by the control and its fixed CLI:
- telegram.json (0600): the bot token and the one private chat it is bound to. Saved only with its chat.
- state.json (0600): what has been sent, so a restart or a second control never resends.
- lock: one sender per tick; the settings commands wait up to WAIT seconds for it.
No read route returns the token, and it never reaches a log, argv, env or exception text. The call and the
settings read are deploy/telegram.py, which the host's release tick shares for its failure notices.
docs/plans/live-telegram-notify-20261110.zh.md records the decision.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext, suppress
import copy
from datetime import date, timedelta
import os
from pathlib import Path
import re
import stat
import time
import urllib.parse

from engine.live_errors import LiveRefusal
from engine.warmup_log import utc
from deploy.telegram import RETRIED, TOKEN, Failure, settings as saved_settings, telegram
from ledger import native_reports
from engine.config import MINUTE_NS
from live import configuration, daily, runs, state, views
from live.notify_summary import active, demo, summary, timestamp, title, wallet_of


ACTIONS = frozenset({"notify_save", "notify_test", "notify_remove"})
REASON = re.compile(r"[A-Za-z0-9_.:-]{1,64}\Z")
FORMAT = "live-notify-v1"
FRESH: dict = {"format": FORMAT, "done": [], "attempts": {}, "closed": [], "last_sent_ns": None,
               "last_error": None, "dropped": 0}
BACKOFF_NS = 10 * 10**9  # doubles per failure up to MAX_BACKOFF_NS; only a refused message (4xx outside RETRIED) is dropped
MAX_BACKOFF_NS = 300 * 10**9
MAX_PER_TICK = 5
TOGETHER = 20  # more of a run's fills than this held back (_hold) are told in one message, not one by one
LATE_NS = 120 * 10**9  # a notice told this long after its event says when that was
WAIT = 30  # seconds a settings command waits for a sending control
DAILY = "@daily:"  # a run ID never holds "@", so a run's "<run_id>:" keys never match a summary key
FINAL = frozenset({"clean_stopped", "reconciled_flat", "venue_flat", "not_armed"})
NAMES = {"clean_stopped": "stopped flat", "reconciled_flat": "reconciled flat", "venue_flat": "flat at Binance",
         "not_armed": "ended before arming, no order placed"}
PAGE = re.compile(r"https://[a-z0-9]([a-z0-9.-]*[a-z0-9])?\Z")  # TRADE_PAGE, set by the release on the control


Call = Callable[[str, str, dict], dict]


def _store():
    return state.fail("LIVE_NOTIFY_STORE", "the private notification settings are unavailable")


def _private(path: Path, kind: int) -> bool:
    """Metadata only. Absent is False; anything but a private file or directory of this kind is unavailable."""
    try:
        mode = path.lstat()
    except FileNotFoundError:
        return False
    if stat.S_IFMT(mode.st_mode) != kind or mode.st_mode & 0o077:
        raise _store()
    return True


def _replace(path: Path, data: bytes) -> None:
    try:
        state.replace(path, data)
    except OSError:
        raise _store() from None


def _settings(directory: Path) -> tuple[str, int]:
    try:
        found = saved_settings(directory)
    except ValueError:
        raise _store() from None
    if found is None:
        raise state.fail("LIVE_NOTIFY_UNCONFIGURED", "no Telegram bot token is saved")
    return found


def _load(directory: Path) -> dict:
    path = directory / "state.json"
    if not _private(path, stat.S_IFREG):
        return copy.deepcopy(FRESH)
    try:
        value = state.read(path)
    except Exception:
        raise _store() from None
    if value.get("format") != FORMAT or set(value) != set(FRESH):
        raise _store()
    return value


def _save(directory: Path, value: dict) -> None:
    _replace(directory / "state.json", state.encode(value))


def view(root: Path) -> dict:
    """The page's nonsecret status; reads only metadata of the token file."""
    result: dict = {"configured": False, "last_sent_ns": None, "last_error": None, "dropped": 0}
    directory = root / "notify"
    try:
        if not _private(directory, stat.S_IFDIR):
            return result
        result["configured"] = _private(directory / "telegram.json", stat.S_IFREG)
        record = _load(directory)
        error = record["last_error"]
        result.update(last_sent_ns=None if record["last_sent_ns"] is None else str(record["last_sent_ns"]),
                      last_error=None if error is None else {"code": error["code"], "at_ns": str(error["at_ns"])},
                      dropped=record["dropped"])
    except Exception:
        result["last_error"] = {"code": "unavailable", "at_ns": None}
    return result


def _chats(updates: dict) -> set[int]:
    chats = set()
    for update in updates.get("result") or []:
        for name in ("message", "edited_message"):
            message = update.get(name) if isinstance(update, dict) else None
            chat = message.get("chat") if isinstance(message, dict) else None
            if isinstance(chat, dict) and chat.get("type") == "private" and type(chat.get("id")) is int:
                chats.add(chat["id"])
    return chats


def execute(config: configuration.Configuration, action: str, body: dict, *, call: Call = telegram,
            admitted: Callable[[], AbstractContextManager] = nullcontext) -> dict:
    """The page's settings commands. Not account operations: no request journal, and every write is made inside
    `admitted` (the control's release admission), never across a Telegram call."""
    if action == "notify_save":
        configuration.fields(body, {"bot_token"})
        token = body["bot_token"]
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            raise state.fail("LIVE_NOTIFY_TOKEN", "the bot token is malformed")
    elif action in ACTIONS:
        configuration.fields(body, set())
    else:
        raise configuration.fail()
    directory = state.private_directory(config.root / "notify")
    with state.lock(directory / "lock", blocking=False, wait=WAIT, regular=_store) as acquired:
        if not acquired:
            raise state.fail("LIVE_NOTIFY_BUSY", "another control is sending notifications")
        if action == "notify_remove":
            with admitted():
                for name in ("telegram.json", "state.json"):
                    path = directory / name
                    _private(path, stat.S_IFREG)
                    path.unlink(missing_ok=True)
                state.fsync_parent(directory / "telegram.json")
                _UNSAVED.clear()  # a chat saved later starts with no history
                _WAITING.clear()
            return view(config.root)
        record = _load(directory)
        if action == "notify_save":
            try:
                chats = _chats(call(token, "getUpdates", {"timeout": 0}))
            except Failure as exc:
                raise (state.fail("LIVE_NOTIFY_TOKEN", "Telegram did not accept the bot token")
                       if exc.status in {401, 404} else state.fail("LIVE_NOTIFY_TELEGRAM", "Telegram did not answer")) from None
            if not chats:
                raise state.fail("LIVE_NOTIFY_NO_CHAT", "no private chat has messaged this bot")
            if len(chats) > 1:
                raise state.fail("LIVE_NOTIFY_CHATS", "more than one private chat has messaged this bot")
            with admitted():
                _replace(directory / "telegram.json", state.encode({"bot_token": token, "chat_id": chats.pop()}))
            record["last_error"] = None
        else:
            token, chat = _settings(directory)
            now = time.time_ns()
            try:
                call(token, "sendMessage", {"chat_id": chat, "text": "Test message from the Live control. Run "
                                            "starts and ends, fills, runs needing attention and a daily summary "
                                            "come to this chat."})
            except Failure as exc:
                record["last_error"] = {"code": exc.code, "at_ns": now}
                with admitted():
                    _save(directory, record)
                raise state.fail("LIVE_NOTIFY_TELEGRAM", "Telegram did not deliver the test message") from None
            record.update(last_sent_ns=now, last_error=None)
        with admitted():
            _save(directory, record)
    return view(config.root)


# Messages. Each has a stable key; a key in `done` is never sent again.

def _source_name(run: dict) -> str:
    """The candidate version the run's manifest names, as the page shows it."""
    candidate = run.get("candidate") or {}
    return f"{candidate.get('strategy_id') or 'unknown'}@{candidate.get('revision') or '?'}"


def _inputs_damaged(root: Path, run: dict) -> bool:
    """Whether a whole manifest's declared inputs are missing, unreadable or changed, while the run may hold the
    account: the control then neither starts, reconciles nor checks the run (runs.read_manifest)."""
    if (run.get("host") or {}).get("account_owned") is False or any(
            item["source"] == "inputs" and item["state"] != "complete" for item in run.get("evidence") or []):
        return False
    try:
        runs.read_manifest(root, run["run_id"])
    except LiveRefusal as exc:
        return exc.code == "LIVE_IDENTITY_CHANGED"
    except Exception:  # never an error that keeps the other runs from being told
        return False
    return False


def collect(config: configuration.Configuration, skip: set[str]) -> list[dict]:
    """The browser-safe view of each retained run not yet closed (views.run_view), with its source name and safe stop
    reason."""
    result = []
    for run_id in state.listed(config.root):
        if run_id in skip:
            continue
        launched_ns = None  # read before the state: an ending is never told under a later launch's key
        with suppress(Exception):  # damaged records hide no run's notices
            launched_ns = (runs.latest_launch(state.directory(config.root, run_id)) or {}).get("observed_ns")
        try:
            run, reason = views.observed(config.root, run_id)
        except Exception:
            continue  # unknown this tick; never a reason to stop the others
        run["launched_ns"] = launched_ns
        run["source_name"] = _source_name(run)
        run["stop_reason"] = reason if isinstance(reason, str) and REASON.fullmatch(reason) else (
            None if reason is None else "other")
        run["inputs_damaged"] = _inputs_damaged(config.root, run)
        result.append(run)
    return result


PERSISTS_NS = 600 * 10**9  # a trouble is told once it has lasted this long: a restart or a brief outage has passed by then
DAMAGED_NS = 60 * 10**9  # damaged records: they do not mend, and only a line read while it is written looks damaged
QUIET_NS = 180 * 10**9  # a minute's result is written within two minutes of that minute's start (engine.live_lifecycle)
RECORDS = {"inputs": "manifest", "lifecycle": "lifecycle.jsonl", "custody": "account.jsonl", "native": "out/events.jsonl"}
_TROUBLES: dict[str, tuple[str, int]] = {}  # run ID -> its trouble's key and when this control first saw it


def _trouble(run: dict, now: int, refusal: str | None) -> tuple[str, str, int] | None:
    """What leaves a run without its strategy or its control and writes no record of its own, as (key, text, how long
    it must last): records that cannot be read while the run may hold the account, a run whose container Docker does
    not show, an interrupted run the control has not started again, and a trading one whose minutes stopped (its brake,
    its STOP and its exits run on the same timer and feed). A held start follows no prices and writes no minutes."""
    run_id, host = run["run_id"], run.get("host") or {}
    damaged = [RECORDS[item["source"]] for item in run.get("evidence") or []
               if item["source"] in RECORDS and (
                   item["state"] == "invalid"
                   # A run that ended with its own journal cut is `unresolved`, which is told by itself (#5455).
                   or item["state"] == "cut" and (item["source"] != "native" or host.get("state") == "running"))]
    if damaged and (run.get("custody") or {}).get("released") is not True:
        return f"{run_id}:unreadable", (
            f"cannot be read and needs attention now: {', '.join(damaged)} is damaged. Exposure may remain at Binance, "
            "and the control can neither finish the run nor free the account for another. Check the account at Binance; "
            "keep the records as they are and follow 'Unresolved Live runs' in live/README.md."), DAMAGED_NS
    if run.get("inputs_damaged"):
        return f"{run_id}:inputs", (
            "needs attention: one of its declared inputs (inputs/strategy.py or universe.json) is missing, unreadable "
            "or changed, so the control can neither start it again after an interruption nor reconcile it. A runner "
            "that is up goes on, and Request stop… still ends it. Put the original file back, and check the run's "
            "position at Binance."), DAMAGED_NS
    unread = any(item["source"] == "host" and item["state"] == "unknown" for item in run.get("evidence") or [])
    if unread and host.get("account_owned") is not False:
        return f"{run_id}:unseen", (
            "could not be looked up in Docker for over ten minutes, so the control can neither see whether it runs nor "
            "start it again. Check Docker on the host, and the run's position at Binance."), PERSISTS_NS
    restarts = run.get("restarts") or []
    latest: dict = restarts[-1] if restarts else {}
    held = next((row.get("held") for row in reversed(restarts) if row["event"] in ("resuming", "finishing")), None)
    if host.get("state") == "interrupted" and not (  # the limit's own notice said that the control waits up to an hour
            latest.get("event") == "restart_limited" and now - int(latest["observed_ns"]) < runs.HOUR_NS):
        return f"{run_id}:not-restarted:{latest.get('observed_ns', 0)}", (
            "was interrupted and has not started again for over ten minutes"
            + (f" ({refusal})" if refusal else "") + (", killed at its memory limit" if host.get("memory_killed") else "")
            + ". It closed no position and cancelled no stop at Binance, and "
            "nothing manages its exits now. The control keeps trying; look at the run, and at its position at Binance."), PERSISTS_NS
    if host.get("state") == "running" and host.get("mode") == "run" and not held:
        last = next((timestamp(minute) for minute, _ in reversed(run.get("minute_results") or [])), None)
        if last is None or now - last > QUIET_NS:
            return f"{run_id}:quiet:{last or latest.get('observed_ns', 0)}", (
                "is up but has written no minute result for over ten minutes: its runner is stuck or gets no mark "
                "price. Its strategy's exits, drawdown brake and Stop may not work; positions keep their exchange stops. "
                "Look at the run and at its position at Binance."), PERSISTS_NS
    return None


def watch(facts: list[dict], now: int, refusal: Callable[[str], str | None] = lambda _: None) -> None:
    """Give each run its `trouble` once that has lasted long enough. `refusal`: the code the control's last pass over
    the run was refused with. Kept in this process only: a control started again tells it that much later, and
    never twice (its key)."""
    for run in facts:
        code = refusal(run["run_id"])
        found = _trouble(run, now, code if code and REASON.fullmatch(code) else None)
        if found is None:
            _TROUBLES.pop(run["run_id"], None)
            continue
        key, since = _TROUBLES.get(run["run_id"], (None, now))
        if key != found[0]:
            since = now
        _TROUBLES[run["run_id"]] = found[0], since
        if now - since >= found[2]:
            run["trouble"] = found[:2]


def _shown_fills(run: dict) -> list[dict]:
    """The fills among the run's latest order rows (views.MAX_ROWS): a row leaves them as later ones come and never
    comes back, so a told fill's key is kept only while it is among them; one not told yet waits in _WAITING."""
    return [row for row in (run.get("orders") or [])[-views.MAX_ROWS:] if row.get("event_type") == "OrderFilled"]


def _fill_key(run: dict, row: dict) -> str:
    return f"{run['run_id']}:fill:{row.get('client_order_id')}:{row.get('trade_id')}:{row.get('ts_event')}"


# Each run's fills not told yet, oldest first, as key -> its row and whether it was held back (_hold). In this
# process only: a fill that leaves the shown rows before it is told is still told, unless the control restarts.
_WAITING: dict[str, dict[str, tuple[dict, bool]]] = {}
_LEFT: list[list[str]] = []  # _progress of the record this process last read or saved


def _progress(record: dict) -> list[list[str]]:
    """What only a control's sending or trying to changes, never a settings command: told keys alone can read as before once those
    of a long backlog have left the shown rows, but the message that waited no longer does."""
    return [list(record["done"]), sorted(record["attempts"])]


def _hold(facts: list[dict], done: set[str], failing: bool) -> None:
    """Take each run's shown fills not told yet into _WAITING. Held back are those there while a message waits to be
    tried again (`failing`), and those that have left the shown rows: no more than these wait to be told one by one."""
    for run in facts:
        shown, waiting = {_fill_key(run, row): row for row in _shown_fills(run)}, _WAITING.get(run["run_id"], {})
        for key, row in shown.items():
            waiting.setdefault(key, (row, False))
        _WAITING[run["run_id"]] = {key: (row, held or failing or key not in shown)
                                   for key, (row, held) in waiting.items() if key not in done}


def _together(run_id: str) -> list[str]:
    """The keys of the run's fills one message tells, sent under the first of them; none up to TOGETHER."""
    held = [key for key, (_, late) in _WAITING.get(run_id, {}).items() if late]
    return held if len(held) > TOGETHER else []


def _fill_messages(run: dict, name: str) -> list[tuple[str, str]]:
    rows = {key: row for key, (row, _) in _WAITING.get(run["run_id"], {}).items()}
    rows |= {_fill_key(run, row): row for row in _shown_fills(run)}
    result, held = [], _together(run["run_id"])
    if held:
        times = sorted(ns for key in held if (ns := timestamp(rows[key].get("ts_event"))) is not None)
        period = f" from {utc(times[0])} to {utc(times[-1])}" if times else ""
        result.append((held[0], f"{name}: {len(held)} fills{period} could not be told in time; this one message "
                                "stands for all of them."))
        for key in held:
            del rows[key]
    result.extend((key, f"{name} fill: {row.get('order_side') or 'side unknown'} "
                   f"{row.get('last_qty') or '?'} {row.get('instrument_id') or ''} at {row.get('last_px') or '?'}.")
                  for key, row in rows.items())
    return result


def _result(run: dict) -> str | None:
    return next((value for _, value in reversed(run.get("minute_results") or []) if value is not None), None)


def _link(run_id: str) -> str:
    """The run's page on this deployment's IDE (a phone opens it as the run's page), where the release names it."""
    page = os.environ.get("TRADE_PAGE", "")
    return f"\n{page}/?live={urllib.parse.quote(run_id, safe='')}" if PAGE.fullmatch(page) else ""


def messages(run: dict) -> list[tuple[str, str]]:
    """(key, text) for what this run's current facts say, in order, each ending with the run's page."""
    link = _link(run["run_id"])
    return [(key, text + link) for key, text in _messages(run)]


def _messages(run: dict) -> list[tuple[str, str]]:
    run_id, host = run["run_id"], run.get("host") or {}
    name = f"{title(run)} run {run_id} ({run.get('source_name')})"
    current, mode, terminal = host.get("state"), host.get("mode"), run.get("terminal") or {}
    reason = f" Stop reason: {run['stop_reason']}." if run.get("stop_reason") else ""
    result = []
    if current == "running" and mode in {"run", "reconcile"}:
        result.append((f"{run_id}:running:{mode}",
                       f"{name} started." if mode == "run" else f"{name} is reconciling with Binance."))
    result.extend(_gate_messages(run, name))
    result.extend(_restart_messages(run, name))
    result.extend(_brake_and_key_messages(run, name))
    result.extend(_compare_messages(run, name))
    if run.get("trouble"):
        key, text = run["trouble"]
        result.append((key, f"{name} {text}"))
    if current in FINAL:
        result = [(key, f"{text} The run has since ended: {NAMES[current]}.") for key, text in result]
    result.extend(_fill_messages(run, name))
    if current in FINAL:
        attention = []
        if type(host.get("exit_code")) is int and host["exit_code"] != 0:
            attention.append(f"exit code {host['exit_code']}")
        value = _result(run)
        text = f"{name} ended: {NAMES[current]}.{reason}" + (f" Result: {value} USDT." if value is not None else "")
        if attention:
            text += f" Needs attention: {', '.join(attention)}."
        result.append((f"{run_id}:ended:{current}", text))
    # A run may be reconciled again, so each reconciliation's ending is told: one with something open also after a flat one.
    ending = f"{run_id}:unresolved:{mode}" + (f":{run.get('launched_ns')}" if mode == "reconcile" else "")
    if current == "unresolved" and terminal.get("event") in runs.FLAT:
        result.append((f"{ending}:flat",
                       f"{name} did not end cleanly, but the account was flat when it ended. Reconcile account on the "
                       f"Live page frees the account.{reason}"))
    elif current == "unresolved":
        result.append((ending,
                       f"{name} is UNRESOLVED and needs attention now: exposure may remain at Binance and nothing "
                       f"will close it. Follow 'Unresolved Live runs' in live/README.md.{reason}"))
    return result


HELD = {"unknown_orders": "Binance holds orders this run does not know; every order on the contract was canceled",
        "account_mode": "the account's modes changed", "foreign": "the account holds a position or order of another symbol"}


# Why an entry was denied alone, for the denials the user is told of (views.TOLD_DENIALS).
DENIED = {"entry_account_incomplete": "Binance's answer about the account was incomplete",
          "entry_position_smaller": "Binance holds less of a position than the run's records. Working entries are canceled and entries stay closed until the two agree",
          "entry_equity_fell": "the open positions lost value while its account check ran, which took it past 3 times equity",
          "entry_margin_insufficient": "the account's free margin does not cover it",
          "entry_trigger_passed": "the price had passed its trigger before the order reached Binance",
          "entry_would_trade": "it is post-only and would have traded at once",
          "entry_never_arrived": "it was sent, but Binance has no such order: two checks a minute apart found neither it nor a position from it",
          "entry_over_with_lost": "with an entry of this contract that never reached Binance still counted, it passes 3 times equity"}


def _open(run: dict) -> str:
    """What a reopening opens: every contract but those that do not trade."""
    halted = run.get("halted") or []
    named = ", ".join(row["symbol"] + (f" ({row['status']})" if row["status"] else "") for row in halted)
    if not halted:
        return "entries are open"
    if {row["symbol"] for row in halted} >= set(run.get("symbols") or [None]):
        return f"entries stay closed, since no contract trades: {named}"
    return f"entries are open except on {named}"


def _gate_messages(run: dict, name: str) -> list[tuple[str, str]]:
    """Entries closed beyond a brief reconnect (engine.live_connection): a lost connection, a check that has not
    passed for ten minutes, a reason that holds them closed for the run, a contract not trading, and the reopening
    after a notice or once such a contract trades again; and an entry denied alone (DENIED), once a minute for each cause."""
    result, noticed = [], False
    for row in run.get("gate") or []:
        key = f"{run['run_id']}:gate:{row['observed_ns']}"
        event, reasons = row["event"], row.get("reasons") or []
        if event == "connection_lost":
            noticed = True
            result.append((key, f"{name}: a Binance connection has been down for over a minute. Entries are closed; "
                                "positions keep their exchange stops and the strategy's exits."))
        elif event == "entries_held":
            noticed = True
            result.append((key, f"{name}: entries are still closed after ten minutes: Binance and the run's records "
                                "do not agree yet."))
        elif event == "entries_closed" and reasons and reasons[0] == "bars_missing":
            noticed = True
            result.append((key, f"{name}: a bar is missing from the feed, so entries are closed. Positions keep their "
                                "exits; once the run holds nothing and no contract is paused, it starts again and "
                                "warms up on Binance's complete bars (a minute or two), then trades."))
        elif event == "entry_denied":
            key = f"{run['run_id']}:gate:{row['detail']}:{int(row['observed_ns']) // MINUTE_NS * MINUTE_NS}"
            noticed = noticed or row["detail"] == "entry_position_smaller"
            if all(key != told for told, _ in result):
                result.append((key, f"{name}: an entry was refused: {DENIED[row['detail']]}. This neither ends the "
                                    "run nor closes a position. The strategy misses this entry, so long and short may be uneven."))
        elif event == "entries_checking":
            noticed = True
        elif event == "entries_closed" and reasons and reasons[0] == "contract_status":
            symbol = row.get("symbol") or "a contract"
            why = (f"Binance lists {symbol} as {row['status']}" if row.get("status")
                   else f"the delisting time of {symbol} has come")
            result.append((key, f"{name}: {why}, so entries on it are closed: a new one from the strategy is denied and "
                                "the run goes on. Positions keep their exchange stops; if it only paused, entries on "
                                "it reopen once it trades again."))
        elif event == "entries_closed" and reasons and reasons[0] in HELD:
            noticed = True
            result.append((key, f"{name}: entries are closed for the rest of the run: {HELD[reasons[0]]}. "
                                "Positions keep their exits; stop the run to end it."))
        elif event == "contract_settled":
            what = f"{name}: Binance settled {row.get('symbol') or 'a contract'}, which it delisted"
            result.append((key, f"{what}, and closed the run's position there itself." if row.get("held", False) is None else
                                f"{what}, and the run cannot book that. It closes no other position because of it: it "
                                "holds them with their stops at Binance and opens nothing until the account is flat "
                                "or the run's set duration has passed, and then ends without trading again. Close "
                                "them at Binance to end it sooner, then start a new run." if row.get("held") else
                                f"{what}, and closed the run's position there itself. The run takes no more entries "
                                "on that contract and closes no other position because of it. If it cannot book the "
                                "settlement (one of several trades), it starts again, only to hold its other "
                                "positions; the next notices say so."))
        elif event == "orphan_orders":
            # The user's decision of 2026-11-13: told, never canceled by the run.
            result.append((key, f"{name}: it holds no position, but Binance has kept its reduce-only orders for over "
                                "ten minutes. Entries stay closed and the run cannot warm up again until they are "
                                "gone; cancel them at Binance if nothing needs them."))
        elif event == "stops_exceed_position":
            result.append((key, f"{name}: a stop on {row.get('symbol') or 'a contract'} at Binance holds more than its "
                                "position, and the run holds another position on the same side of that contract. If "
                                "that stop fills, it also closes part or all of the other one. The run goes on and "
                                "changes nothing; the strategy should have replaced or cancelled the stop."))
        elif event == "entries_opened" and noticed:
            noticed = False
            result.append((key, f"{name}: Binance and the run agree again; {_open(run)}."))
    return result


def _brake_and_key_messages(run: dict, name: str) -> list[tuple[str, str]]:
    """The drawdown brake firing (engine.live_brake) and the control's periodic key checks (live.control)."""
    result = []
    fired = (run.get("brake") or {}).get("fired")
    if fired:
        result.append((f"{run['run_id']}:brake",
                       f"{name} hit its drawdown brake: equity {fired.get('equity')} USDT is {fired.get('drawdown')} "
                       f"below its highest {fired.get('peak')} USDT. It closes its positions and stops; it is not "
                       f"started again."))
    for row in run.get("key_checks") or []:
        key = f"{run['run_id']}:key:{row['event']}:{row['observed_ns']}"
        if row["event"] == "key_check_failed":
            result.append((key, f"{name}: its API key failed the periodic check ({row.get('code')}). The run goes "
                                f"on; fix the key at Binance (no withdrawals, IP restricted) or stop the run."))
        else:
            result.append((key, f"{name}: its API key passes the periodic check again."))
    return result


COMPARE_GRACE_DAYS = 3  # an ended run is read this long for a comparison that never ends (live.daily)


def _seconds(ns) -> str:
    return f"{ns / 1e9:.0f} s" if isinstance(ns, int) else "none"


def _compare_messages(run: dict, name: str) -> list[tuple[str, str]]:
    """The control's daily comparison with a replay (live.daily): decisions it does not explain, the week's measures
    on Sundays' comparisons, and a comparison failing two days running. Nothing here stops a run."""
    record, run_id = run.get("compare") or {}, run["run_id"]
    day, current = record.get("day"), record.get("state")
    if not isinstance(day, str):
        return []
    result = []
    if current == "done" and record.get("unexplained_count"):
        first = (record.get("unexplained") or [{}])[0].get("at") or "?"
        result.append((f"{run_id}:compare:{day}",
                       f"{name}: replayed to the end of {day}, {record['unexplained_count']} of its decisions differ "
                       f"from the replay's with no known cause (the first at {first}). The run goes on; "
                       f"`live compare` shows each one."
                       + (" Demo prices are not the archive's: this is no evidence of consistency." if demo(run)
                          else "")))
    if current == "done" and date.fromisoformat(day).weekday() == 6:
        measures = record.get("measures") or {}
        holds = measures.get("holds") or {}
        slippage, apart = measures.get("adverse_slippage_bps"), measures.get("fills_apart")
        result.append((f"{run_id}:compare-week:{day}",
                       f"{name}, the week to {day} against its replay: {measures.get('groups', 0)} decisions, "
                       f"{record.get('unexplained_week', 0)} unexplained; entries the replay filled and Live did not: "
                       f"{measures.get('entries_unfilled', 0)}; partial fills: {measures.get('partial_fills', 0)}; "
                       f"mean adverse slippage: "
                       f"{'none sent alike' if slippage is None else f'{slippage:.1f} bps over {measures["fills_paired"]} fills sent alike'}"
                       f"{f' ({apart} left out: sent at another time or as another type)' if apart else ''}; "
                       f"fees Live less replay: {(measures.get('fees') or {}).get('difference') or 'none'} USDT; "
                       f"equity change Live less replay: "
                       f"{(measures.get('equity_change') or {}).get('difference') or 'none'} USDT; held entries: "
                       f"{holds.get('held', 0)} (median {_seconds(holds.get('held_ns_median'))}, "
                       f"p90 {_seconds(holds.get('held_ns_p90'))})."))
    if current == "failed" and (record.get("failures") or 0) >= 2:
        result.append((f"{run_id}:compare-failed:{day}",
                       f"{name}: its daily comparison with a replay has failed {record['failures']} days running "
                       f"({record.get('code') or 'unknown'}). The run is not affected."))
    return result


def _compared(run: dict, last: str | None, newest: str) -> bool:
    """Whether the comparison of an ended run's last day is final, or no longer awaited."""
    record = run.get("compare") or {}
    if last is None or (record.get("state") in daily.FINAL and isinstance(record.get("day"), str)
                        and record["day"] >= last):
        return True
    return DAILY + (date.fromisoformat(last) + timedelta(days=COMPARE_GRACE_DAYS)).isoformat() < newest


SETTLED = "It now ends, since it cannot book Binance's settlement of a delisted contract: start a new run to trade on."


def _restart_messages(run: dict, name: str) -> list[tuple[str, str]]:
    """An interruption, each start again of the same run (trading, or holding around an open position), what a held
    start's reads show of the stops at Binance, the account flat while held, and the control's limit on automatic
    starts (engine.live, design §3.4)."""
    texts = {"interrupted": "was interrupted without closing: it closed no position and cancelled no stop at "
                            "Binance, and the control starts the run again.",
             "finishing": "started again after it was killed while stopping: it closes its positions and is then over; "
                          "it does not trade.",
             "venue_flat_while_held": "is flat at Binance again; the next start trades.",
             "rewarming": "missed a bar and holds no position: it starts again to warm up on Binance's complete bars.",
             "restart_limited": "was interrupted more than 3 times within an hour, so the control waits, at most an hour, "
                                "before it starts the run again by itself: it closed no position and cancelled no stop "
                                "at Binance, and nothing checks them until then. Look at the run; you can start or stop "
                                "it sooner."}
    if (run.get("host") or {}).get("memory_killed"):
        texts["restart_limited"] += (" Its runner was last killed at its memory limit, so starting it again as it is will likely "
                                     "end the same way: stop it, and prepare a new run on fewer contracts.")
    result: list[tuple[str, str]] = []
    rewarming = False
    for row in run.get("restarts") or []:
        key, event = f"{run['run_id']}:restart:{row['event']}:{row['observed_ns']}", row["event"]
        text: str | None
        if event == "warmup":
            # Design §3.2 item 3: entries reopen once a start after a missing bar has warmed up again.
            text, rewarming = f"warmed up again after the missing bar; {_open(run)}." if rewarming else None, False
        elif event == "resuming" and rewarming and not row.get("held"):
            text = None  # said by the rewarming notice; the warm-up says when entries are open
        elif event == "venue_flat_while_held" and row.get("settled"):
            text = f"is flat at Binance again. {SETTLED}"
        elif event == "resuming" and not row.get("held"):
            text = (f"started again on a flat account. {SETTLED}" if row.get("settled") else
                    "started again on a flat account; it warms up and trades.")
        elif event in ("resuming", "held_covered", "held_uncovered"):
            text = row["text"]  # live.views held_text
        elif event == "rewarming" and row.get("retry"):
            # The user's decision of 2026-11-13: a failed warm-up after a missing bar starts the run once more.
            text, rewarming = ("could not warm up again after the missing bar; it starts once more to try again. If "
                               "that warm-up fails too, the run ends."), True
        else:
            text = texts.get(event)
            rewarming = rewarming or event == "rewarming"
        if text:
            result.append((key, f"{name} {text}"))
    return result


def _last_day(run: dict) -> str | None:
    """The run's latest day with a fill or its terminal event; it is read until the summary after that day."""
    terminal = timestamp((run.get("terminal") or {}).get("observed_ns"))
    days = [*(run.get("daily_fills") or {}), *([native_reports.utc_day(terminal)] if terminal is not None else [])]
    return max(days) if days else None


def _dated(key: str, text: str, now: int) -> str:
    """A notice of one recorded event (its key ends in when that was) told LATE_NS after it says when it was: what it
    says may have changed since, which only later notices tell."""
    parts = key.split(":")
    at = timestamp(parts[-1]) if parts[1] in {"gate", "restart", "key"} else None
    return text if at is None or now - at <= LATE_NS else f"Told late, this was at {utc(at)}: {text}"


def _log(line: str) -> None:
    print(line, flush=True)


def _why(exc: Failure) -> str:
    """A failed Telegram call in words: its HTTP status, or what kind of failure it was."""
    if exc.status is not None:
        return f"Telegram answered HTTP {exc.status}"
    return {"network": "Telegram could not be reached", "response": "Telegram's answer could not be read"}[exc.code]


# Keys sent whose save failed (a full disk): not sent again by this control, and saved with the next save that works.
_UNSAVED: set[str] = set()


def step(record: dict, facts: list[dict], now: int, send: Callable[[str], object],
         save: Callable[[], None], stop: Callable[[], bool] = lambda: False, log: Callable[[str], None] = _log) -> None:
    """Send what is new in one order, saving after each change: every run's fills and flat end after the other notices
    (one of those may need the user now), the daily summary after them all. A failure ends the tick; it is retried later.
    Each attempt's text and outcome is also printed to the control's log (`log`), which the host journal keeps:
    state.json keeps only the keys.

    The first pass after enabling (no summary key in `done` yet) records the current facts as history, unsent.
    """
    before = copy.deepcopy(record)
    moment = utc(now)
    done = set(record["done"]) | _UNSAVED
    today = DAILY + native_reports.utc_day(now)
    first = not any(key.startswith(DAILY) for key in done)
    if first:
        _WAITING.clear()
    else:
        _hold(facts, done, bool(record["attempts"]))
    together = {keys[0]: keys for run in facts if (keys := _together(run["run_id"]))}

    def told(key: str) -> None:
        """`key`'s message is over, with every fill it stands for."""
        keys = together.get(key, [key])
        done.update(keys)
        _UNSAVED.update(keys)
        for waiting in _WAITING.values():
            for item in keys:
                waiting.pop(item, None)

    candidates = sorted((pair for run in facts for pair in messages(run)),
                        key=lambda pair: pair[0].split(":")[1] in {"fill", "ended"})
    if first:
        done.update(key for key, _ in candidates)
        done.add(today)
    else:
        sent = 0
        for key, text in [*candidates, (today, None)]:
            if key in done:
                continue
            attempt = record["attempts"].get(key)
            if (attempt and attempt["next_ns"] > now) or stop() or sent >= MAX_PER_TICK:
                break  # nothing overtakes a message still waiting, but one that stands before it
            if text is None:  # every earlier message is sent, so the previous day's fills are all counted
                day = native_reports.utc_day(now - daily.DAY_NS)
                if not any(active(run, day) for run in facts):
                    done.add(key)  # no Live run ran, filled or ended that day: nothing to summarise
                    record["done"] = sorted(done)
                    save()
                    continue
                text = summary(facts, day)
            else:
                text = _dated(key, text, now)
            said = " / ".join(line.strip() for line in text.splitlines() if line.strip())  # one log line
            try:
                send(text[:4000])
            except Failure as exc:
                record["last_error"] = {"code": exc.code, "at_ns": now}
                if exc.status is not None and 400 <= exc.status < 500 and exc.status not in RETRIED:
                    log(f"Telegram notice refused at {moment} ({_why(exc)}); it is dropped, not tried again: {said}")
                    told(key)  # Telegram refused this message: retrying cannot deliver it
                    record["dropped"] += 1
                    record["attempts"].pop(key, None)
                else:
                    count = (attempt["n"] if attempt else 0) + 1
                    wait = min(BACKOFF_NS * 2 ** (count - 1), MAX_BACKOFF_NS)
                    record["attempts"][key] = {"n": count, "next_ns": now + wait}
                    log(f"Telegram notice not sent at {moment} ({_why(exc)}); it is tried again in {wait // 1_000_000_000} s "
                        f"(attempt {count}): {said}")
                record["done"] = sorted(done)
                save()
                _UNSAVED.clear()
                break
            log(f"Telegram notice sent at {moment}: {said}")
            sent += 1
            told(key)
            record["attempts"].pop(key, None)
            record.update(done=sorted(done), last_sent_ns=now, last_error=None)
            save()
            _UNSAVED.clear()
        live = {key for key, _ in candidates} | {today}
        record["attempts"] = {key: value for key, value in record["attempts"].items() if key in live}
    # Only the newest summary key is needed to know the day is done.
    newest = max(key for key in done if key.startswith(DAILY))
    done = {key for key in done if not key.startswith(DAILY) or key == newest}
    # A run ended flat with its resources archived never changes again. Once every message of it is sent and the
    # summary after its last day is out, stop reading it and drop its keys. The run holding the newest wallet
    # observation stays read, so the summary can still show it.
    wallet = wallet_of(facts)
    for run in facts:
        run_id, last = run["run_id"], _last_day(run)
        if ((run.get("host") or {}).get("state") in FINAL and (run.get("custody") or {}).get("archived") is True
                and all(key in done for key, _ in messages(run)) and (last is None or DAILY + last < newest)
                and _compared(run, last, newest)
                and not (wallet and wallet[2] == run_id)):
            record["closed"] = sorted({*record["closed"], run_id})
            done = {key for key in done if not key.startswith(run_id + ":")}
        elif isinstance(run.get("orders"), list):  # a run that never ends keeps only its shown fills' keys
            shown, prefix = {_fill_key(run, row) for row in _shown_fills(run)}, run_id + ":fill:"
            done = {key for key in done if not key.startswith(prefix) or key in shown}
    record["done"] = sorted(done)
    if record != before:
        save()
    _UNSAVED.clear()


def tick(config: configuration.Configuration, *, call: Call = telegram, now: int | None = None,
         stop: Callable[[], bool] = lambda: False, refusal: Callable[[str], str | None] = lambda _: None) -> None:
    """One sender pass from a control's maintenance thread. Never raises, never touches a run. `refusal`: see watch."""
    try:
        directory = config.root / "notify"
        if not _private(directory, stat.S_IFDIR) or not _private(directory / "telegram.json", stat.S_IFREG):
            return
        with state.lock(directory / "lock", blocking=False, regular=_store) as acquired:
            if not acquired:
                return  # another control sends this tick
            token, chat = _settings(directory)
            record = _load(directory)
            if _progress(record) != _LEFT:  # another control sent or tried to: what it told is unknown, never told twice
                _WAITING.clear()
            _LEFT[:] = _progress(record)

            def save() -> None:
                _save(directory, record)
                _LEFT[:] = _progress(record)

            facts = collect(config, set(record["closed"]))
            now = time.time_ns() if now is None else now
            watch(facts, now, refusal)
            step(record, facts, now,
                 lambda text: call(token, "sendMessage", {"chat_id": chat, "text": text,
                                                          "link_preview_options": {"is_disabled": True}}),
                 save, stop, _log)
    except Exception:
        pass  # notification never affects run maintenance; the page shows the last recorded error
