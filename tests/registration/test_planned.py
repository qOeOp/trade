"""What `registration add` asks the runner before it locks (registration.seams.planned, #6632), against what the runner itself
does with the same export. No Docker: the container's python arguments run here, over the mounts' host paths."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from engine.config import utc_text
from market import export, files, sources
from registration import runner, seams
from runtime import container, image
from shared.clock import day_ms
from tests.helpers import refused, tempdir
from tests.ledger.dolt import IDENTITY
from tests.market.directory import directory, seed, seed_klines

ROOT = Path(__file__).resolve().parents[2]
JAN, FEB, MARKET_DAY = date(2025, 1, 1), date(2025, 2, 1), date(2025, 2, 12)
START, END = day_ms(date(2025, 1, 30)), day_ms(date(2025, 2, 3))
HOUR = 3_600_000
SOURCE = '''
from nautilus_trader.trading import Strategy


class Idle(Strategy):
    WARMUP = {warmup}

    def __init__(self, instrument_id, bar_type, **kw):
        super().__init__()

    def replay_diagnostics(self):
        return {{}}

    def replay_integrity_findings(self, denied_or_rejected):
        return []
'''


def source(warmup: dict) -> bytes:
    return SOURCE.format(warmup=warmup).encode()


def locally(command: list[str], **options) -> subprocess.CompletedProcess:
    """The python call of a `docker run` argument list, its mount targets replaced by their host paths."""
    mounts = [dict(part.split("=", 1) for part in command[at + 1].split(",") if "=" in part)
              for at, value in enumerate(command) if value == "--mount"]
    argv = command[command.index(IDENTITY["image_ref"]) + 1:]
    for mount in mounts:
        argv = [mount["source"] + value.removeprefix(mount["target"]) if value.startswith(mount["target"]) else value
                for value in argv]
    return SUBPROCESS_RUN([sys.executable, *argv], cwd=ROOT, **{**options, "env": None})


SUBPROCESS_RUN = subprocess.run


class PlannedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempdir(cls.addClassCleanup, prefix="planned-")
        noon, last = day_ms(date(2025, 1, 31)) + 12 * HOUR, day_ms(MARKET_DAY) + sources.DAY
        traded = {  # [first minute, last with volume): the minutes run on to the market day's end
            "OLDUSDT": (START, last),      # no track of any month is imported
            "NEWUSDT": (noon, last),       # listed in January, whose metrics are not imported
            "GONEUSDT": (START, noon),     # delisted on January 31: over 7 days without volume, a derived end
            "LEFTUSDT": (START, last),     # a member in January only, trading on; no February metrics
            "WHOLEUSDT": (START, last)}    # likewise, its February metrics imported
        cls.profile = cls.market(traded, last)

    @classmethod
    def market(cls, traded: dict, last: int) -> dict:
        profile, bars = directory(cls.addClassCleanup), {}
        for symbol, (first, end) in traded.items():
            opens = list(range(first, last, 60_000))
            price = {name: [100 * 10**8] * len(opens) for name in ("open", "high", "low", "close")}
            bars[symbol, "LAST"] = {"ts_open": opens, **price, "volume": [10**8 if at < end else 0 for at in opens]}
            bars[symbol, "MARK"] = {"ts_open": opens, **price, "volume": [0] * len(opens)}
        seed(profile, month="2025-02", through=date.fromordinal(MARKET_DAY.toordinal() + 1).isoformat(), bars=bars,
             terms=[(symbol, {"price_increment": "0.01", "size_increment": "0.001"}) for symbol in traded],
             funding={symbol: [(day_ms(month), Decimal("0.0001")) for month in (JAN, FEB)] for symbol in traded},
             members=[(JAN, symbol) for symbol in traded] + [(FEB, symbol) for symbol in traded if symbol in ("OLDUSDT", "NEWUSDT")])
        market = files.open_market(profile, "import")
        with files.lock(market):  # imported months, without rows
            files.place(market, [files.write_file(market, "metrics", month, symbol, []) for month, symbol in (
                (FEB, "NEWUSDT"), (JAN, "GONEUSDT"), (JAN, "LEFTUSDT"), (JAN, "WHOLEUSDT"), (FEB, "WHOLEUSDT"))
                if symbol in traded])
        return profile

    def both(self, symbols: list[str], flags: list[str], *warmups: dict, profile: dict | None = None) -> list[str | None]:
        """Per source declaring each of `warmups`, the code registration is told, once it is checked to be the runner's own."""
        argv = ["--start", utc_text(START * 10**6), "--end", utc_text(END * 10**6), "--symbols", *symbols, *flags]
        work, tracks = tempdir(self.addCleanup, prefix="planned-"), runner.runner_inputs(argv)["tracks"]
        done = export.export_catalogs(profile or self.profile, None, symbols, START * 10**6, END * 10**6, fresh=True, root=work,
                                      workers=1, tracks=tracks)
        (work / "membership.json").write_text(json.dumps({"membership": {symbols[0]: [[START * 10**6, day_ms(FEB) * 10**6]]}}))
        inputs = {"root": Path(done["root"]), "membership_file": work / "membership.json", "symbols": symbols,
                  "identity": {"market_day": done["market_day"]}}
        sources_given = [(source(warmup), "Idle") for warmup in warmups]
        with patch("runtime.image.subprocess.run", locally), patch("runtime.inputs.wanted", lambda: False):
            answers = seams.DEFAULT.planned(IDENTITY, argv, inputs, sources_given)
        inside, mounts = runner.container_runner_args(argv, inputs)
        hosts = {target: str(host) for host, target, _ in mounts}
        for index, ((data, entry_class), answer) in enumerate(zip(sources_given, answers, strict=True)):
            path = work / f"strategy-{index}.py"
            path.write_bytes(data)
            ran = subprocess.run([sys.executable, "-m", "engine.run", "--strategy-file", str(path), "--strategy-class", entry_class,
                                  "--strategy-sha256", hashlib.sha256(data).hexdigest(), "--output", str(work / f"out-{index}"),
                                  *(hosts.get(value, value) for value in inside)], cwd=ROOT, capture_output=True, text=True)
            if answer is None:
                self.assertEqual(ran.returncode, 0, ran.stderr[-2000:])
            else:
                self.assertNotEqual(ran.returncode, 0)
                self.assertTrue(ran.stderr.rstrip().endswith(answer[1]), ran.stderr[-2000:])
        return [answer and answer[0] for answer in answers]

    def test_a_month_of_metrics_is_required_exactly_where_the_runner_requires_it(self):
        metrics = ["--metrics"]
        self.assertEqual(self.both(["NEWUSDT"], metrics, {}, {"1-MINUTE": 1000}), ["METRICS_MISSING", None],
                         "listed on January 31: its declared history first holds in February, whose metrics are imported")
        self.assertEqual(self.both(["GONEUSDT"], metrics, {}), [None], "it ended in January")
        self.assertEqual(self.both(["LEFTUSDT"], metrics, {}), ["METRICS_MISSING"], "it trades on, no member any more")
        self.assertEqual(self.both(["WHOLEUSDT"], metrics, {}), [None])
        self.assertEqual(self.both(["WHOLEUSDT", "LEFTUSDT"], metrics, {}), ["METRICS_MISSING"], "one contract is enough")
        self.assertEqual(self.both(["LEFTUSDT"], [], {}), [None], "a run without --metrics")

    def test_a_delisting_the_market_day_does_not_show_yet_is_answered_as_the_runner_does(self):
        """#6601: under 7 days without volume give no derived end. Whatever the runner's rule for that month is, registration
        is told the same (`both` compares them)."""
        end = day_ms(date(2025, 1, 31))
        self.both(["GONEUSDT"], ["--metrics"], {}, profile=self.market({"GONEUSDT": (START, end)}, END))

    def test_every_refusal_of_the_plan_is_told(self):
        quotes = ["--execution", "quotes", "--initial-margin", "0.05", "--maintenance-margin", "0.025"]
        for flags, code in ((quotes, "QUOTES_MISSING"), (["--premium-index"], "PREMIUM_INDEX_MISSING"),
                            (["--index-price"], "INDEX_PRICE_MISSING")):
            with self.subTest(code):
                self.assertEqual(self.both(["OLDUSDT"], flags, {}), [code])
        self.assertEqual(self.both(["OLDUSDT"], [], {"1-HOUR": 2}, {"1-MINUTE": 100_000}, {}),
                         ["KLINE_INTERVAL_NOT_HELD", "WARMUP_INSUFFICIENT", None], "each source has its own answer")
        seed_klines(self.profile, "OLDUSDT", [date.fromordinal(JAN.toordinal() + at) for at in range(29, 33)], volume=1440 * 10**8)
        self.assertEqual(self.both(["OLDUSDT"], ["--kline-flow"], {"1-DAY": 1}), ["KLINE_FLOW_MISSING"])

    def test_the_plan_runs_isolated_and_only_its_answers_are_taken(self):
        given = [(b"class S: pass\n", "S")]
        held = container.Held("0" * 16, 4 * 2**30)

        def told(printed: str, code: int = 0) -> list:
            with patch("runtime.image.subprocess.run",
                       return_value=subprocess.CompletedProcess([], code, printed, "why")) as calls:
                try:
                    return image.planned(IDENTITY, ["--symbols", "BTCUSDT"], given, [], held)
                finally:
                    self.command, self.timeout = calls.call_args.args[0], calls.call_args.kwargs["timeout"]

        self.assertEqual(told('[["METRICS_MISSING", "METRICS_MISSING: x"]]'), [("METRICS_MISSING", "METRICS_MISSING: x")])
        digest = hashlib.sha256(given[0][0]).hexdigest()
        self.assertEqual(self.command[-6:], ["-c", container.PLANNED, "/strategy", json.dumps([[digest, "S"]]), "--symbols", "BTCUSDT"])
        for flag in ("--read-only", "no-new-privileges", "never", "--rm", "16384m", f"{container.RESERVED}={4 * 2**30}"):
            self.assertIn(flag, self.command)
        self.assertEqual(self.command[self.command.index("--network") + 1], "none")
        self.assertEqual(self.timeout, image.PLAN_TIMEOUT)
        self.assertEqual(told("[null]"), [None])
        for printed in ("null", "[]", '[["METRICS_MISSING"]]', "[false]", "no JSON"):
            with self.subTest(printed):
                self.assertEqual(refused(told, printed).code, "RUNTIME_PROBE_INVALID")
        self.assertEqual(refused(told, "", 1).code, "RUNTIME_PROBE_INVALID", "a failed plan is no answer")


if __name__ == "__main__":
    unittest.main()
