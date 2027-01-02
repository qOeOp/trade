"""Telegram notices: private settings, chat binding, no history at first enable, one sender, bounded retries.

Every Telegram call is injected; no test reaches the network.
"""

from datetime import datetime, UTC
import fcntl
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from engine.live_errors import LiveRefusal
from live import notify, state, views
from tests.live.test_views import LiveViewFixture
from tests.helpers import refused


TOKEN = "123456789:" + "A" * 35
DAY = int(datetime(2026, 11, 9, tzinfo=UTC).timestamp()) * 10**9
HOUR = 3600 * 10**9


def private_update(chat_id, kind="private", name="message"):
    return {"update_id": chat_id, name: {"message_id": 1, "chat": {"id": chat_id, "type": kind}, "text": "hi"}}


class Telegram:
    """Records calls; `updates` answers getUpdates, `failures` makes the next sends fail."""

    def __init__(self, updates=(), failures=()):
        self.updates, self.failures, self.calls = list(updates), list(failures), []

    def __call__(self, token, method, payload):
        self.calls.append((token, method, payload))
        if self.failures:
            raise self.failures.pop(0)
        if method == "getUpdates":
            return {"ok": True, "result": self.updates}
        return {"ok": True, "result": {}}

    def texts(self):
        return [payload["text"] for _, method, payload in self.calls if method == "sendMessage"]


def run(run_id="run-a", state_="running", mode="run", **fields):
    return {"run_id": run_id, "source_name": "example", "host": {"state": state_, "mode": mode, "exit_code": None},
            "terminal": None, "custody": {"archived": False}, "orders": [], "positions": [], "minute_results": [],
            "account": None, "stop_reason": None, **fields}


def fill(trade, ts, side="BUY"):
    return {"event_type": "OrderFilled", "client_order_id": "cid-1", "trade_id": trade, "ts_event": str(ts),
            "order_side": side, "last_qty": "0.001", "last_px": "75000", "instrument_id": "BTCUSDT-PERP.BINANCE"}


class Base(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "custody"
        with state.serialized(self.root):
            pass
        self.config = SimpleNamespace(root=self.root)

    def refused(self, code, action, body, call):
        caught = refused(lambda: notify.execute(self.config, action, body, call=call), error=LiveRefusal)
        self.assertEqual(caught.code, code)
        self.assertNotIn(TOKEN, str(caught))


class Settings(Base):
    def test_save_binds_the_single_private_chat_in_private_files_and_never_returns_the_token(self):
        call = Telegram([private_update(42), private_update(-100, kind="group"), private_update(42, name="edited_message")])
        result = notify.execute(self.config, "notify_save", {"bot_token": TOKEN}, call=call)
        self.assertEqual(result, {"configured": True, "last_sent_ns": None, "last_error": None, "dropped": 0})
        directory = self.root / "notify"
        self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        saved = directory / "telegram.json"
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(saved.read_bytes()), {"bot_token": TOKEN, "chat_id": 42})
        self.assertEqual((directory / "state.json").stat().st_mode & 0o777, 0o600)
        self.assertNotIn(TOKEN, json.dumps(notify.view(self.root)))
        self.assertNotIn(TOKEN, (directory / "state.json").read_text())
        self.assertEqual([name for _, name, _ in call.calls], ["getUpdates"])

    def test_binding_refuses_none_or_several_chats_and_a_rejected_or_malformed_token_without_saving(self):
        self.refused("LIVE_NOTIFY_NO_CHAT", "notify_save", {"bot_token": TOKEN}, Telegram([private_update(-5, kind="group")]))
        self.refused("LIVE_NOTIFY_CHATS", "notify_save", {"bot_token": TOKEN}, Telegram([private_update(1), private_update(2)]))
        self.refused("LIVE_NOTIFY_TOKEN", "notify_save", {"bot_token": TOKEN}, Telegram(failures=[notify.Failure("http_4xx", 401)]))
        self.refused("LIVE_NOTIFY_TELEGRAM", "notify_save", {"bot_token": TOKEN}, Telegram(failures=[notify.Failure("network")]))
        untouched = Telegram()
        self.refused("LIVE_NOTIFY_TOKEN", "notify_save", {"bot_token": "not a token"}, untouched)
        self.refused("LIVE_CONFIG", "notify_save", {"bot_token": TOKEN, "chat_id": 1}, untouched)
        self.assertEqual(untouched.calls, [])
        self.assertFalse((self.root / "notify" / "telegram.json").exists())
        self.assertFalse(notify.view(self.root)["configured"])

    def test_test_message_records_its_failure_and_success_and_remove_deletes_both_files(self):
        self.refused("LIVE_NOTIFY_UNCONFIGURED", "notify_test", {}, Telegram())
        notify.execute(self.config, "notify_save", {"bot_token": TOKEN}, call=Telegram([private_update(7)]))
        self.refused("LIVE_NOTIFY_TELEGRAM", "notify_test", {}, Telegram(failures=[notify.Failure("http_4xx", 403)]))
        self.assertEqual(notify.view(self.root)["last_error"]["code"], "http_4xx")
        call = Telegram()
        result = notify.execute(self.config, "notify_test", {}, call=call)
        self.assertIsNone(result["last_error"])
        self.assertIsNotNone(result["last_sent_ns"])
        self.assertEqual(call.calls[0][2]["chat_id"], 7)
        result = notify.execute(self.config, "notify_remove", {}, call=Telegram())
        self.assertEqual(result, {"configured": False, "last_sent_ns": None, "last_error": None, "dropped": 0})
        self.assertEqual(sorted(path.name for path in (self.root / "notify").iterdir()), ["lock"])

    def test_a_settings_command_waits_for_a_sending_control_then_refuses_as_busy(self):
        notify.execute(self.config, "notify_save", {"bot_token": TOKEN}, call=Telegram([private_update(7)]))
        with open(self.root / "notify" / "lock", "r+") as held, patch.object(notify, "WAIT", 0.3):
            fcntl.flock(held, fcntl.LOCK_EX)
            self.refused("LIVE_NOTIFY_BUSY", "notify_test", {}, Telegram())


