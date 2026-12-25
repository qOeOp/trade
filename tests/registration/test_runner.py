"""Runner arguments with their trade and metrics inputs, and the identity probe they are given to."""

from __future__ import annotations

from pathlib import Path
import unittest

from ledger import trials
from runtime import container
from runtime.identity import IDENTITY_FIELDS
from registration import runner, seams
from replay import room
from tests.helpers import refused, tempdir


class BusiestDayTests(unittest.TestCase):
    def test_every_contracts_quotes_and_trades_of_one_utc_day_count_as_the_exporter_writes_them(self):
        """#6193: a quote or trade-tick replay is reserved by its export's busiest day. If this fails (Nautilus moves
        its Catalog directories, a file across midnight counts whole or not at all), it is reserved too little and the
        engine's memory can run out, or so much that nothing runs beside it."""
        from nautilus_trader.model import InstrumentId
        from nautilus_trader.persistence import ParquetDataCatalog
        from market import writers
        root, day, scale = tempdir(self.addCleanup, prefix="busiest-", dir="/tmp"), 86_400_000, 10**8

        def write(folder: str, symbol: str, quotes: list[int], trades: list[int]) -> None:
            (root / folder).mkdir(parents=True)
            catalog, iid = ParquetDataCatalog(str(root / folder)), InstrumentId.from_str(f"{symbol}-PERP.BINANCE")
            writers.write_quotes(catalog, iid, [[(ts, scale, 2 * scale) for ts in quotes]], 2, "10", 0)
            writers.write_trades(catalog, iid, [[(ts, at, scale, scale, 0) for at, ts in enumerate(trades)]], 2, 0)

        first = 20_000 * day
        # 2 quotes in the first day and 3 in the next, in one file; 1 trade then 4 (a contract's own pieces lie deeper)
        write("AAAUSDT/p0", "AAAUSDT", [first, first + day - 1, first + day, first + day + 1, first + 2 * day - 1],
              [first + 5, *(first + day + at for at in range(4))])
        write("BBBUSDT", "BBBUSDT", [first + 1, first + 2], [first + day + 7])  # each file inside one day
        write("CCCUSDT", "CCCUSDT", [first + day + at for at in range(50)], [])  # in a shared root, not of this replay
        tracks = {"include_quotes": True, "include_trades": False}
        for symbols, most in ((["AAAUSDT", "BBBUSDT"], 3 + 4 + 1), (["AAAUSDT"], 3 + 4),
                              (["DDDUSDT"], container.UNSIZED_TICKS)):  # none found: nothing sizes it
            for given in (tracks, {"include_quotes": False, "include_trades": True}):
                self.assertEqual(runner.busiest_day({"root": root, "symbols": symbols}, given), most)
        self.assertEqual(runner.busiest_day({"root": root, "symbols": ["AAAUSDT"]}, {**tracks, "include_quotes": False}), 0)
        for contracts in (1, 700):
            self.assertEqual((container.probe_memory(contracts, container.UNSIZED_TICKS),
                              room.reservation(contracts, 0, 0, container.UNSIZED_TICKS)), (container.STAGE_MEMORY_BYTES,) * 2)


