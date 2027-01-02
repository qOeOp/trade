"""Observed account modes and v2 cash must be checked before fresh entry."""
import copy
from datetime import UTC, datetime
from decimal import Decimal
import http.client
import io
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch
import urllib.error
import urllib.parse

from engine import binance_ban, klines, rest_pace
from engine.live_errors import LiveRefusal as Refusal
from engine.live_venue import (
    require_clock, require_own_symbol,
    BinanceReadOnly, Credentials, moment, read_credentials, require_account_mode, require_admission,
)
from tests.helpers import Answer, refused


def venue_clock() -> list[dict]:
    """A reading of the venue's time with no offset, as BinanceReadOnly.clock returns it."""
    now = time.time_ns()
    return [{"sent_ns": now, "server_ms": now // 1_000_000, "received_ns": now}]


# The run's market day: today, so its month holds the tests' wall clock (engine.membership).
MARKET_DAY = datetime.now(UTC).date().isoformat()


def fixture():
    credentials = Credentials("test-key", "test-secret")
    snapshot = {
        **moment(), "credential_binding": credentials.binding,
        "config": {"canTrade": True, "dualSidePosition": True, "multiAssetsMargin": True},
        "account": {"multiAssetsMargin": True, "assets": [
            {"asset": "USDT", "walletBalance": "100", "availableBalance": "199.93889229",
             "unrealizedProfit": "0", "marginAvailable": True},
            {"asset": "USDC", "walletBalance": "100", "availableBalance": "199.93889229",
             "unrealizedProfit": "0", "marginAvailable": True},
        ]},
        "positions": [], "orders": [], "algo_orders": [],
        "symbols": {"BTCUSDT": {
            "instrument": {"status": "TRADING", "contractType": "PERPETUAL", "marginAsset": "USDT",
                           "filters": [{"filterType": "MIN_NOTIONAL", "notional": "50"},
                                       {"filterType": "PRICE_FILTER", "tickSize": "0.10"},
                                       {"filterType": "LOT_SIZE", "minQty": "0.001", "stepSize": "0.001"}]},
            "config": [{"symbol": "BTCUSDT", "marginType": "CROSSED", "leverage": 50,
                        "isAutoAddMargin": False}],
            "mark": {"markPrice": "76000"},
        }},
    }
    manifest = {"symbols": ["BTCUSDT"], "credential_binding": credentials.binding,
                "config": {"environment": "live", "drawdown_brake": "0.15", "leverage": "50"},
                "market": {"market_day": MARKET_DAY, "terms": {"BTCUSDT": {
                    "price_increment": "0.1", "size_increment": "0.0010", "min_notional": "50"}}}}
    return snapshot, manifest


def two_contracts():
    """fixture() with ETHUSDT beside BTCUSDT: one run, an instance on each."""
    snapshot, manifest = fixture()
    eth = json.loads(json.dumps(snapshot["symbols"]["BTCUSDT"]))
    eth["config"][0]["symbol"] = "ETHUSDT"
    eth["instrument"]["filters"][1]["tickSize"] = "0.01"
    eth["mark"]["markPrice"] = "2400"
    snapshot["symbols"]["ETHUSDT"] = eth
    manifest["symbols"] = ["BTCUSDT", "ETHUSDT"]
    manifest["market"]["terms"]["ETHUSDT"] = {"price_increment": "0.01", "size_increment": "0.001",
                                              "min_notional": "50"}
    return snapshot, manifest


# What Binance sends for a refused request; here it arrives with HTTP 200 where the answer should be.
ERROR_ANSWER = {"code": -1003, "msg": "Too many requests."}


def answering_200(server_time=None, exchange_info=None, **wrong) -> BinanceReadOnly:
    """The real read-only client over a venue that answers every GET with HTTP 200 and fixture()'s account, except
    for the answers given here: the venue's time, its instrument list, or its `settings` or `marks`."""
    snapshot, _ = fixture()
    details = snapshot["symbols"]["BTCUSDT"]
    answers = {"/fapi/v2/account": snapshot["account"], "/fapi/v1/accountConfig": snapshot["config"],
               "/fapi/v3/positionRisk": [], "/fapi/v1/openOrders": [], "/fapi/v1/openAlgoOrders": [],
               "/fapi/v1/exchangeInfo": exchange_info or {"symbols": [{"symbol": "BTCUSDT", **details["instrument"]}]},
               "/fapi/v1/symbolConfig": wrong.get("settings", details["config"]),
               "/fapi/v1/premiumIndex": wrong.get("marks", [{"symbol": "BTCUSDT", **details["mark"]}]),
               "/fapi/v1/commissionRate": {}}

    def respond(request, timeout):
        path = urllib.parse.urlsplit(request.full_url).path
        answer = (server_time or {"serverTime": time.time_ns() // 1_000_000}) if path == BinanceReadOnly.TIME \
            else answers[path]
        return Answer(answer)

    client = BinanceReadOnly(Credentials("test-key", "test-secret"))
    client.opener = SimpleNamespace(open=respond)
    return client


class LiveClockTest(unittest.TestCase):
    def clock(self, sent, received, server_ms=1_000_000):
        ms = 1_000_000
        return {"sent_ns": (server_ms + sent) * ms, "server_ms": server_ms, "received_ns": (server_ms + received) * ms}

    def test_only_a_clock_inside_the_venues_limits_is_admitted(self):
        for samples, code in (
                ([(0, 0)], None), ([(-2499, 999)], None), ([(-2500, 0)], "LIVE_CLOCK"), ([(0, 1000)], "LIVE_CLOCK"),
                ([(-3000, 10), (-20, 10), (-3000, 10)], None),  # One stall in the path is not an offset.
                ([(-10, 3000), (-10, 20)], None),
                ([(-3000, 10), (-2600, 10), (-2500, 10)], "LIVE_CLOCK"),
                ([(-10, 1500), (-10, 1000)], "LIVE_CLOCK")):
            with self.subTest(samples=samples):
                snapshot = {"clock": [self.clock(*sample) for sample in samples]}
                if code is None:
                    require_clock(snapshot)
                else:
                    self.assertEqual(refused(require_clock, snapshot, error=Refusal).code, code)

    def test_a_missing_time_is_refused(self):
        for snapshot in ({}, {"clock": []}, {"clock": [{"sent_ns": 1, "received_ns": 2}]},
                         {"clock": [{"sent_ns": 1, "server_ms": None, "received_ns": 2}]}):
            with self.subTest(snapshot):
                caught = refused(require_clock, snapshot, error=Refusal)
            self.assertEqual(caught.code, "LIVE_ACCOUNT_RESPONSE")

    def test_each_sample_brackets_the_venues_time_with_this_clock(self):
        now = [1_000_000_000]

        def venue(_path, **_):
            now[0] += 100_000_000
            server = now[0] // 1_000_000
            now[0] += 50_000_000
            return {"serverTime": server}

        client = BinanceReadOnly(Credentials("key", "secret"))
        with patch.object(client, "get", side_effect=venue), patch.object(time, "time_ns", side_effect=lambda: now[0]):
            samples = client.clock()
        self.assertEqual(len(samples), 3)
        self.assertEqual(samples[0], {"sent_ns": 1_000_000_000, "server_ms": 1100, "received_ns": 1_150_000_000})

    def test_an_answer_with_http_200_that_lacks_its_field_is_a_refusal_at_each_read(self):
        """20261114-29: these three reads raised KeyError or TypeError, which is no Live refusal."""
        snapshot = answering_200().snapshot(["BTCUSDT"])
        self.assertEqual(snapshot["symbols"]["BTCUSDT"]["instrument"]["status"], "TRADING")
        self.assertEqual(snapshot["account"], fixture()[0]["account"])
        reads = {
            "a signed request's timestamp": lambda wrong: answering_200(server_time=wrong).get("/fapi/v2/account"),
            "the clock": lambda wrong: answering_200(server_time=wrong).clock(),
            "the instrument list": lambda wrong: answering_200(exchange_info=wrong).snapshot(["BTCUSDT"]),
            "the contracts' settings": lambda wrong: answering_200(settings=wrong).snapshot(["BTCUSDT"]),
            "the marks": lambda wrong: answering_200(marks=wrong).snapshot(["BTCUSDT"]),
        }
        for name, read in reads.items():
            for wrong in (ERROR_ANSWER, ["unexpected"], {"symbols": [{"pair": "BTCUSDT"}]}, {"symbols": [None]}):
                with self.subTest(read=name, answer=wrong):
                    self.assertEqual(refused(read, wrong, error=Refusal).code, "LIVE_ACCOUNT_RESPONSE")

    def test_the_runner_reader_stays_on_futures_and_its_declared_paths(self):
        client = BinanceReadOnly(Credentials("key", "secret"))
        self.assertEqual(client.ORIGIN, "https://fapi.binance.com")
        self.assertEqual({path.split("/")[1] for path in client.PUBLIC | client.PRIVATE}, {"fapi"})
        self.assertEqual(refused(client.get, "/sapi/v1/capital/withdraw/apply", error=Refusal).code, "LIVE_READ_PATH")


class LiveAdmissionTest(unittest.TestCase):
    def test_wrong_account_modes_and_foreign_exposure_are_not_adopted(self):
        base, manifest = fixture()
        changes = [
            ("config", {"canTrade": True, "dualSidePosition": False, "multiAssetsMargin": True}),
            ("config", {"canTrade": True, "dualSidePosition": True, "multiAssetsMargin": False}),
            ("config", {"canTrade": False, "dualSidePosition": True, "multiAssetsMargin": True}),
            ("orders", [{"symbol": "ETHUSDT"}]),
            ("algo_orders", [{"symbol": "BTCUSDT"}]),
            ("positions", [{"symbol": "ETHUSDT", "positionAmt": "-0.1"}]),
            ("credential_binding", "other-key"),
            ("observed_ns", time.time_ns() - 60_000_000_000),
        ]
        for key, value in changes:
            with self.subTest(key=key, value=value), self.assertRaises(Refusal):
                require_admission({**base, key: value}, manifest, Decimal("100"))

    def test_the_first_arming_needs_a_flat_account_and_a_later_entry_may_join_its_own_symbol(self):
        own = [("positions", [{"symbol": "BTCUSDT", "positionAmt": "0.001"}]), ("orders", [{"symbol": "BTCUSDT"}]),
               ("algo_orders", [{"symbol": "BTCUSDT"}])]
        for key, value in own:
            base, manifest = fixture()
            with self.subTest(key=key):
                caught = refused(require_admission, {**base, key: value}, manifest, Decimal("100"), error=Refusal)
            self.assertEqual(caught.code, "LIVE_ACCOUNT_NOT_FLAT")
            require_admission({**base, key: value}, manifest, Decimal("100"), flat=False)

    def test_usdt_available_and_margin_eligibility_are_required_each_with_its_own_reason(self):
        # Only cash below the floor is LIVE_FUNDS ("add USDT"); an unusable answer or margin flag is not. Available
        # collateral that all assets share does not stand in for the USDT wallet.
        for wallet, available, eligible, code in [("100", "50", True, "LIVE_FUNDS"), ("100", "-1", True, "LIVE_FUNDS"),
                                                  ("0.01", "199.93889229", True, "LIVE_FUNDS"),
                                                  ("100", "NaN", True, "LIVE_ACCOUNT_RESPONSE"),
                                                  ("100", "Infinity", True, "LIVE_ACCOUNT_RESPONSE"),
                                                  ("100", "199.93889229", False, "LIVE_ACCOUNT_MODE"),
                                                  ("100", "199.93889229", "true", "LIVE_ACCOUNT_MODE")]:
            observation, manifest = fixture()
            observation["account"]["assets"][0].update(walletBalance=wallet, availableBalance=available,
                                                       marginAvailable=eligible)
            with self.subTest(wallet=wallet, available=available, eligible=eligible):
                self.assertEqual(refused(require_admission, observation, manifest, Decimal("100"),
                                         error=Refusal).code, code)

    def test_all_reported_assets_require_unique_nonempty_names(self):
        for asset in ["USDT", "USDC", "", " ", " USDC", None]:
            observation, manifest = fixture()
            observation["account"]["assets"].append({"asset": asset, "walletBalance": "0"})
            with self.subTest(asset=asset), self.assertRaises(Refusal):
                require_admission(observation, manifest, Decimal("100"))

    def test_other_asset_nonfinite_or_negative_wallet_refuses_fresh_entry(self):
        # A wallet that is no number is an incomplete answer (read again), not missing cash (add USDT).
        for wallet, code in [("NaN", "LIVE_ACCOUNT_RESPONSE"), ("sNaN", "LIVE_ACCOUNT_RESPONSE"),
                             ("Infinity", "LIVE_ACCOUNT_RESPONSE"), ("-Infinity", "LIVE_ACCOUNT_RESPONSE"),
                             ("-0.01", "LIVE_FUNDS")]:
            for asset in (0, 1):
                observation, manifest = fixture()
                observation["account"]["assets"][asset]["walletBalance"] = wallet
                with self.subTest(wallet=wallet, asset=asset):
                    self.assertEqual(refused(require_admission, observation, manifest, Decimal("100"),
                                             error=Refusal).code, code)

    def test_asset_count_is_not_fixed_and_zero_wallet_assets_are_kept(self):
        for count in [0, 1, 12]:
            observation, manifest = fixture()
            observation["account"]["assets"].extend(
                {"asset": f"ASSET{index}", "walletBalance": "0"} for index in range(count)
            )
            with self.subTest(extra_assets=count):
                require_admission(observation, manifest, Decimal("100"))

    def test_missing_usdt_or_cash_fields_fail_closed(self):
        for key in ["asset", "walletBalance", "availableBalance", "marginAvailable"]:
            observation, manifest = fixture()
            del observation["account"]["assets"][0][key]
            with self.subTest(key=key), self.assertRaises(Refusal):
                require_admission(observation, manifest, Decimal("100"))
        observation, manifest = fixture()
        observation["account"]["assets"] = observation["account"]["assets"][1:]
        with self.assertRaises(Refusal):
            require_admission(observation, manifest, Decimal("100"))

    def test_budget_must_be_positive(self):
        for budget in ["0", "-1", "NaN", "Infinity"]:
            observation, manifest = fixture()
            with self.subTest(budget=budget):
                caught = refused(require_admission, observation, manifest, Decimal(budget), error=Refusal)
            self.assertEqual(caught.code, "LIVE_BUDGET")
        observation, manifest = fixture()
        self.assertEqual(require_admission(observation, manifest, Decimal("100")), Decimal("100"))
        observation, manifest = fixture()  # no fixed cap: the floor follows the wallet (the user, 2026-11-21)
        observation["account"]["assets"][0].update(walletBalance="5000", availableBalance="5000")
        self.assertEqual(require_admission(observation, manifest, Decimal("4250")), Decimal("5000"))

    def test_admission_returns_replays_equity_the_wallet_plus_its_unrealized_result(self):
        observation, manifest = fixture()
        observation["account"]["assets"][0].update(walletBalance="120", availableBalance="80.5",
                                                   unrealizedProfit="-4.5")
        self.assertEqual(require_admission(observation, manifest, Decimal("50")), Decimal("115.5"))
        for unrealized in ("NaN", "Infinity"):
            observation["account"]["assets"][0]["unrealizedProfit"] = unrealized
            with self.subTest(unrealized=unrealized):
                self.assertEqual(refused(require_admission, observation, manifest, Decimal("50"),
                                         error=Refusal).code, "LIVE_ACCOUNT_RESPONSE")

    def test_the_runs_own_margin_shrinks_neither_an_entrys_floor_nor_its_3x_base(self):
        # Leverage 3, wallet 1000, floor 850 (85% at the first arming): the run's own 1000 USDT position takes 333.33 of
        # initial margin, so Binance reports 666.67 available. Replay's rule 2 still admits up to 3 times its equity,
        # 3000 here (issue #4211); a flat start's available balance is still read against the floor.
        observation, manifest = fixture()
        manifest["config"]["leverage"] = "3"
        observation["symbols"]["BTCUSDT"]["config"][0]["leverage"] = 3
        observation["account"]["assets"][0].update(walletBalance="1000", availableBalance="666.67",
                                                   unrealizedProfit="0")
        observation["positions"] = [{"symbol": "BTCUSDT", "positionSide": "LONG", "positionAmt": "0.013"}]
        self.assertEqual(require_admission(observation, manifest, Decimal("850"), flat=False, symbols=["BTCUSDT"]),
                         Decimal("1000"))
        observation["account"]["assets"][0]["walletBalance"] = "849.99"  # the wallet itself below the floor
        self.assertEqual(refused(require_admission, observation, manifest, Decimal("850"), flat=False,
                                 symbols=["BTCUSDT"], error=Refusal).code, "LIVE_FUNDS")
        observation["account"]["assets"][0]["walletBalance"] = "1000"
        observation["positions"] = []
        self.assertEqual(refused(require_admission, observation, manifest, Decimal("850"),
                                 error=Refusal).code, "LIVE_FUNDS")

    def test_a_small_account_is_refused_only_when_nothing_else_is_found(self):
        observation, manifest = fixture()
        observation["account"]["assets"][0].update(walletBalance="84", unrealizedProfit="10")
        ask = lambda: refused(require_admission, observation, manifest, Decimal("85"), flat=False, symbols=["BTCUSDT"], error=Refusal)
        self.assertEqual((ask().code, ask().detail, ask().equity), ("LIVE_FUNDS", "entry_wallet_low", Decimal("94")))
        observation["symbols"]["BTCUSDT"]["instrument"]["filters"][0]["notional"] = "51"
        self.assertEqual(ask().code, "TERMS_CHANGED")
        observation, manifest = fixture()
        observation["account"]["assets"][0].update(walletBalance="84")
        observation["positions"] = [{"symbol": "ETHUSDT", "positionSide": "LONG", "positionAmt": "1"}]
        self.assertEqual(ask().code, "LIVE_ACCOUNT_NOT_FLAT")

    def test_minimum_notional_and_lot_both_must_fit_three_times_equity(self):
        # Wallet 100 USDT: the limit is 300.
        for minimum, mark in [("300.01", "76000"), ("50", "300010")]:
            observation, manifest = fixture()
            details = observation["symbols"]["BTCUSDT"]
            details["instrument"]["filters"][0]["notional"] = minimum
            manifest["market"]["terms"]["BTCUSDT"]["min_notional"] = minimum
            details["mark"]["markPrice"] = mark
            with self.subTest(minimum=minimum, mark=mark):
                caught = refused(require_admission, observation, manifest, Decimal("100"), error=Refusal)
            self.assertEqual(caught.code, "LIVE_MINIMUM_SIZE")
        observation, manifest = fixture()
        observation["symbols"]["BTCUSDT"]["mark"]["markPrice"] = "300000"
        require_admission(observation, manifest, Decimal("100"))

    def test_a_mark_price_that_is_not_positive_is_an_incomplete_answer_not_a_minimum_size(self):
        for mark in ("0", "-1", "NaN"):
            observation, manifest = fixture()
            observation["symbols"]["BTCUSDT"]["mark"]["markPrice"] = mark
            with self.subTest(mark=mark):
                self.assertEqual(refused(require_admission, observation, manifest, Decimal("10"),
                                         error=Refusal).code, "LIVE_ACCOUNT_RESPONSE")

    def test_terms_other_than_the_markets_are_refused_with_both_values(self):
        for name, filter_type, field, value in (("price_increment", "PRICE_FILTER", "tickSize", "0.01"),
                                                ("size_increment", "LOT_SIZE", "stepSize", "0.002"),
                                                ("min_notional", "MIN_NOTIONAL", "notional", "100")):
            observation, manifest = fixture()
            for row in observation["symbols"]["BTCUSDT"]["instrument"]["filters"]:
                if row["filterType"] == filter_type:
                    row[field] = value
            with self.subTest(name=name):
                caught = refused(require_admission, observation, manifest, Decimal("100"), error=Refusal)
            self.assertEqual(caught.code, "TERMS_CHANGED")
            self.assertIn(f"exchange {value}", caught.message)

    def test_wrong_margin_auto_add_or_missing_settings_fail_closed(self):
        base, manifest = fixture()
        good = base["symbols"]["BTCUSDT"]["config"][0]
        cases = [[], [{**good, "marginType": "ISOLATED"}], [{**good, "symbol": "ETHUSDT"}],
                 [{**good, "isAutoAddMargin": True}], [{**good, "leverage": 0}], [{**good, "leverage": 20}]]
        for settings in cases:
            observation = copy.deepcopy(base)
            observation["symbols"]["BTCUSDT"]["config"] = settings
            with self.subTest(settings=settings), self.assertRaises(Refusal):
                require_admission(observation, manifest, Decimal("100"))

    def test_instrument_contract_checks_remain(self):
        for key, value in [("status", "PENDING_TRADING"), ("contractType", "CURRENT_QUARTER"),
                           ("marginAsset", "USDC")]:
            observation, manifest = fixture()
            observation["symbols"]["BTCUSDT"]["instrument"][key] = value
            with self.subTest(key=key), self.assertRaises(Refusal):
                require_admission(observation, manifest, Decimal("100"))

    def test_each_contract_of_the_run_is_admitted_with_its_own_settings_and_terms(self):
        observation, manifest = two_contracts()
        require_admission(observation, manifest, Decimal("85"))
        for change, code in ((lambda o: o["symbols"]["ETHUSDT"]["config"][0].update(leverage=20), "LIVE_MARGIN_MODE"),
                             (lambda o: o["symbols"]["ETHUSDT"]["instrument"].update(status="SETTLING"),
                              "LIVE_INSTRUMENT"),
                             (lambda o: o["symbols"]["ETHUSDT"]["instrument"]["filters"][1].update(tickSize="0.05"),
                              "TERMS_CHANGED")):
            observation, manifest = two_contracts()
            change(observation)
            with self.subTest(code=code):
                caught = refused(require_admission, observation, manifest, Decimal("85"), error=Refusal)
            self.assertEqual(caught.code, code)
        # An entry checks its own contract's status and terms; the account's modes cover every contract.
        observation, manifest = two_contracts()
        observation["symbols"]["ETHUSDT"]["instrument"]["status"] = "SETTLING"
        require_admission(observation, manifest, Decimal("85"), flat=False, symbols=["BTCUSDT"])
        with self.assertRaises(Refusal):
            require_admission(observation, manifest, Decimal("85"), flat=False, symbols=["ETHUSDT"])

    def test_positions_and_orders_on_the_runs_contracts_are_its_own(self):
        observation, manifest = two_contracts()
        observation["positions"] = [{"symbol": "ETHUSDT", "positionAmt": "0.1"}]
        observation["algo_orders"] = [{"symbol": "BTCUSDT"}]
        require_own_symbol(observation, manifest)
        observation["orders"] = [{"symbol": "SOLUSDT"}]
        self.assertEqual(refused(require_own_symbol, observation, manifest,
                                 error=Refusal).code, "LIVE_ACCOUNT_NOT_FLAT")


class AccountModeTest(unittest.TestCase):
    def test_readonly_reconcile_can_observe_losses_positions_orders_and_disabled_trading(self):
        observation, manifest = fixture()
        observation["config"]["canTrade"] = False
        observation["account"]["assets"][0].update(walletBalance="-10", availableBalance="-10",
                                                   marginAvailable=False)
        observation["account"]["assets"][1]["walletBalance"] = "-1"
        observation["positions"] = [{"symbol": "BTCUSDT", "positionAmt": "0.001"}]
        observation["orders"] = [{"symbol": "BTCUSDT"}]
        observation["algo_orders"] = [{"symbol": "BTCUSDT"}]
        require_account_mode(observation, manifest)
        with self.assertRaises(Refusal):
            require_admission(observation, manifest, Decimal("100"))

    def test_reconcile_still_requires_current_identity_and_account_modes(self):
        for field, value in [("dualSidePosition", False), ("multiAssetsMargin", False)]:
            observation, manifest = fixture()
            observation["config"][field] = value
            with self.subTest(field=field), self.assertRaises(Refusal):
                require_account_mode(observation, manifest)
        observation, manifest = fixture()
        observation["symbols"]["BTCUSDT"]["config"][0]["marginType"] = "ISOLATED"
        with self.assertRaises(Refusal):
            require_account_mode(observation, manifest)
        for key, value in [("credential_binding", "other"), ("observed_ns", 0)]:
            observation, manifest = fixture()
            observation[key] = value
            with self.subTest(key=key), self.assertRaises(Refusal):
                require_account_mode(observation, manifest)

    def test_an_observation_holds_thirty_seconds_and_a_start_agains_from_the_reads_last_answer(self):
        observation, manifest = fixture()
        at = dict.fromkeys(("observed_ns", "monotonic_ns"), 100_000_000_000)
        for read, options in ((at, {}), (dict.fromkeys(at, 0), {"answered": at})):
            observation.update(read)
            for wall, passed, held in (
                    (0, 0, True), (30_000_000_000, 30_000_000_000, True), (30_000_000_001, 30_000_000_001, False),
                    (-2_000_000_000, 1_000_000_000, True), (29_000_000_000, 31_000_000_000, False),  # set back 2 s
                    (31_000_000_000, 1_000_000_000, False)):  # the host slept, or its clock was set forward
                with self.subTest(wall=wall, passed=passed, options=options), \
                        patch("engine.live_venue.time.time_ns", return_value=100_000_000_000 + wall), \
                        patch("engine.live_venue.time.monotonic_ns", return_value=100_000_000_000 + passed):
                    if held:
                        require_account_mode(observation, manifest, **options)
                    else:
                        self.assertEqual(refused(require_account_mode, observation, manifest, **options,
                                                 error=Refusal).code, "LIVE_OBSERVATION_STALE")


class ReadOnlyVenueTest(unittest.TestCase):
    def test_named_private_file_and_no_secret_repr(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "credentials.json"
            path.write_text(json.dumps({"api_key": "hidden-key", "api_secret": "hidden-secret"}))
            path.chmod(0o600)
            credentials = read_credentials(path)
            self.assertNotIn("hidden", repr(credentials))
            path.chmod(0o644)
            self.assertEqual(refused(read_credentials, path, error=Refusal).code, "LIVE_CREDENTIAL_FILE")
            alias = Path(directory) / "alias"
            alias.symlink_to(path)
            path.chmod(0o600)
            self.assertEqual(refused(read_credentials, alias, error=Refusal).code, "LIVE_CREDENTIAL_FILE")
            for body in ({"api_key": "k"}, {"api_key": "k", "api_secret": "s", "extra": "x"},
                         {"api_key": " k", "api_secret": "s"}, {"api_key": "", "api_secret": "s"}, ["k", "s"]):
                with self.subTest(body=body):
                    path.write_text(json.dumps(body))
                    self.assertEqual(refused(read_credentials, path, error=Refusal).code, "LIVE_CREDENTIAL_FILE")
            self.assertEqual(refused(read_credentials, Path(directory) / "missing.json", error=Refusal).code, "LIVE_CREDENTIAL_FILE")

    def test_get_allowlist_rejects_order_and_configuration_mutations(self):
        client = BinanceReadOnly(Credentials("hidden-key", "hidden-secret"))
        for path in ["/fapi/v1/order", "/fapi/v1/leverage", "/fapi/v3/account",
                     "https://evil.invalid/fapi/v2/account"]:
            self.assertEqual(refused(client.get, path, error=Refusal).code, "LIVE_READ_PATH")

    def test_only_binances_own_answer_says_that_an_order_does_not_exist(self):
        client, sent = BinanceReadOnly(Credentials("hidden-key", "hidden-secret")), []
        for status, body, expected in ((400, b'{"code":-2013}', True), (400, b'{"code":-1121}', None), (400, b"<html>", None), (404, b'{"code":-2013}', None)):
            def response(request, timeout, status=status, body=body):
                sent.append(request.get_method())
                if "/fapi/v1/order?" in request.full_url:
                    raise urllib.error.HTTPError(request.full_url, status, "", {}, io.BytesIO(body))
                return Answer({"serverTime": 123} if request.full_url.endswith("/time") else [])

            with self.subTest(body), patch.object(client.opener, "open", side_effect=response):
                if expected is None:
                    self.assertEqual(refused(client.holds_none, "BTCUSDT", "x", False, 10**12, error=Refusal).code, "LIVE_ACCOUNT_UNAVAILABLE")
                else:
                    self.assertIs(client.holds_none("BTCUSDT", "x", False, 10**12), expected)
        self.assertEqual(set(sent), {"GET"})

    def test_signed_get_error_never_contains_url_signature_or_credentials(self):
        client = BinanceReadOnly(Credentials("hidden-key", "hidden-secret"))
        seen = []

        def response(request, timeout):
            seen.append(request)
            if request.full_url.endswith("/time"):
                return Answer({"serverTime": 123})
            raise urllib.error.HTTPError(request.full_url, 401, "hidden-key", {}, io.BytesIO(b"hidden-secret"))

        with patch.object(client.opener, "open", side_effect=response):
            caught = refused(client.get, "/fapi/v2/account", error=Refusal)
        self.assertEqual([request.method for request in seen], ["GET", "GET"])
        self.assertIn("signature=", seen[-1].full_url)
        self.assertNotIn("hidden", str(caught))
        self.assertNotIn("signature", str(caught))


class ReadWeightTest(unittest.TestCase):
    """Account reads weigh what Binance counts (#4225) and wait for 1 650 of its 2 400 a minute, beside the warm-up's half; an
    observation weighs the same for any number of contracts, so pacing never holds it past its 30 s (#4682)."""

    SYMBOLS = [f"C{number}USDT" for number in range(100)]

    def setUp(self):
        rest_pace.clear()
        self.addCleanup(rest_pace.clear)
        self.now = 0.0
        self.sent: list[tuple[float, str, int]] = []  # (when, path, Binance's weight)
        self.others: dict[float, int] = {}  # minute -> what else the IP sends in it
        clock = SimpleNamespace(monotonic=lambda: self.now, sleep=self.sleep, time_ns=time.time_ns, monotonic_ns=time.monotonic_ns)
        for module in ("rest_pace", "live_venue"):
            paced = patch(f"engine.{module}.time", clock)
            paced.start()
            self.addCleanup(paced.stop)

    def sleep(self, seconds):
        self.now += seconds

    def client(self) -> BinanceReadOnly:
        snapshot, _ = fixture()
        details = snapshot["symbols"]["BTCUSDT"]
        answers = {"/fapi/v2/account": snapshot["account"], "/fapi/v1/accountConfig": snapshot["config"],
                   "/fapi/v3/positionRisk": [], "/fapi/v1/openOrders": [], "/fapi/v1/openAlgoOrders": [],
                   "/fapi/v1/exchangeInfo": {"symbols": [{"symbol": name} for name in self.SYMBOLS]},
                   "/fapi/v1/symbolConfig": [{**details["config"][0], "symbol": name} for name in self.SYMBOLS],
                   "/fapi/v1/premiumIndex": [{**details["mark"], "symbol": name} for name in self.SYMBOLS],
                   "/fapi/v1/commissionRate": {"makerCommissionRate": "0.0002", "takerCommissionRate": "0.0005"},
                   }
        # Binance's published weights (with a symbol, without one), independent of engine.rest_pace's table
        weights = {"/fapi/v2/account": (5, 5), "/fapi/v1/accountConfig": (5, 5), "/fapi/v3/positionRisk": (5, 5),
                   "/fapi/v1/symbolConfig": (5, 5), "/fapi/v1/commissionRate": (20, 20),
                   "/fapi/v1/openOrders": (1, 40), "/fapi/v1/openAlgoOrders": (1, 40), "/fapi/v1/premiumIndex": (1, 10)}

        def respond(request, timeout):
            parts = urllib.parse.urlsplit(request.full_url)
            weight = weights.get(parts.path, (1, 1))[0 if "symbol" in urllib.parse.parse_qs(parts.query) else 1]
            self.sent.append((self.now, parts.path, weight))
            minute = [weight for at, _, weight in self.sent if at // 60 == self.now // 60]
            return Answer(answers.get(parts.path, {"serverTime": int(self.now * 1000)}),
                          sum(minute) + self.others.get(self.now // 60, 0))

        client = BinanceReadOnly(Credentials("test-key", "test-secret"))
        client.opener = SimpleNamespace(open=respond)
        return client

    def warm_up(self):
        """The warm-up's klines spend their half of the minute."""
        for _ in range(rest_pace.WEIGHT_PER_MINUTE // 2):
            rest_pace.take("https://fapi.binance.com/fapi/v1/klines?symbol=AAAUSDT&interval=1m&limit=499")

    def observe(self, client, symbols, **options) -> dict:
        """One observation's snapshot: its reads answer together and begin within its 30 s."""
        first, asked = len(self.sent), self.now
        snapshot = client.snapshot(symbols, **options)
        self.assertEqual(len({at for at, _, _ in self.sent[first:]}), 1)
        self.assertLess(self.sent[first][0] - asked, 30)
        return snapshot

    def test_an_observation_weighs_the_same_for_one_contract_or_a_hundred(self):
        for symbols in (self.SYMBOLS[:1], self.SYMBOLS):
            rest_pace.clear()
            first = len(self.sent)
            snapshot = self.client().snapshot(symbols)
            self.assertEqual(sorted(snapshot["symbols"]), sorted(symbols))
            self.assertEqual(snapshot["symbols"][symbols[-1]]["config"][0]["symbol"], symbols[-1])
            self.assertEqual(snapshot["symbols"][symbols[-1]]["mark"]["symbol"], symbols[-1])
            self.assertEqual(sum(weight for _, _, weight in self.sent[first:]), 117)

    def test_twelve_entries_on_fifteen_contracts_answer_at_once_and_a_longer_burst_is_spread(self):
        client = self.client()
        symbols = self.SYMBOLS[:15]
        for _ in range(12):  # twelve entries on one bar close (#4682), each with its own account read, unpaced
            self.assertNotIn("commission", self.observe(client, symbols)["symbols"][symbols[0]])
        self.assertEqual(self.now, 0)
        for _ in range(30):  # past 1 650 a minute the reads wait (their 30 s counts the wait: #4682's leftover case)
            client.snapshot(symbols)
        heaviest = max(sum(weight for at, _, weight in self.sent if begin <= at < begin + 60)
                       for begin, _, _ in self.sent)
        self.assertLessEqual(heaviest, 1650)  # Binance's 2 400 per IP, without Nautilus's own reads (#6596)
        self.assertGreaterEqual(self.now, 60)  # the burst was spread, not sent at once
        self.assertNotIn("/fapi/v1/commissionRate", [path for _, path, _ in self.sent])

    def test_the_brake_reads_at_once_though_entries_have_filled_their_minute(self):
        """#6687: a position unread for a minute ends the run, so entries cannot take the room of a minute's brake reads."""
        client = self.client()
        while sum(weight for _, _, weight in self.sent) < 1650:
            client.get("/fapi/v1/premiumIndex", symbol=self.SYMBOLS[0])
        for _ in range(4):
            client.wait_room(self.SYMBOLS, wallet=True)
            client.wallet()
        self.assertEqual(self.now, 0)
        client.get("/fapi/v1/premiumIndex", symbol=self.SYMBOLS[0])
        self.assertGreaterEqual(self.now, 60)

    def test_too_little_left_of_the_ips_minute_is_told_until_that_minute_ends(self):
        """Another run's reads and Nautilus's are in Binance's count alone, which each signed read reports (#6758)."""
        for others, second, left in ((970, 0, 0), (990, 0, 60), (990, 30, 0), (1630, 58, 0), (1650, 58, 2)):
            with self.subTest(others=others, second=second):
                self.sent.clear()
                self.now, self.others, client = float(second), {0: others}, self.client()
                self.assertEqual(client.crowded(), 0)  # nothing reported yet
                client.wallet()
                asked = len(self.sent)
                self.assertEqual(client.crowded(), left)
                self.now += 1  # the checks since the report still count
                self.assertEqual(client.crowded(), left and left - 1)
                with patch.object(client, "opener", SimpleNamespace(open=lambda *_, **__: Answer({"serverTime": int(self.now * 1000)}))):
                    client.server_time()  # an answer without the weight says nothing
                self.assertEqual(client.crowded(), left and left - 1)
                self.now = 61.0
                self.assertEqual(client.crowded(), 0)  # another minute
                self.assertEqual(len(self.sent), asked)  # it asks nothing

    def test_a_run_that_sees_itself_alone_keeps_its_own_pace_and_one_that_does_not_takes_care(self):
        """Another run's idle checks are in Binance's count before the two ever enter at one close (#6758)."""
        def checks(second, runs):  # Nautilus's: 80 every 18 seconds, 5 every 20
            return runs * (80 * (second // 18 + 1) + 5 * (second // 20 + 1))
        def idle(client, minute, runs, seconds=(8, 23, 38, 53)):  # the drawdown brake's reads
            for second in seconds:
                self.now, self.others = 60.0 * minute + second, {minute: checks(second, runs) + 6 * (runs - 1) * (second // 15 + 1)}
                client.wallet()
        for runs, alone in ((1, True), (2, False), (3, False)):
            with self.subTest(runs=runs):
                rest_pace.clear()
                self.sent.clear()
                client = self.client()
                idle(client, 0, runs, (8, 23, 38))
                self.assertFalse(client.alone)  # not known yet
                idle(client, 0, runs, (53,))
                self.assertEqual(client.alone, alone)
                self.now = 61.0
                for _ in range(10):
                    client.wallet(), client.clock(), client.snapshot(self.SYMBOLS)  # its own are not another's
                self.assertEqual((client.alone, client.crowded() > 0), (alone, not alone))
        idle(client := self.client(), 5, 1)
        self.assertTrue(client.alone)
        idle(client, 6, 2, (8, 23))  # another run comes: seen within the minute
        self.others[6] += 300  # its first reads
        client.wallet()
        self.assertFalse(client.alone)

    def test_what_binance_counts_beside_this_runs_reads_tells_whether_it_is_alone(self):
        for second, others, was, alone in ((10, 105, True, True), (10, 106, True, False), (50, 265, True, True), (50, 266, True, False),
                                           (55, 345, True, True), (55, 346, True, False), (41, 0, False, False), (42, 0, False, True),
                                           (55, 300, False, True), (55, 301, False, False)):
            with self.subTest(second=second, others=others, was=was):
                rest_pace.clear()
                client = self.client()
                client.resets, client.alone, self.now = 120.0, was, 59.0
                rest_pace.sent(BinanceReadOnly.ORIGIN + "/fapi/v1/openOrders")  # its own of the minute before, not of this one
                self.now = 60.0 + second
                client.heard(others)
                self.assertEqual(client.alone, alone)

    def test_a_starts_commissions_leave_the_ips_minute_its_room(self):
        self.others, client = {0: 2000}, self.client()
        client.snapshot(self.SYMBOLS, fees=True)
        self.assertEqual([at >= 60 for at, path, _ in self.sent if path == "/fapi/v1/commissionRate"][:3], [False, True, True])

    def test_a_start_alone_on_its_ip_finds_that_out_and_one_beside_an_idle_run_does_not(self):
        """Its own Nautilus is not up yet: an idle run's 160 by second 42 are another's, though a running run would take them for its own (#7148)."""
        self.SYMBOLS = [f"C{number}USDT" for number in range(513)]
        for others, alone in ((0, True), (160, False)):
            with self.subTest(others=others):
                rest_pace.clear()
                self.sent.clear()
                self.now, self.others, client = 0.0, dict.fromkeys(range(20), others), self.client()
                client.snapshot(self.SYMBOLS, fees=True)
                self.assertEqual(client.alone, alone)
                if alone:  # its own pace's 1,650 a minute; the room for another run made it 9 minutes
                    self.assertLess(self.now, 7.2 * 60)

    def test_a_start_goes_on_in_the_next_minute_when_another_run_fills_the_one_it_asks_in(self):
        self.SYMBOLS = [f"C{number}USDT" for number in range(120)]
        client, met = self.client(), []
        answer = client.opener.open

        def full(request, timeout):
            if 20 <= self.now < 60:
                met.append(self.now)
                raise urllib.error.HTTPError(request.full_url, 429, "", {"Retry-After": str(int(60 - self.now))}, None)
            return answer(request, timeout)
        client.opener = SimpleNamespace(open=full)
        self.enterContext(patch.dict(binance_ban._ends, clear=True))
        self.enterContext(patch("engine.binance_ban.time", SimpleNamespace(monotonic=lambda: self.now)))
        client.snapshot(self.SYMBOLS, fees=True)
        self.assertEqual(len(met), 1)  # one request more, not three
        self.assertEqual(len(client.commission), 120)

    def test_the_account_of_a_start_with_any_number_of_contracts_is_read_together(self):
        """Its commissions fill minutes of the budget: a wait after `observed_ns` made the account too old to admit."""
        self.SYMBOLS = [f"C{number}USDT" for number in range(513)]
        for count in (80, 83, 85, 86, 111, 170, 253, 513):
            with self.subTest(count):
                rest_pace.clear()
                self.sent.clear()
                self.client().snapshot(self.SYMBOLS[:count], fees=True)
                self.assertEqual(len({at for at, path, _ in self.sent if path not in (
                    "/fapi/v1/commissionRate", BinanceReadOnly.TIME)}), 1)

    def test_a_process_reads_each_commission_once_before_its_starts_account_and_records_it_again(self):
        client = self.client()
        snapshot = client.snapshot(self.SYMBOLS, fees=True)  # the start's read: no warm-up yet, no 30 s on its rates
        self.assertEqual(snapshot["symbols"]["C99USDT"]["commission"]["takerCommissionRate"], "0.0005")
        paths = [path for _, path, _ in self.sent]
        self.assertEqual(paths.count("/fapi/v1/commissionRate"), len(self.SYMBOLS))
        # every rate before the account read whose time the 30 s count from (observed_ns)
        self.assertLess(max(i for i, path in enumerate(paths) if path == "/fapi/v1/commissionRate"),
                        paths.index("/fapi/v2/account"))
        self.now += 60
        self.warm_up()
        first = len(self.sent)
        connected = self.observe(client, self.SYMBOLS, fees=True)  # the connected start's, beside a whole warm-up
        self.assertEqual(connected["symbols"]["C0USDT"]["commission"], snapshot["symbols"]["C0USDT"]["commission"])
        self.assertEqual(sum(weight for _, _, weight in self.sent[first:]), 117)


class ReadRetryTest(unittest.TestCase):
    """A read that fails for a passing reason is sent again a bounded number of times, after Binance's Retry-After
    on a 429; a ban (418), a Retry-After over the limit, or an answer that will not change is refused at once."""

    def setUp(self):
        ends = patch.dict(binance_ban._ends, clear=True)
        ends.start()
        self.addCleanup(ends.stop)
        rest_pace.clear()  # what earlier tests of the process read
        self.addCleanup(rest_pace.clear)

    def read(self, *answers):
        client = BinanceReadOnly(Credentials("test-key", "test-secret"))
        sent = []

        def respond(request, timeout):
            sent.append(request.full_url)
            answer = answers[len(sent) - 1]
            if isinstance(answer, int):
                headers = {"Retry-After": str(answer // 1000)} if answer >= 1000 else {}
                raise urllib.error.HTTPError(request.full_url, answer % 1000, "x", headers, io.BytesIO(b""))
            if isinstance(answer, Exception):
                raise answer
            return Answer(answer)

        client.opener = SimpleNamespace(open=respond)
        with patch("engine.live_venue.time.sleep") as sleep:
            try:
                return client.get("/fapi/v1/exchangeInfo"), len(sent), [round(call.args[0]) for call in sleep.call_args_list]
            except Refusal as exc:
                return exc.code, len(sent), [round(call.args[0]) for call in sleep.call_args_list]

    def test_a_passing_failure_is_read_again_a_bounded_number_of_times_and_a_client_error_is_not(self):
        found, unavailable = {"symbols": []}, "LIVE_ACCOUNT_UNAVAILABLE"
        for answers, expected in (((2429,), (found, 2, [2])),  # after its Retry-After
                                  ((429,), (found, 2, [1])),
                                  ((ConnectionResetError(),), (found, 2, [1])),
                                  ((503, 503, 503), (unavailable, 3, [1, 2])),
                                  ((400,), (unavailable, 1, []))):
            with self.subTest(answers=answers), patch.dict(binance_ban._ends, clear=True):
                self.assertEqual(self.read(*answers, found), expected)

    def test_a_read_begun_inside_a_short_429_waits_it_out(self):
        binance_ban.record(BinanceReadOnly.ORIGIN, 429, "2")  # another thread's read met it
        self.assertEqual(self.read({"symbols": []}), ({"symbols": []}, 1, [2]))

    def test_a_cut_public_answer_is_a_failed_connection_to_its_callers(self):
        """IncompleteRead is no OSError: it went past the callers that catch one and out of a source's callback (#6910)."""
        answer = MagicMock()
        answer.__enter__.return_value.read.side_effect = http.client.IncompleteRead(b"[{", 500)
        with patch("engine.klines._opener") as opener, patch.dict(binance_ban._ends, clear=True):
            opener.return_value.open.return_value = answer
            self.assertRaisesRegex(urllib.error.URLError, "IncompleteRead", klines.get_json, BinanceReadOnly.ORIGIN + "/fapi/v1/time", None)

    def test_no_read_is_sent_before_the_end_a_ban_gave(self):
        """#3995: Binance lengthens a ban for an IP that keeps sending; the public reads of the host wait too."""
        for answer in (60418, 418, 30429):  # a ban; a ban without Retry-After; a Retry-After over the limit
            with self.subTest(answer=answer), patch.dict(binance_ban._ends, clear=True), patch.dict(binance_ban._bans, clear=True):
                self.assertEqual(self.read(answer), ("LIVE_ACCOUNT_UNAVAILABLE", 1, []))
                self.assertEqual(binance_ban.left(BinanceReadOnly.ORIGIN, banned=True) > 0, answer % 1000 == 418)
                self.assertEqual(self.read({"symbols": []}), ("LIVE_ACCOUNT_UNAVAILABLE", 0, []))
                with patch("engine.klines._opener") as opener:
                    self.assertRaises(urllib.error.URLError, klines.get_json, BinanceReadOnly.ORIGIN + "/fapi/v1/time",
                                      None)
                opener.assert_not_called()
                seconds = answer // 1000 or binance_ban.UNSTATED_SECONDS[418]
                with patch("engine.binance_ban.time.monotonic", return_value=time.monotonic() + seconds):
                    self.assertEqual(self.read({"symbols": []}), ({"symbols": []}, 1, []))