class Sending(Base):
    def setUp(self):
        super().setUp()
        notify.execute(self.config, "notify_save", {"bot_token": TOKEN}, call=Telegram([private_update(42)]))
        self.facts = []
        notify._TROUBLES.clear()
        notify._WAITING.clear()
        self.unwatched = patch.object(notify, "watch")  # the runs of most tests write no minutes for hours
        self.unwatched.start()
        self.addCleanup(patch.stopall)
        collect = patch.object(notify, "collect", side_effect=lambda config, skip: [
            fact for fact in self.facts if fact["run_id"] not in skip])
        collect.start()
        self.addCleanup(collect.stop)
        self.logged: list[str] = []
        logged = patch.object(notify, "_log", self.logged.append)
        logged.start()
        self.addCleanup(logged.stop)

    def tick(self, now, call=None):
        call = call or Telegram()
        notify.tick(self.config, call=call, now=now)
        return call

    def record(self):
        return json.loads((self.root / "notify" / "state.json").read_text())

    def test_first_enable_sends_no_history_and_then_only_what_is_new(self):
        self.facts = [run(orders=[fill("t1", DAY + HOUR)]), run("run-b", "clean_stopped", stop_reason="duration")]
        self.assertEqual(self.tick(DAY + 2 * HOUR).calls, [])
        self.facts[0]["orders"].append(fill("t2", DAY + 3 * HOUR, side="SELL"))
        texts = self.tick(DAY + 3 * HOUR).texts()
        self.assertEqual(texts, ["Live run run-a (example) fill: SELL 0.001 BTCUSDT-PERP.BINANCE at 75000."])
        self.assertEqual(self.tick(DAY + 3 * HOUR + 10).calls, [])

    def test_an_idle_tick_writes_nothing_and_a_fill_past_the_shown_rows_keeps_no_key(self):
        self.facts = [run(orders=[fill("t1", DAY + HOUR, side="SELL")])]
        self.tick(DAY + 2 * HOUR)
        path = self.root / "notify" / "state.json"
        written = path.stat().st_mtime_ns, path.stat().st_ino
        with patch.object(notify.state, "replace") as replace:
            self.assertEqual(self.tick(DAY + 2 * HOUR + 10).calls, [])
        replace.assert_not_called()
        self.assertEqual((path.stat().st_mtime_ns, path.stat().st_ino), written)
        later = [fill(f"t{n}", DAY + 3 * HOUR + n) for n in range(2, views.MAX_ROWS + 2)]
        self.facts[0]["orders"] += later
        texts = self.tick(DAY + 4 * HOUR).texts() + self.tick(DAY + 4 * HOUR + 10).texts()
        self.assertNotIn(notify._fill_key(self.facts[0], self.facts[0]["orders"][0]), self.record()["done"])
        self.assertEqual(len(texts), 2 * notify.MAX_PER_TICK)
        self.assertFalse(any("SELL" in text for text in texts))  # the fill past the shown rows is not sent again

    def outage(self, count, start=DAY + HOUR):
        """`count` fills, 50 a pass with only the last 200 shown, while every send fails; the time after it."""
        fills = [fill(f"t{n}", start + n * 10**9) for n in range(count)]
        now = start
        for end in range(50, count + 50, 50):
            now += notify.MAX_BACKOFF_NS
            self.facts[0]["orders"] = fills[:end][-views.MAX_ROWS:]
            self.assertEqual(len(self.tick(now, Telegram(failures=[notify.Failure("network")])).calls), 1)
        return now + notify.MAX_BACKOFF_NS

    def test_fills_that_left_the_shown_rows_in_an_outage_are_told_once_in_one_message_with_what_follows(self):
        self.facts = [run()]
        self.tick(DAY)
        now = self.outage(450)
        self.facts[0]["host"]["state"] = "unresolved"
        texts = self.tick(now).texts()
        self.assertIn("is UNRESOLVED and needs attention now", texts[0])  # its own message, before the fills
        self.assertEqual(texts[1], "Live run run-a (example): 450 fills from 2026-11-09 01:00:00 UTC to 2026-11-09 "
                                   "01:07:29 UTC could not be told in time; this one message stands for all of them.")
        self.assertEqual(len(texts), 2)
        self.assertEqual(set(self.record()), set(notify.FRESH))
        self.assertEqual(self.record()["attempts"], {})
        self.facts[0]["orders"] = self.facts[0]["orders"][1:] + [fill("later", now)]
        self.assertEqual(self.tick(now + 10).texts(),
                         ["Live run run-a (example) fill: BUY 0.001 BTCUSDT-PERP.BINANCE at 75000."])
        self.assertEqual(self.tick(now + 20).calls, [])

    def test_a_few_fills_held_back_are_told_one_by_one_even_past_the_shown_rows(self):
        self.facts = [run()]
        self.tick(DAY)
        first = [fill(f"t{n}", DAY + HOUR + n, side="SELL") for n in range(notify.TOGETHER)]
        self.facts[0]["orders"] = first
        self.tick(DAY + HOUR, Telegram(failures=[notify.Failure("network")]))
        self.facts[0]["orders"] = [{"event_type": "OrderAccepted"}] * views.MAX_ROWS
        texts, now = [], DAY + HOUR + notify.BACKOFF_NS
        for _ in range(5):
            texts += self.tick(now).texts()
            now += 10**10
        self.assertEqual(texts, ["Live run run-a (example) fill: SELL 0.001 BTCUSDT-PERP.BINANCE at 75000."] * len(first))

    def test_an_alert_waits_for_no_fill_and_the_end_and_the_summary_follow_the_fills(self):
        self.facts = [run(), run("run-b")]
        self.tick(DAY + 23 * HOUR)
        now, texts = DAY + 23 * HOUR + 10**10, []
        self.facts[0].update(orders=[fill(f"t{n}", now + n) for n in range(notify.TOGETHER)],
                             daily_fills={"2026-11-09": notify.TOGETHER})
        self.tick(now, Telegram(failures=[notify.Failure("network")]))  # the first fill waits to be tried again
        self.facts[0]["host"]["state"] = "clean_stopped"
        self.facts[1]["restarts"] = [{"event": "held_uncovered", "observed_ns": str(now), "text": "has NO STOP."}]
        self.assertEqual(self.tick(now + 1).texts(), ["Live run run-b (example) has NO STOP."])
        self.assertIn(f"run-b:restart:held_uncovered:{now}", self.record()["done"])
        for second in range(6):
            texts += self.tick(DAY + 24 * HOUR + second * 10**10).texts()
        self.assertEqual([" fill: " in text for text in texts], [True] * notify.TOGETHER + [False] * 2)
        self.assertIn("run-a (example) ended: stopped flat", texts[-2])
        self.assertIn(f"Fills: {notify.TOGETHER}", texts[-1])

    def test_a_run_whose_record_cannot_be_put_into_words_stops_no_other_runs_notices(self):
        """#6916: every tick ended at it, unsaid."""
        self.facts = [run(), run("run-b")]
        self.tick(DAY + 23 * HOUR)
        now = DAY + 23 * HOUR + 10**10
        self.facts[0]["gate"] = [{"event": "entry_denied", "observed_ns": str(now), "detail": "a new one"}]
        self.facts[1]["restarts"] = [{"event": "held_uncovered", "observed_ns": str(now), "text": "has NO STOP."}]
        first, other = self.tick(now).texts()
        self.assertIn("run run-a (example): a record could not be put into a notice (KeyError), so its gate notices are missing", first)
        self.assertEqual(other, "Live run run-b (example) has NO STOP.")
        self.assertEqual(self.tick(now + 1).texts(), [])
        self.facts[0]["host"]["state"] = "clean_stopped"
        self.assertIn("run-a (example) ended: stopped flat", self.tick(now + 2).texts()[-1])

    def test_a_control_restarted_between_an_alert_and_the_waiting_fills_tells_each_once(self):
        self.facts = [run(), run("run-b")]
        self.tick(DAY)
        now = DAY + HOUR
        self.facts[0]["orders"] = [fill(f"t{n}", now + n) for n in range(notify.TOGETHER)]
        self.tick(now, Telegram(failures=[notify.Failure("network")]))
        self.facts[1]["restarts"] = [{"event": "held_uncovered", "observed_ns": str(now), "text": "has NO STOP."}]
        texts = self.tick(now + 1).texts()  # the alert alone: the first fill waits to be tried again
        self.assertEqual(texts, ["Live run run-b (example) has NO STOP."])
        for memory in (notify._WAITING, notify._LEFT, notify._UNSAVED, notify._TROUBLES):
            memory.clear()  # a new process
        texts = []
        for second in range(1, 8):
            texts += self.tick(now + second * notify.BACKOFF_NS).texts()
        self.assertEqual(texts, ["Live run run-a (example) fill: BUY 0.001 BTCUSDT-PERP.BINANCE at 75000."] * notify.TOGETHER)

    def test_alerts_told_late_keep_their_order_and_say_when_they_were_and_that_the_run_ended(self):
        self.facts = [run(), run("run-b"), run("run-c")]
        self.tick(DAY)
        at, now = DAY + HOUR, DAY + 2 * HOUR
        bare = {"event": "held_uncovered", "text": "has NO STOP."}
        self.facts[0].update(
            restarts=[{**bare, "observed_ns": str(at)},
                      {"event": "held_covered", "observed_ns": str(at + 1), "text": "has its stop back."},
                      {**bare, "observed_ns": str(now)}],
            gate=[{"event": "connection_lost", "observed_ns": str(at)}, {"event": "entries_opened", "observed_ns": str(now)}],
            key_checks=[{"event": "key_check_failed", "code": "X", "observed_ns": str(at)}])
        self.facts[2].update(host={"state": "clean_stopped", "mode": "run", "exit_code": 0},
                             restarts=[{**bare, "observed_ns": str(at)}], orders=[fill("t1", at)])
        self.facts[1]["restarts"] = [{"event": "restart_limited", "observed_ns": str(at)}]
        texts = [text for second in range(3) for text in self.tick(now + second * 10**10).texts()]
        late = "Told late, this was at 2026-11-09 01:00:00 UTC: "
        said = [("connection has been down", True), ("entries are open", False), ("run-a (example) has NO STOP", True),
                ("has its stop back", True), ("run-a (example) has NO STOP", False), ("failed the periodic", True),
                ("starts the run again by itself", True), ("run-c (example) has NO STOP. The run has since ended: stopped flat.", True),
                ("run-c (example) fill:", False), ("run-c (example) ended: stopped flat.", False)]
        self.assertEqual([(part in text, text.startswith(late)) for (part, _), text in zip(said, texts, strict=True)],
                         [(True, dated) for _, dated in said])

    def test_a_message_for_many_fills_is_tried_again_or_dropped_as_one(self):
        for status, dropped in ((502, 0), (400, 1)):
            with self.subTest(status=status):
                self.facts = [run(f"run-{status}")]
                self.tick(DAY)
                now = self.outage(300, start=DAY + HOUR + status * 10**9 * 60)
                self.tick(now, Telegram(failures=[notify.Failure("http", status)]))
                texts = self.tick(now + notify.MAX_BACKOFF_NS).texts()
                self.assertEqual(len(texts), 1 - dropped)
                self.assertEqual(notify.view(self.root)["dropped"], dropped)

    def test_an_unsaved_message_for_many_fills_is_not_sent_again(self):
        self.facts = [run()]
        self.tick(DAY)
        now = self.outage(300)
        with patch.object(notify.state, "replace", side_effect=OSError(28, "No space left on device")):
            self.assertEqual(len(self.tick(now).texts()), 1)
            self.assertEqual(self.tick(now + 10).texts(), [])
        self.assertEqual(self.tick(now + 20).texts(), [])

    def test_fills_another_control_may_have_told_are_not_told_from_memory(self):
        self.facts = [run()]
        self.tick(DAY)
        now = self.outage(300)
        memory, left = dict(notify._WAITING), list(notify._LEFT)
        notify._WAITING.clear()  # a second control, started in the outage: it tells the shown ones
        self.assertIn(" 200 fills ", self.tick(now).texts()[0])
        self.facts[0]["orders"] = [{"event_type": "OrderAccepted"}] * views.MAX_ROWS
        self.tick(now + 10)  # their keys are dropped again: `done` reads as the first one left it
        notify._WAITING.update(memory)  # the first one again
        notify._LEFT[:] = left
        self.assertEqual(self.record()["done"], left[0])
        self.assertEqual(self.tick(now + 20).texts(), [])

    def test_a_test_message_in_an_outage_keeps_the_held_fills(self):
        self.facts = [run()]
        self.tick(DAY)
        now = self.outage(300)
        notify.execute(self.config, "notify_test", {}, call=Telegram())
        self.assertIn(" 300 fills ", self.tick(now).texts()[0])

    def test_a_burst_queues_no_more_messages_than_the_shown_rows(self):
        self.facts = [run()]
        self.tick(DAY)
        fills, texts, now = [fill(f"t{n}", DAY + HOUR + n) for n in range(600)], [], DAY + HOUR
        for end in (200, 400, 600):
            self.facts[0]["orders"] = fills[end - views.MAX_ROWS:end]
            now += 10**10
            texts += self.tick(now).texts()
        for _ in range(views.MAX_ROWS // notify.MAX_PER_TICK + 1):
            now += 10**10
            texts += self.tick(now).texts()
        self.assertEqual(self.tick(now + 10**10).calls, [])
        together = [int(text.split(": ")[1].split()[0]) for text in texts if "stands for" in text]
        self.assertEqual(sum(together) + len(texts) - len(together), 600)  # each told once

    def test_two_controls_never_both_send_and_a_held_lock_skips_the_tick(self):
        self.tick(DAY)
        self.facts = [run()]
        with open(self.root / "notify" / "lock", "r+") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.assertEqual(self.tick(DAY + 10).calls, [])
        first, second = self.tick(DAY + 20), self.tick(DAY + 20)
        self.assertEqual(first.texts(), ["Live run run-a (example) started."])
        self.assertEqual(second.calls, [])

    def test_failures_keep_order_back_off_without_a_cap_and_only_a_refused_message_is_dropped(self):
        self.tick(DAY)
        self.facts = [run(), run("run-b")]
        failing = Telegram(failures=[notify.Failure("network")])
        self.tick(DAY + 10, failing)
        self.assertEqual(len(failing.calls), 1)  # a failure ends the tick
        self.assertEqual(notify.view(self.root)["last_error"], {"code": "network", "at_ns": str(DAY + 10)})
        self.assertEqual(self.tick(DAY + 11).calls, [])  # nothing overtakes the message waiting for its backoff
        now = DAY + 10
        for count in range(1, 12):  # far past any fixed cap: a transient failure is never a reason to drop
            now += min(notify.BACKOFF_NS * 2 ** (count - 1), notify.MAX_BACKOFF_NS)
            self.tick(now, Telegram(failures=[notify.Failure("http_5xx", 502)]))
        self.assertEqual(self.record()["attempts"]["run-a:running:run"]["n"], 12)
        self.assertEqual(notify.view(self.root)["dropped"], 0)
        now += notify.MAX_BACKOFF_NS
        retry = self.tick(now)
        self.assertEqual(retry.texts(), ["Live run run-a (example) started.", "Live run run-b (example) started."])
        self.assertIsNone(notify.view(self.root)["last_error"])
        self.assertEqual(self.record()["attempts"], {})
        self.facts.append(run("run-c"))
        # #5033: 401/403/404 (revoked token or blocked/missing chat) and 429 back off and retry instead of dropping.
        retry_at = now + 1
        for count, status in enumerate((401, 403, 404, 429), start=1):
            self.tick(retry_at, Telegram(failures=[notify.Failure("http_4xx", status)]))
            self.assertEqual(notify.view(self.root)["dropped"], 0)
            retry_at += min(notify.BACKOFF_NS * 2 ** (count - 1), notify.MAX_BACKOFF_NS)
        self.tick(retry_at, Telegram(failures=[notify.Failure("http_4xx", 400)]))
        self.assertEqual(notify.view(self.root)["dropped"], 1)
        self.assertEqual(self.tick(retry_at + 1).calls, [])
        # Every attempt's text and outcome is in the control's log; the token never is.
        # #5167: plain sentences, a labelled UTC time, the failure in words, no JSON and no internal key.
        self.assertEqual(self.logged[0], "Telegram notice not sent at 2026-11-09 00:00:00 UTC (Telegram could not be "
                                         "reached); it is tried again in 10 s (attempt 1): Live run run-a (example) started.")
        self.assertEqual([line.split(": ", 1)[1] for line in self.logged[-7:-4]], [
            "Live run run-a (example) started.", "Live run run-b (example) started.", "Live run run-c (example) started."])
        self.assertIn("(Telegram answered HTTP 401); it is tried again in 10 s (attempt 1)", "\n".join(self.logged))
        self.assertTrue(self.logged[-1].startswith("Telegram notice refused at "), self.logged[-1])
        self.assertIn("(Telegram answered HTTP 400); it is dropped, not tried again: Live run run-c (example) started.",
                      self.logged[-1])
        self.assertFalse(any('"' in line or "run-a:" in line for line in self.logged), self.logged)
        self.assertNotIn(TOKEN, "".join(self.logged))

    def test_a_control_that_cannot_save_what_it_sent_sends_each_message_once(self):
        """#5458: with the disk full, the first message was sent again every pass and the later ones never."""
        self.tick(DAY + HOUR)
        self.facts = [run("run-a", "unresolved"), run("run-b", "unresolved")]
        texts = []
        with patch.object(notify.state, "replace", side_effect=OSError(28, "No space left on device")):
            for second in range(10, 60, 10):
                texts += self.tick(DAY + HOUR + second * 10**9).texts()
        texts += self.tick(DAY + HOUR + 60 * 10**9).texts()
        self.assertEqual([text[:14] for text in texts], ["Live run run-a", "Live run run-b"])
        self.assertEqual(len([key for key in self.record()["done"] if ":unresolved:" in key]), 2, "saved once it can be")

    def test_what_a_removed_chat_was_sent_unsaved_gives_a_new_chat_no_history(self):
        self.tick(DAY + HOUR)
        self.facts = [run(daily_fills={"2026-11-09": 1})]
        with patch.object(notify.state, "replace", side_effect=OSError(28, "No space left on device")):
            for second in range(3):
                self.tick(DAY + 25 * HOUR + second * 10**10)  # the start, then the daily summary
        self.assertTrue(any(key.startswith(notify.DAILY) for key in notify._UNSAVED))
        notify.execute(self.config, "notify_remove", {})
        notify.execute(self.config, "notify_save", {"bot_token": TOKEN}, call=Telegram([private_update(43)]))
        self.assertEqual(self.tick(DAY + 26 * HOUR).texts(), [])

    def test_daily_summary_comes_once_at_the_first_tick_of_the_utc_day_with_the_previous_days_fills(self):
        self.facts = [run(account={"usdt_wallet": "100.5", "observed_ns": str(DAY - HOUR)},
                          positions=[{"event_type": "PositionOpened", "position_id": "p1", "instrument_id": "BTCUSDT-PERP.BINANCE",
                                      "side": "LONG", "quantity": "0.001"}])]
        self.tick(DAY + 22 * HOUR)  # baseline on 2026-11-09
        self.facts[0]["orders"] = [fill("t1", DAY + 23 * HOUR), fill("t2", DAY + 23 * HOUR + 1)]
        # the whole journal's count (views.run_view), not the latest rows shown (#5001)
        self.facts[0]["daily_fills"] = {"2026-11-09": 202}
        before = self.tick(DAY + 24 * HOUR - 10**9)
        self.assertEqual(len(before.texts()), 2)
        after = self.tick(DAY + 24 * HOUR + 5 * 10**9).texts()
        self.assertEqual(len(after), 1)
        self.assertIn("Live daily summary for 2026-11-09 (UTC)", after[0])
        self.assertIn("Wallet: 100.5 USDT, observed 2026-11-08 23:00 UTC by run run-a", after[0])
        self.assertIn("Open positions (no recorded close): run-a BTCUSDT-PERP.BINANCE LONG 0.001", after[0])
        self.assertIn("Fills: 202", after[0])
        self.assertEqual(self.tick(DAY + 25 * HOUR).calls, [])

    def test_the_summary_says_a_run_whose_journal_cannot_be_read_is_unknown_not_flat(self):
        """#6172: its positions, orders and fills are None (live.views), never an empty list."""
        unread = {"positions": None, "orders": None, "daily_fills": None, "minute_results": None}
        flat = run("run-b", daily_fills={"2026-11-09": 2})
        for damaged, held in ((run(state_=None, **unread), True), (run(state_="unresolved", **unread), True),
                              (run(state_="prepared", **unread), False), (run(state_="not_armed", **unread), False),
                              (run(host={"state": None, "mode": None, "account_owned": False}, **unread), False)):
            with self.subTest(host=damaged["host"]):
                summary = notify.summary([damaged, flat], "2026-11-09").splitlines()
                self.assertEqual(summary[-2:], [
                    "Open positions (no recorded close): run-a unknown, its events cannot be read: check Binance",
                    "Fills: 2, without those of run-a, which could not be read"] if held else [
                    "Open positions (no recorded close): none", "Fills: 2"])
                self.assertEqual(bool(notify.summary([damaged], "2026-11-09")), held, "alone, it still gets a summary")

    def test_the_summary_tells_a_journal_being_written_and_an_ended_runs_damaged_one_apart(self):
        unread = {"positions": None, "orders": None, "daily_fills": None, "minute_results": None}
        def journal(state, archived=DAY):
            return {"evidence": [{"source": "native", "state": state}, {"source": "lifecycle", "state": "complete", "observed_ns": str(archived)}],
                    "custody": {"archived": True}}
        flat = run("run-b", daily_fills={"2026-11-09": 2})
        over = {"state": None, "mode": None, "account_owned": False}  # what the control sends beside a damaged journal
        writing, fills = "run-a not known yet, its events were being written: check Binance", "Fills: 2, without those of run-a, which could not be read"
        for found, held, count in ((run(state_="running", **unread, **journal("missing")), writing, fills),
                                   (run(state_=None, **unread, **journal("changed")), writing, fills),
                                   (run(host=over, **unread, **journal("invalid")), "none", fills),
                                   (run(state_="clean_stopped", **unread, **journal("missing")), "none", fills),
                                   (run(host=over, **unread, **journal("invalid", DAY - 48 * HOUR)), "none", "Fills: 2"),
                                   (run(state_="preflight_failed", **unread, **journal("missing")), "none", "Fills: 2")):
            with self.subTest(found["host"], evidence=found["evidence"]):
                self.assertEqual(notify.summary([found, flat], "2026-11-09").splitlines()[-2:],
                                 [f"Open positions (no recorded close): {held}", count])
                self.assertEqual(bool(notify.summary([found], "2026-11-09")), count == fills, "alone (#6951)")

    def test_a_demo_run_is_named_demo_and_summarised_apart_from_the_real_account(self):
        demo = {"config": {"environment": "demo"}}
        self.facts = [run(account={"usdt_wallet": "100.5", "observed_ns": str(DAY - HOUR)}, config={"environment": "live"}),
                      run("run-d", account={"usdt_wallet": "5000", "observed_ns": str(DAY - HOUR)}, **demo)]
        self.tick(DAY + 22 * HOUR)  # baseline on 2026-11-09
        self.facts[1]["orders"] = [fill("t1", DAY + 23 * HOUR)]
        self.facts[1]["daily_fills"] = {"2026-11-09": 1}
        self.assertEqual(self.tick(DAY + 24 * HOUR - 10**9).texts(),
                         ["Demo run run-d (example) fill: BUY 0.001 BTCUSDT-PERP.BINANCE at 75000."])
        [summary] = self.tick(DAY + 24 * HOUR + 5 * 10**9).texts()
        live, demo_part = summary.split("\n\n")
        self.assertIn("Live daily summary for 2026-11-09 (UTC)", live)
        self.assertIn("Wallet: 100.5 USDT", live)
        self.assertIn("Fills: 0", live)
        self.assertIn("Demo daily summary for 2026-11-09 (UTC), Binance Demo Trading, not the real account", demo_part)
        self.assertIn("Wallet: 5000 USDT", demo_part)
        self.assertIn("Fills: 1", demo_part)

    def test_a_day_no_live_run_ran_filled_or_ended_on_gets_no_summary(self):
        prepared = run(state_="prepared", minute_results=[])
        self.facts = [prepared]
        self.tick(DAY)  # baseline on 2026-11-09
        self.assertEqual(self.tick(DAY + 24 * HOUR + 10).calls, [])
        self.assertIn(notify.DAILY + "2026-11-10", self.record()["done"])  # the day is done, never sent later
        self.assertEqual(self.tick(DAY + 25 * HOUR).calls, [])
        prepared["minute_results"] = [[str(DAY + 24 * HOUR + 60 * 10**9), "0"]]  # it ran on 11-10 (live.views: a string)
        prepared["host"] = {"state": "running", "mode": "run", "exit_code": None}
        sent = self.tick(DAY + 48 * HOUR + 10).texts()
        self.assertIn("Live daily summary for 2026-11-10 (UTC)", sent[-1])
        self.facts = [run("run-b", "clean_stopped", minute_results=[], terminal={"observed_ns": str(DAY + 49 * HOUR)})]
        self.assertIn("Live daily summary for 2026-11-11 (UTC)", self.tick(DAY + 72 * HOUR + 10).texts()[-1])  # it ended
        self.assertEqual(self.tick(DAY + 96 * HOUR + 10).texts(), [])  # nothing on 11-12

    def test_ended_and_unresolved_runs_say_why_and_a_closed_run_is_no_longer_read(self):
        self.tick(DAY)
        self.facts = [run("run-a", "clean_stopped", mode="run", stop_reason="drawdown", minute_results=[["1", "-1.5"], ["2", None]],
                          host={"state": "clean_stopped", "mode": "run", "exit_code": 1}, custody={"archived": True}),
                      run("run-b", "unresolved", terminal={"observed_ns": "9"})]
        texts = self.tick(DAY + 10).texts()
        self.assertEqual(texts[1], "Live run run-a (example) ended: stopped flat. Stop reason: drawdown. Result: -1.5 USDT. "
                                   "Needs attention: exit code 1.")
        self.assertIn("run-b (example) is UNRESOLVED and needs attention now", texts[0])
        self.assertEqual(self.record()["closed"], ["run-a"])
        self.assertEqual(self.record()["done"], ["@daily:2026-11-09", "run-b:unresolved:run"])
        self.assertEqual(self.tick(DAY + 20).calls, [])

    def test_a_run_that_did_not_end_cleanly_but_flat_is_not_told_as_open_exposure(self):
        self.tick(DAY)
        for number, (event, flat) in enumerate((("clean_stop", True), ("venue_flat", True), ("reconciled_flat", True),
                                                ("unresolved", False), ("reconcile_stopped", False))):
            with self.subTest(event):
                self.facts = [run(f"run-{number}", "unresolved", stop_reason="native_order_failure",
                                  terminal={"event": event, "observed_ns": "9"})]
                (text,) = self.tick(DAY + 10 + number).texts()
                self.assertEqual("exposure may remain" in text, not flat)
                self.assertEqual("did not end cleanly" in text and "Reconcile account" in text, flat)
                self.assertIn("native_order_failure", text)
        # Reconciled again and again: the last message says what the last one found; one that was killed wrote no event.
        for at, (event, said) in enumerate(((None, "exposure may remain"), ("reconciled_flat", "did not end cleanly"),
                                            (None, "exposure may remain"), ("venue_flat", "did not end cleanly"),
                                            ("reconcile_stopped", "exposure may remain"))):
            self.facts = [run("run-9", "unresolved", mode="reconcile", launched_ns=at,
                              terminal=event and {"event": event, "observed_ns": "9"})]
            (text,) = self.tick(DAY + 20 + at).texts()
            self.assertIn(said, text)
            self.assertEqual(self.tick(DAY + 20 + at).texts(), [], "once")

    def test_entries_closed_beyond_a_brief_reconnect_are_noticed_and_so_is_their_reopening(self):
        gate = [{"event": "entries_closed", "observed_ns": "1", "reasons": ["disconnected"], "socket": "BINANCE user"},
                {"event": "entries_opened", "observed_ns": "2", "reasons": ["unverified"], "socket": None},
                {"event": "entries_closed", "observed_ns": "3", "reasons": ["disconnected"], "socket": "BINANCE user"},
                {"event": "connection_lost", "observed_ns": "4", "reasons": [], "socket": "BINANCE user"},
                {"event": "entries_opened", "observed_ns": "5", "reasons": ["unverified"], "socket": None},
                {"event": "entries_closed", "observed_ns": "6", "reasons": ["bars_missing"], "socket": None}]
        texts = [text for key, text in notify.messages(run(gate=gate)) if ":gate:" in key]
        self.assertEqual(len(texts), 3)  # a brief reconnect, closed and reopened, says nothing
        self.assertIn("down for over a minute", texts[0])
        self.assertIn("entries are open", texts[1])
        self.assertIn("a bar is missing from the feed, so entries are closed", texts[2])
        self.assertIn("starts again and warms up", texts[2])
        gate[-1]["symbol"] = "ETHUSDT"
        self.assertIn("missing from the feed (ETHUSDT, perhaps others too), so entries", notify.messages(run(gate=gate))[-1][1])

    def test_what_is_not_the_runs_is_noticed_at_once_again_while_it_is_there_and_once_entries_open(self):
        """#6933; the owner, 2027-01-02."""
        gate = [{"event": "entries_closed", "observed_ns": "1", "reasons": ["foreign"], "symbol": "SOLUSDT"},
                {"event": "entries_held", "observed_ns": "2", "reasons": ["foreign"], "symbol": None},
                {"event": "entries_held", "observed_ns": "3", "reasons": ["foreign"], "symbol": None},
                {"event": "entries_opened", "observed_ns": "4", "reasons": ["foreign"], "symbol": None}]
        first, *again, opened = [text for key, text in notify.messages(run(gate=gate)) if ":gate:" in key]
        self.assertIn("not this run's (SOLUSDT, perhaps others too), so new entries are refused", first)
        self.assertEqual(["still refused" in text for text in again], [True, True])
        for text in (first, *again):
            self.assertIn("long and short may be uneven", text)
            self.assertNotIn("rest of the run", text)
        self.assertIn("entries are open", opened)

    def test_a_start_again_to_warm_up_is_noticed_once_and_so_is_the_reopening(self):
        restarts = [{"event": "warmup", "observed_ns": "1", "held": None},  # the first start: nothing to say
                    {"event": "rewarming", "observed_ns": "2", "held": None},
                    {"event": "resuming", "observed_ns": "3", "held": False},
                    {"event": "warmup", "observed_ns": "4", "held": None},
                    {"event": "interrupted", "observed_ns": "5", "held": None},
                    {"event": "resuming", "observed_ns": "6", "held": False},
                    {"event": "warmup", "observed_ns": "7", "held": None}]
        sent = [(key, text) for key, text in notify.messages(run(restarts=restarts)) if ":restart:" in key]
        self.assertEqual([key for key, _ in sent], ["run-a:restart:rewarming:2", "run-a:restart:warmup:4",
                                                    "run-a:restart:interrupted:5", "run-a:restart:resuming:6"])
        self.assertIn("starts again to warm up", sent[0][1])
        self.assertIn("entries are open", sent[1][1])

    def test_a_restart_after_a_finding_of_the_strategy_names_it(self):
        """#6771: the owner agreed to go on after it, journalled and told."""
        restarts = [{"event": "interrupted", "observed_ns": "1", "held": None, "finding": True},
                    {"event": "interrupted", "observed_ns": "2", "held": None}]
        texts = [text for key, text in notify.messages(run(restarts=restarts)) if ":restart:" in key]
        self.assertEqual(["had reported a problem of its own" in text for text in texts], [True, False])

    def test_a_failed_warm_up_started_once_more_and_reduce_only_orders_left_are_noticed(self):
        restarts = [{"event": "rewarming", "observed_ns": "2", "held": None, "retry": False},
                    {"event": "resuming", "observed_ns": "3", "held": False, "retry": False},
                    {"event": "rewarming", "observed_ns": "4", "held": None, "retry": True},
                    {"event": "resuming", "observed_ns": "5", "held": False, "retry": False},
                    {"event": "warmup", "observed_ns": "6", "held": None, "retry": False}]
        sent = [(key, text) for key, text in notify.messages(run(restarts=restarts)) if ":restart:" in key]
        self.assertEqual([key for key, _ in sent], ["run-a:restart:rewarming:2", "run-a:restart:rewarming:4",
                                                    "run-a:restart:warmup:6"])
        self.assertIn("could not warm up again after the missing bar; it starts once more", sent[1][1])
        self.assertIn("If that warm-up fails too, the run ends", sent[1][1])
        gate = [{"event": "orphan_orders", "observed_ns": "7", "reasons": [], "socket": None}]
        [(key, text)] = [(key, text) for key, text in notify.messages(run(gate=gate)) if ":gate:" in key]
        self.assertEqual(key, "run-a:gate:7")
        self.assertIn("Binance has kept its reduce-only orders for over ten minutes", text)
        self.assertIn("cancel them at Binance if nothing needs them", text)
        gate = [{"event": "stops_exceed_position", "observed_ns": "8", "reasons": [], "socket": None, "symbol": "ETHUSDT"}]
        [(key, text)] = [(key, text) for key, text in notify.messages(run(gate=gate)) if ":gate:" in key]
        self.assertEqual(key, "run-a:gate:8")
        self.assertIn("a stop on ETHUSDT at Binance holds more than its position", text)

    def test_the_stops_one_entry_has_denied_are_one_notice_a_contract(self):
        second = 10**9
        gate = [{"event": "stop_denied", "observed_ns": str(at * second), "reasons": [], "symbol": symbol}
                for at, symbol in ((100, "ETHUSDT"), (101, "ETHUSDT"), (101, "BTCUSDT"), (500, "ETHUSDT"))]
        sent = [(key, text) for key, text in notify.messages(run(gate=gate)) if ":gate:" in key]
        self.assertEqual([key for key, _ in sent], [f"run-a:gate:{100 * second}", f"run-a:gate:{101 * second}", f"run-a:gate:{500 * second}"])
        self.assertIn("a stop on BTCUSDT was not sent", sent[1][1])

    def test_a_contract_not_trading_and_the_reopening_after_it_are_noticed(self):
        gate = [{"event": "entries_closed", "observed_ns": "1", "reasons": ["contract_status"], "socket": None,
                 "status": "SETTLING", "symbol": "ETHUSDT"},
                {"event": "entries_checking", "observed_ns": "2", "reasons": ["unverified"], "socket": None,
                 "status": "TRADING", "symbol": "ETHUSDT"},
                {"event": "entries_opened", "observed_ns": "3", "reasons": ["unverified"], "socket": None, "status": None}]
        sent = [(key, text) for key, text in notify.messages(run(gate=gate)) if ":gate:" in key]
        self.assertEqual([key for key, _ in sent], ["run-a:gate:1", "run-a:gate:3"])
        self.assertIn("Binance lists ETHUSDT as SETTLING, so entries on it are closed", sent[0][1])
        self.assertIn("a new one from the strategy is denied and the run goes on", sent[0][1])
        self.assertIn("if it only paused, entries on it reopen once it trades again", sent[0][1])
        self.assertIn("entries are open", sent[1][1])

    def test_a_reopening_never_says_that_entries_are_open_on_a_contract_that_does_not_trade(self):
        halted = {"event": "entries_closed", "observed_ns": "1", "reasons": ["contract_status"], "status": "SETTLING",
                  "symbol": "ETHUSDT"}
        opened = {"event": "entries_opened", "observed_ns": "3", "reasons": ["disconnected"], "status": None}
        facts = {"symbols": ["BTCUSDT", "ETHUSDT"], "halted": [{"symbol": "ETHUSDT", "status": "SETTLING"}]}

        def told(gate, **more):
            return [text for key, text in notify.messages(run(gate=gate, **{**facts, **more})) if ":gate:" in key]
        self.assertEqual(len(told([halted, opened])), 1)  # a brief reconnect, which is not told by itself either
        lost = {"event": "connection_lost", "observed_ns": "2", "reasons": [], "status": None}
        self.assertIn("agree again; entries are open except on ETHUSDT (SETTLING).", told([halted, lost, opened])[-1])
        self.assertIn("agree again; entries stay closed on every contract: ETHUSDT (SETTLING).",
                      told([halted, lost, opened], symbols=["ETHUSDT"])[-1])
        warm = [{"event": "rewarming", "observed_ns": "4", "held": None}, {"event": "warmup", "observed_ns": "5", "held": None}]
        self.assertIn("warmed up again after the missing bar; entries are open except on ETHUSDT (SETTLING).",
                      [text for key, text in notify.messages(run(restarts=warm, **facts)) if ":restart:" in key][-1])

    def test_a_delisting_time_that_has_come_is_noticed(self):
        gate = [{"event": "entries_closed", "observed_ns": "1", "reasons": ["contract_status"], "socket": None, "status": None}]
        [text] = [text for key, text in notify.messages(run(gate=gate)) if ":gate:" in key]
        self.assertIn("the delisting time of a contract has come, so entries on it are closed", text)

    def test_a_settlement_names_its_contract_and_cause(self):
        for held, said in ((False, "takes no more entries on that contract and closes no other position because of it"),
                           (True, "and then ends without trading again"), (None, "closed the run's position there itself.")):
            gate = [{"event": "contract_settled", "observed_ns": "1", "reasons": [], "symbol": "ETHUSDT", "held": held}]
            [text] = [text for key, text in notify.messages(run(gate=gate)) if ":gate:" in key]
            self.assertIn("Binance settled ETHUSDT, which it delisted", text)
            self.assertIn(said, text)

    def test_the_brake_and_a_failed_key_check_and_its_recovery_are_noticed(self):
        facts = run(brake={"peak": "104", "fired": {"equity": "88", "peak": "104", "drawdown": "0.1538",
                                                    "observed_ns": "3"}},
                    key_checks=[{"event": "key_check_failed", "code": "LIVE_KEY_WITHDRAWAL", "observed_ns": "4"},
                                {"event": "key_check_passed", "code": None, "observed_ns": "5"}])
        texts = [text for key, text in notify.messages(facts) if ":brake" in key or ":key:" in key]
        self.assertIn("hit its drawdown brake: equity 88 USDT is 0.1538 below its highest 104 USDT", texts[0])
        self.assertIn("failed the periodic check (LIVE_KEY_WITHDRAWAL)", texts[1])
        self.assertIn("passes the periodic check again", texts[2])

    def test_an_interruption_each_start_again_and_the_restart_limit_are_noticed(self):
        restarts = [{"event": "interrupted", "observed_ns": "1", "held": None},
                    {"event": "resuming", "observed_ns": "2", "held": True, "text": views.HELD_TEXT},
                    {"event": "venue_flat_while_held", "observed_ns": "3", "held": None},
                    {"event": "resuming", "observed_ns": "4", "held": False},
                    {"event": "held_flat", "observed_ns": "5", "held": None},
                    {"event": "restart_limited", "observed_ns": "6", "held": None},
                    {"event": "finishing", "observed_ns": "7", "held": True}]
        texts = [text for key, text in notify.messages(run(restarts=restarts)) if ":restart:" in key]
        self.assertEqual(len(texts), 6)  # held_flat only ends a start; venue_flat_while_held already said so
        self.assertIn("interrupted without closing", texts[0])
        self.assertIn("The strategy no longer manages its exits and opens nothing", texts[1])
        self.assertIn("what the check finds is said here next", texts[1])
        self.assertNotIn("protected", texts[1])  # no claim before the check (20261114-24)
        self.assertIn("close the position at Binance", texts[1])
        keys = [key for key, _ in notify.messages(run(restarts=restarts)) if ":restart:" in key]
        self.assertEqual(keys[1], "run-a:restart:resuming:2", "the key the earlier text was sent under: no resend")
        self.assertIn("flat at Binance again", texts[2])
        self.assertIn("flat account", texts[3])
        self.assertIn("waits, at most an hour, before it starts the run again by itself", texts[4])
        self.assertIn("closes its positions and is then over", texts[5])
        [(key, text)] = [found for found in notify.messages(run(restarts=[restarts[0] | {"text": views.UNCONNECTED_TEXT}])) if ":restart:" in found[0]]
        self.assertEqual(key, keys[0])
        self.assertIn("the connection failed or Binance did not let it read the account", text)
        killed = run(state_="interrupted", restarts=restarts)
        killed["host"]["memory_killed"] = True
        told = [text for key, text in notify.messages(killed) if ":restart:" in key]
        self.assertEqual((told[:4], told[5:]), (texts[:4], texts[5:]))
        self.assertIn("killed at its memory limit", told[4])
        self.assertNotIn("memory", texts[4])

    def test_a_run_left_without_its_strategy_is_told_once_when_that_lasts(self):
        """#5455, #5456: damaged records, a restart refused every pass and a stuck runner each left a position with
        nothing managing it and sent nothing."""
        self.unwatched.stop()
        minute = 60 * 10**9
        damaged = [{"source": "native", "state": "invalid"}, {"source": "custody", "state": "complete"}]
        held, quiet = {"archived": False, "released": False}, [[str(DAY), "1"]]
        killed = run(state_="interrupted")
        killed["host"]["memory_killed"] = True
        cases = (("unreadable", run(state_=None, evidence=damaged, custody=held), "out/events.jsonl is damaged"),
                 ("not-restarted", run(state_="interrupted"), "has not started again for over ten minutes (LIVE_KEY_UNVERIFIED)"),
                 ("not-restarted", killed, "(LIVE_KEY_UNVERIFIED), killed at its memory limit. It closed no position"),
                 ("not-restarted", run(state_="interrupted", restarts=[
                     {"event": "restart_limited", "observed_ns": str(DAY)}]), "The control keeps trying"),  # its hour is over
                 ("unseen", run(state_=None, evidence=[{"source": "host", "state": "unknown"}], custody=held),
                  "could not be looked up in Docker"),
                 ("inputs", run(state_=None, evidence=[{"source": "host", "state": "unknown"}], custody=held,
                                inputs_damaged=True), "one of its declared inputs"),
                 ("quiet", run(minute_results=quiet), "no minute result"), ("quiet", run(), "no minute result"))
        for kind, fact, said in cases:
            with self.subTest(kind=kind, fact=fact["host"]):
                notify._TROUBLES.clear()
                (self.root / "notify" / "state.json").unlink(missing_ok=True)
                self.facts = []
                self.tick(DAY)
                self.facts = [fact]
                start, sent = DAY + HOUR, []
                for at in (0, 1, 2, 9, 10, 11, 60):
                    call = Telegram()
                    notify.tick(self.config, call=call, now=start + at * minute, refusal=lambda _: "LIVE_KEY_UNVERIFIED")
                    sent += [(at, text) for text in call.texts() if "started." not in text and "within an hour" not in text]
                self.assertEqual([at for at, _ in sent], [1 if kind in ("unreadable", "inputs") else 10])
                self.assertIn(said, sent[0][1])

    def test_a_passing_trouble_and_a_run_the_control_or_user_already_ended_are_not_told(self):
        self.unwatched.stop()
        minute = 60 * 10**9
        self.tick(DAY)
        limited = [{"event": "restart_limited", "observed_ns": str(DAY + HOUR)}]  # the control waits up to an hour
        damaged = [{"source": "native", "state": "invalid"}]
        for at in range(40):
            now = DAY + HOUR + at * minute
            self.facts = [run("a", "interrupted" if at % 10 else "running", minute_results=[[str(now), "1"]]),
                          run("b", "interrupted", restarts=limited), run("c", minute_results=[[str(now - 2 * minute), None]]),
                          run("d", None, evidence=damaged, custody={"released": True, "archived": True}),
                          run("e", "running", "reconcile"),
                          run("f", restarts=[{"event": "resuming", "held": True, "observed_ns": "7"},
                                             {"event": "held_covered", "observed_ns": "8"}])]
            texts = self.tick(now).texts()
            self.assertEqual([text for text in texts if " over ten minutes" in text or "damaged" in text], [])

    def test_a_held_start_says_what_its_reads_show_of_the_stops_at_binance(self):
        """20261114-24: a passed and a failed check are different messages, and a position with no stop says so."""
        bare = {"symbol": "BTCUSDT", "side": "LONG", "position": "0.002", "stops": "0"}

        def verdict(ns, event="held_uncovered", **fields):
            row = {"event": event, "observed_ns": ns, "held": None, "holding": 1, "uncovered": [], "entries": 0,
                   "entries_kept": False, "unreadable": False, **fields}
            return {**row, "text": views.held_text(row)}

        restarts = [{"event": "resuming", "observed_ns": "1", "held": True, "text": views.HELD_TEXT},
                    verdict("2", uncovered=[bare]), verdict("3", "held_covered"),
                    verdict("4", entries=2), verdict("5", entries=2, entries_kept=True),
                    verdict("6", uncovered=[bare], entries=1), verdict("7", unreadable=True, holding=None),
                    verdict("8", "held_covered", holding=0), verdict("9")]
        sent = [(key, text) for key, text in notify.messages(run(restarts=restarts)) if ":restart:" in key]
        self.assertEqual([key for key, _ in sent], ["run-a:restart:resuming:1"] + [
            f"run-a:restart:{row['event']}:{row['observed_ns']}" for row in restarts[1:]])
        texts = [text for _, text in sent]
        self.assertIn("has a position with NO STOP at Binance: BTCUSDT LONG 0.002 (stops 0). Nothing will close it",
                      texts[1])
        self.assertIn("holds only positions that have their stop at Binance", texts[2])
        self.assertIn("has 2 inherited entry order(s) working at Binance and is cancelling them", texts[3])
        self.assertIn("could NOT cancel 2 inherited entry order(s): they are still working at Binance", texts[4])
        self.assertIn("now. It also has 1 inherited entry order(s) working", texts[5])
        self.assertIn("cannot verify that its positions have stops", texts[6])
        self.assertIn("holds no position, but orders are still open at Binance", texts[7])
        self.assertIn("cannot verify that its positions have stops", texts[8], "a check that names nothing is no pass")
        for text in (texts[1], texts[4], texts[6]):
            self.assertIn("at Binance now", text)
        for text in (texts[0], texts[2], texts[7]):
            self.assertIn("The run trades again by itself once the account is flat", text)
        for text in (texts[2], texts[3], texts[4], texts[6], texts[7]):
            self.assertNotIn("NO STOP", text)

    def test_a_run_that_cannot_book_a_settlement_says_it_ends(self):
        for settled in (False, True):
            restarts = [{"event": "venue_flat_while_held", "observed_ns": "1", "settled": settled},
                        {"event": "resuming", "observed_ns": "2", "held": False, "settled": settled}]
            texts = [text for key, text in notify.messages(run(restarts=restarts)) if ":restart:" in key]
            self.assertEqual(["It now ends" in text for text in texts], [settled] * 2)
            self.assertEqual(["trades" in text for text in texts], [not settled] * 2)

    def test_a_closed_run_stays_read_until_the_summary_after_its_last_fill_and_while_it_holds_the_newest_wallet(self):
        self.tick(DAY)
        ended = {"host": {"state": "clean_stopped", "mode": "run", "exit_code": 0}, "custody": {"archived": True},
                 "terminal": {"observed_ns": str(DAY + 2 * HOUR)}}
        compared = {"day": "2026-11-09", "state": "done"}
        self.facts = [run("run-a", orders=[fill("t1", DAY + HOUR)], daily_fills={"2026-11-09": 1}, compare=compared,
                          **ended),
                      run("run-b", account={"usdt_wallet": "99", "observed_ns": str(DAY + HOUR)}, compare=compared,
                          **ended)]
        self.tick(DAY + 3 * HOUR)
        self.assertEqual(self.record()["closed"], [])
        summary = self.tick(DAY + 24 * HOUR + 10).texts()
        self.assertIn("Fills: 1", summary[0])
        self.assertIn("Wallet: 99 USDT", summary[0])
        self.assertEqual(self.record()["closed"], ["run-a"])  # run-b still holds the newest wallet observation

    def test_the_daily_comparison_reports_unexplained_decisions_the_week_and_repeated_failures(self):
        done = {"day": "2026-11-08", "state": "done", "unexplained_count": 2, "unexplained_week": 3,
                "unexplained": [{"at": "2026-11-08T03:00:00Z", "at_ns": 1, "class": "run_only"}],
                "measures": {"groups": 9, "entries_unfilled": 1, "partial_fills": 0, "fills_paired": 7, "adverse_slippage_bps": 2.25,
                             "fees": {"difference": "0.01"}, "equity_change": {"difference": "-0.4"},
                             "holds": {"held": 2, "held_ns_median": 4 * 10**9, "held_ns_p90": 31 * 10**9}}}
        sent = [(key, text) for key, text in notify.messages(run(compare=done)) if ":compare" in key]
        self.assertEqual([key for key, _ in sent], ["run-a:compare:2026-11-08", "run-a:compare-week:2026-11-08"])
        self.assertIn("2 of its decisions differ from the replay's with no known cause, or have an order that only one side had refused (the first at "
                      "2026-11-08T03:00:00Z)", sent[0][1])
        self.assertIn("9 decisions, 3 unexplained; entries the replay filled and Live did not: 1; partial fills: 0; "
                      "mean adverse slippage: 2.2 bps over 7 fills sent alike; fees Live less replay: 0.01 USDT; equity change Live less "
                      "replay: -0.4 USDT; held entries: 2 (median 4 s, p90 31 s)", sent[1][1])
        for slippage, told in ((2.25, "2.2 bps over 7 fills sent alike"), (None, "none sent alike")):
            apart = {**done, "measures": {**done["measures"], "fills_apart": 2, "adverse_slippage_bps": slippage}}
            self.assertIn(f"mean adverse slippage: {told} (2 left out: sent at another time or as another type); fees",
                          [text for key, text in notify.messages(run(compare=apart)) if "compare-week" in key][0])
        weekday = {**done, "day": "2026-11-09", "unexplained_count": 0}
        self.assertEqual([key for key, _ in notify.messages(run(compare=weekday)) if ":compare" in key], [])
        for failures, expected in ((1, []), (2, ["run-a:compare-failed:2026-11-09"])):
            failed = {"day": "2026-11-09", "state": "failed", "code": "LIVE_COMPARE_EMPTY", "failures": failures}
            self.assertEqual([key for key, _ in notify.messages(run(compare=failed)) if ":compare" in key], expected)

    def test_an_ended_run_stays_read_until_its_last_day_is_compared_or_three_days_pass(self):
        self.tick(DAY)
        ended = {"host": {"state": "clean_stopped", "mode": "run", "exit_code": 0}, "custody": {"archived": True},
                 "terminal": {"observed_ns": str(DAY + 2 * HOUR)}}
        self.facts = [run("run-a", compare={"day": "2026-11-09", "state": "waiting"}, **ended)]
        self.tick(DAY + 24 * HOUR + 10)
        self.assertEqual(self.record()["closed"], [])  # the summary after its last day is out, the comparison not
        self.facts[0]["compare"] = {"day": "2026-11-09", "state": "empty"}
        self.tick(DAY + 25 * HOUR)
        self.assertEqual(self.record()["closed"], ["run-a"])
        self.facts = [run("run-b", compare=None, **ended)]
        for days in (2, 3):  # the summary of 11-12, three days after its last, is still read
            self.tick(DAY + days * 24 * HOUR + 10)
            self.assertEqual(self.record()["closed"], ["run-a"])
        self.tick(DAY + 4 * 24 * HOUR + 10)
        self.assertEqual(self.record()["closed"], ["run-a", "run-b"])

    def test_an_archived_run_whose_journal_cannot_be_read_stays_read_until_its_day_is_told(self):
        """#6951: it was closed at the first tick, so the next day's summary never read it."""
        self.tick(DAY)
        self.facts = [run("run-a", host={"state": "clean_stopped", "mode": "run", "exit_code": 0}, custody={"archived": True},
                          terminal=None, daily_fills=None, positions=None, minute_results=None,
                          evidence=[{"source": "lifecycle", "state": "ok", "observed_ns": str(DAY + 2 * HOUR)},
                                    {"source": "native", "state": "invalid", "observed_ns": None}])]
        self.tick(DAY + 3 * HOUR)
        self.assertEqual(self.record()["closed"], [])
        self.assertRegex("\n".join(self.tick(DAY + 24 * HOUR + 10).texts()), "Fills: 0, without those of run-a")
        self.tick(DAY + 4 * 24 * HOUR + 10)
        self.assertEqual(self.record()["closed"], ["run-a"])

    def test_no_failure_of_notification_reaches_the_maintenance_loop(self):
        self.tick(DAY)
        self.facts = [run()]
        notify.tick(self.config, call=Telegram(failures=[RuntimeError("unexpected")]), now=DAY + 10)
        with patch.object(notify, "collect", side_effect=OSError("disk")):
            notify.tick(self.config, call=Telegram(), now=DAY + 20)
        (self.root / "notify" / "state.json").write_text("{")
        notify.tick(self.config, call=Telegram(), now=DAY + 30)
        self.assertEqual(notify.view(self.root)["last_error"], {"code": "unavailable", "at_ns": None})
        os.chmod(self.root / "notify", 0o755)
        notify.tick(self.config, call=Telegram(), now=DAY + 40)


class Collecting(LiveViewFixture):
    def test_damaged_declared_inputs_are_told_as_such_until_the_account_is_free(self):
        config, path = SimpleNamespace(root=self.root), self.directory / "inputs" / "strategy.py"
        whole = path.read_bytes()

        def damaged():
            return notify.collect(config, set())[0]["inputs_damaged"]

        path.write_bytes(b"changed")
        self.assertFalse(damaged())  # prepared only: it holds no account
        self.assertIsNone(notify._trouble(notify.collect(config, set())[0], 0, None))
        notify.state.append(self.root / "account.jsonl", "reserved", self.run_id)
        self.assertTrue(damaged())
        path.unlink()
        self.assertTrue(damaged())
        path.write_bytes(whole)
        self.assertFalse(damaged())
        path.unlink()
        manifest = self.directory / "inputs" / "manifest.json"
        kept = manifest.read_bytes()
        manifest.write_bytes(b"{")
        self.assertFalse(damaged())  # told as the damaged manifest
        partial = json.loads(kept)
        del partial["source"]
        manifest.write_text(json.dumps(partial))
        self.assertFalse(damaged())  # and never an error that keeps the other runs from being told
        manifest.write_bytes(kept)
        notify.state.append(self.root / "account.jsonl", "released", self.run_id, reason="never_armed")
        self.assertFalse(damaged())

    def test_collect_reads_the_browser_safe_view_with_a_safe_stop_reason_and_the_manifest_candidate(self):
        self.native("order", native={"type": "OrderFilled", "client_order_id": "cid-1", "trade_id": "t1",
                                     "instrument_id": "BTCUSDT-PERP.BINANCE", "ts_event": 1794000000000000001,
                                     "order_side": "BUY", "last_qty": "0.001", "last_px": "75000"})
        self.native("stopping", reason="SECRET reason with spaces")
        facts = notify.collect(SimpleNamespace(root=self.root, runtime=self.manifest["runtime"]["image_ref"]), set())
        self.assertEqual([fact["source_name"] for fact in facts], ["example@1"])
        self.assertEqual(facts[0]["stop_reason"], "other")
        self.assertIsNone(facts[0]["launched_ns"], "never launched")
        texts = [text for _, text in notify.messages(facts[0])]
        self.assertEqual(texts, ["Live run probe-one (example@1) fill: BUY 0.001 BTCUSDT-PERP.BINANCE at 75000."])
        # The release names the IDE's page; each notice then ends with the run's page there, under the same key.
        with patch.dict(os.environ, {"TRADE_PAGE": "https://trade.example.com"}):
            linked = notify.messages(facts[0])
        self.assertEqual([key for key, _ in linked], [key for key, _ in notify.messages(facts[0])])
        self.assertEqual([text for _, text in linked], [texts[0] + "\nhttps://trade.example.com/?live=probe-one"])
        for page in ("http://trade.example.com", "https://trade.example.com/x", "https://evil.test\n"):
            with patch.dict(os.environ, {"TRADE_PAGE": page}):
                self.assertEqual([text for _, text in notify.messages(facts[0])], texts, page)
        self.assertEqual(notify.collect(SimpleNamespace(root=self.root,
                                                        runtime=self.manifest["runtime"]["image_ref"]), {"probe-one"}),
                         [])
        state.append(self.directory / "lifecycle.jsonl", "launch_requested", self.run_id, mode="reconcile", container="r",
                     observed_ns=7)
        (fact,) = notify.collect(SimpleNamespace(root=self.root, runtime=self.manifest["runtime"]["image_ref"]), set())
        self.assertEqual(fact["launched_ns"], 7)

        def launched_meanwhile(*args, observed=notify.views.observed):
            found = observed(*args)
            state.append(self.directory / "lifecycle.jsonl", "launch_requested", self.run_id, mode="reconcile", container="r",
                         observed_ns=8)
            return found
        with patch.object(notify.views, "observed", side_effect=launched_meanwhile):
            (fact,) = notify.collect(SimpleNamespace(root=self.root, runtime=self.manifest["runtime"]["image_ref"]), set())
        self.assertEqual(fact["launched_ns"], 7, "an ending is not told under a launch that came after it was read")
        with (self.directory / "lifecycle.jsonl").open("a") as stream:
            stream.write("{}\n")  # a damaged row hides no run
        self.assertEqual(len(notify.collect(SimpleNamespace(root=self.root,
                                                            runtime=self.manifest["runtime"]["image_ref"]), set())), 1)