class RunnerTests(unittest.TestCase):
    def test_runner_arguments_give_the_window_and_selection(self):
        parsed = runner.runner_inputs(["--start", "2025-12-31T00:00:00Z", "--end", "2026-02-01T00:00:00+00:00",
                                              "--symbols", "AAAUSDT", "BBBUSDT", "--leverage", "3"])
        self.assertEqual(parsed["window"]["start"], parsed["window"]["trade_start"])
        self.assertEqual(parsed["window"]["end"] - parsed["window"]["start"], 32 * 86_400 * 10**9)
        self.assertEqual((parsed["selection"], parsed["lifecycle_bundle"]), ({"symbols": ["AAAUSDT", "BBBUSDT"]}, None))
        self.assertFalse(parsed["tracks"]["include_quotes"])
        universe = runner.runner_inputs(["--start", "2025-12-31T00:00:00Z", "--trade-start",
                                                "2026-01-01T00:00:00Z", "--end", "2026-02-01T00:00:00Z",
                                                "--universe", "pool", "--lifecycle-bundle", "lifecycle-x"])
        self.assertEqual((universe["selection"], universe["lifecycle_bundle"]), ({"universe": True}, "lifecycle-x"))
        self.assertEqual(runner.runner_inputs(["--start", "2025-12-31T00:00:00Z", "--end",
                                                      "2026-02-01T00:00:00Z", "--universe", "pool", "--execution=quotes"])["tracks"]["include_quotes"],
                         True)
        for bad in ("2025-12-31T00:00:00", "2025-13-01T00:00:00Z", "yesterday"):
            with self.subTest(time=bad):
                caught = refused(runner.runner_inputs, ["--start", bad, "--end", "2026-02-01T00:00:00Z",
                                                                "--universe", "pool"])
                self.assertEqual(caught.code, "WINDOW_INVALID")
        caught = refused(runner.runner_inputs, ["--start", "2025-12-31T00:00:00Z", "--end", "2026-02-01T00:00:00Z",
                                                "--symbols"])
        self.assertEqual((caught.code, caught.missing), ("USAGE_ERROR", ()))
        self.assertIn("--help", caught.expected)
        # refused before anything is exported (#4961)
        window = ["--start", "2026-01-01T00:00:00Z", "--end", "2026-02-01T00:00:00Z", "--universe", "pool"]
        self.assertEqual(refused(runner.runner_inputs, [*window, "--output", "/tmp/x"]).code, "RUNNER_OPTION_RESERVED")
        for start, trade_start, end in (("2026-02-01T00:00:00Z", "2026-01-01T00:00:00Z", "2026-03-01T00:00:00Z"),
                                        ("2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z", "2026-02-01T00:00:00Z")):
            with self.subTest(start=start, trade_start=trade_start, end=end):
                caught = refused(runner.runner_inputs, ["--start", start, "--trade-start", trade_start, "--end", end,
                                                        "--universe", "pool"])
                self.assertEqual(caught.code, "WINDOW_INVALID")
        # one unsplit string, as an unquoted shell variable gives
        caught = refused(runner.runner_inputs, ["--start 2025-12-31T00:00:00Z --end 2026-02-01T00:00:00Z"])
        self.assertEqual(caught.code, "USAGE_ERROR")

    def test_universe_takes_only_pool_and_excludes_symbols(self):
        window = ["--start", "2025-12-31T00:00:00Z", "--end", "2026-02-01T00:00:00Z"]
        for valid in ([*window, "--universe", "pool"], [*window, "--universe=pool"], [*window, "--universe", "pool", "--leverage", "3"]):
            with self.subTest(valid=valid):
                self.assertEqual(runner.runner_inputs(valid)["selection"], {"universe": True})
        # neither is the whole pool chosen by omission (#3816); an abbreviation, which the runner refuses, is
        # refused here too, beside a scope or in place of one (#3791), as is a runner option misspelt or
        # abbreviated (#3829), help or a value no option takes (#3851), or a value the runner refuses (#3872)
        for bad in ([*window, "--universe", "bogus"], [*window, "--universe"],
                    [*window, "--symbols", "AAAUSDT", "--universe", "pool"], window,
                    [*window, "--univ", "pool"], [*window, "--sym", "AAAUSDT"],
                    [*window, "--symbols", "AAAUSDT", "--univ", "pool"], [*window, "--universe", "pool", "--trade", "x"],
                    [*window, "--universe", "pool", "--init", "0.05"], [*window, "--universe", "pool", "--account=x"],
                    [*window, "--universe", "pool", "--help"], [*window, "--universe", "pool", "-h"],
                    [*window, "--universe", "pool", "--leverage", "3", "4"],
                    [*window, "--universe", "pool", "--execution", "zzz"]):
            with self.subTest(bad=bad):
                self.assertEqual(refused(runner.runner_inputs, bad).code, "USAGE_ERROR")

    def test_trade_ticks_are_the_entry_s_and_need_the_quote_environment(self):
        window = ["--start", "2025-12-31T00:00:00Z", "--end", "2026-02-01T00:00:00Z", "--symbols", "AAAUSDT"]
        quotes = ["--execution", "quotes", "--initial-margin", "0.05", "--maintenance-margin", "0.025"]
        self.assertFalse(runner.runner_inputs(window + quotes)["tracks"]["include_trades"])
        self.assertTrue(runner.runner_inputs(["--trade-ticks", *window, *quotes])["tracks"]["include_trades"])
        for argv in (["--trade-ticks", *window], ["--trade-ticks", *window, "--execution", "bars"]):
            self.assertEqual(refused(runner.runner_inputs, argv).code, "TRADE_TICKS_NEED_QUOTES")
        argv, _ = runner.container_runner_args([*window[:4], "--trade-ticks", *quotes, *window[4:]],
                                              {"identity": {"market_day": "c" * 32}, "symbols": ["AAAUSDT"],
                                               "root": "/x", "membership_file": "/x/membership.json"})
        self.assertNotIn("--trade-ticks", argv)
        self.assertEqual(argv[:len(window) - 2 + len(quotes)], [*window[:4], *quotes])

    def test_the_entry_s_options_are_dropped_with_their_values_and_the_inputs_are_mounted_read_only(self):
        argv, mounts = runner.container_runner_args(
            ["--start", "a", "--symbols", "AAAUSDT", "BBBUSDT", "--leverage", "3", "--lifecycle-bundle=lifecycle-x",
             "--end", "b"], {"identity": {"market_day": "c" * 32}, "symbols": ["AAAUSDT"], "root": "/x",
                             "membership_file": "/x/membership.json"})
        self.assertEqual(argv, ["--start", "a", "--leverage", "3", "--end", "b", "--market-root", runner.MARKET_ROOT,
                                "--market-day", "c" * 32, "--universe", runner.MEMBERSHIP, "--symbols", "AAAUSDT"])
        self.assertEqual([read_only for _, _, read_only in mounts], [True, True], "a strategy never writes its inputs")

    def test_metrics_and_taker_buys_are_read_by_the_entry_and_passed_on_to_the_runner_outside_the_effective_configuration(self):
        from engine import config
        window = ["--start", "2025-12-31T00:00:00Z", "--end", "2026-02-01T00:00:00Z", "--symbols", "AAAUSDT"]
        for flag, track, name in (("--metrics", "include_metrics", "metrics"), ("--kline-flow", "include_flow", "kline_flow"),
                                  ("--premium-index", "include_index", "index_series")):
            with self.subTest(flag):
                self.assertFalse(runner.runner_inputs(window)["tracks"][track])
                self.assertTrue(runner.runner_inputs([*window[:4], flag, *window[4:]])["tracks"][track])
                argv, _ = runner.container_runner_args([*window[:4], flag, *window[4:]],
                                                      {"identity": {"market_day": "c" * 32}, "symbols": ["AAAUSDT"],
                                                       "root": "/x", "membership_file": "/x/membership.json"})
                self.assertEqual(argv[:5], [*window[:4], flag])
                plain, given = (config.parse_configuration(["--describe", "--market-root", "/x", "--market-day", "a" * 32,
                                                            *window, *extra]) for extra in ([], [flag]))
                self.assertEqual((bool(getattr(plain, name)), bool(getattr(given, name))), (False, True))
                self.assertEqual(config.effective_configuration(plain), config.effective_configuration(given))

    def test_the_identity_probe_is_given_the_exported_market_to_read(self):
        from unittest import mock
        from runtime import image, inputs as runtime_inputs
        identity = {key: f"<{key}>" for key in IDENTITY_FIELDS}
        volume = container.Volume(container.inputs_volume_name("/x"))
        window = ["--start", "2025-12-31T00:00:00Z", "--end", "2026-02-01T00:00:00Z", "--universe", "pool"]
        exported = {"identity": {"market_day": "c" * 32}, "symbols": ["AAAUSDT", "BBBUSDT"], "root": "/x",
                    "membership_file": "/x/membership.json"}
        # On Docker Desktop the probe reads the volume the stages read: over the bind mount's VirtioFS a full pool's
        # probes ran past their limit and refused the segments of a history test (#6053).
        for desktop, market in ((False, Path("/x")), (True, volume)):
            with self.subTest(desktop=desktop), mock.patch.object(runtime_inputs, "wanted", lambda: desktop), \
                    mock.patch.dict(runtime_inputs._held, {"/x": (volume, None)}), \
                    mock.patch.object(image, "inspect_runtime", return_value={}) as probe:
                seams._inspect_runtime(identity, window, exported)
                self.assertEqual(probe.call_args.args[2],
                                 [(market, runner.MARKET_ROOT, True), (Path("/x/membership.json"), runner.MEMBERSHIP, True)])
        # #6203: the probe is limited to what an export of its size takes, not to the stage limit nothing reserved; a
        # quote or trade-tick export's grows with its busiest day (#6193), the stage limit when it holds none
        small = container.PROBE_MEMORY_BYTES + container.stage_peak(2, 0)
        for extra, limit in (([], small), (["--metrics"], small),
                             (["--execution", "quotes", "--initial-margin", "0.05", "--maintenance-margin", "0.025"],
                              container.STAGE_MEMORY_BYTES)):
            with self.subTest(extra=extra), mock.patch.object(runtime_inputs, "wanted", lambda: False), \
                    mock.patch.object(image, "inspect_runtime", return_value={}) as probe:
                seams._inspect_runtime(identity, [*window, *extra], exported)
                self.assertEqual(probe.call_args.args[3], limit)
                seams._inspect_runtime(identity, [*window, *extra], exported, small)  # #6254: at most its stages' limit
                self.assertEqual(probe.call_args.args[3:], (small, None))
                seams._inspect_runtime(identity, [*window, *extra], exported, None, ("0" * 16, limit))
                self.assertEqual(probe.call_args.args[3:], (limit, ("0" * 16, limit)), "#6265: with the room it runs in")
        self.assertLess(small, container.STAGE_MEMORY_BYTES // 8)
        with mock.patch.object(runner, "busiest_day", return_value=5_000_000):
            self.assertEqual(seams.probe_memory([*window, "--trade-ticks", "--execution", "quotes", "--initial-margin", "0.05",
                                                 "--maintenance-margin", "0.025"], exported),
                             2 * container.stage_peak(2, 0, 0, 5_000_000), "never more than its replay reserves")

    def test_an_export_whose_volume_cannot_be_filled_is_refused(self):
        from unittest import mock
        from runtime import inputs as runtime_inputs
        with mock.patch.object(runtime_inputs, "mounted", side_effect=RuntimeError("docker cp failed: no space left")):
            caught = refused(seams._inspect_runtime, {key: f"<{key}>" for key in IDENTITY_FIELDS}, [],
                             {"identity": {"market_day": "c" * 32}, "root": "/x", "membership_file": "/x/m.json"})
        self.assertEqual(caught.code, "RUNTIME_UNAVAILABLE")
        self.assertIn("no space left", caught.message)

    def test_the_engine_configuration_is_comparable(self):
        from engine import config
        args = config.parse_configuration(["--describe", "--market-root", "/x/market", "--market-day", "a" * 32,
                                           "--symbols", "AAAUSDT", "--start", "2025-12-31T00:00:00Z",
                                           "--end", "2026-02-01T00:00:00Z", "--trade-start", "2026-01-01T00:00:00Z"])
        key = trials.config_key(config.effective_configuration(args).values)
        self.assertEqual((key["symbols"], key["account"]), (["AAAUSDT"], config.ACCOUNT_CONTRACT))
