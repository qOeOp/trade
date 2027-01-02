"""External strategy identity, the runner's four inputs and the native configuration bridge."""

import ast
import hashlib
import importlib
import inspect
import json
import re
import tempfile
import textwrap
import unittest
from pathlib import Path

from nautilus_trader.backtest import BacktestEngine, BacktestEngineConfig
from nautilus_trader.common import LoggerConfig, LogLevel
from nautilus_trader.config import ImportableStrategyConfig
from nautilus_trader.model import InstrumentId
from nautilus_trader.trading import Strategy

import dataclasses

from engine import strategy as strategy_runtime
from engine.config import Refusal
from engine.load import RUNTIME_CONTRACT, load_strategy, strategy_metadata
from engine.source_check import _runner_name, source_findings
from engine import run
from engine.strategy import STRATEGIES
from engine.run import StrategyInputs, effective_configuration, execution_metadata, parse_configuration
from tests.helpers import refused
from datetime import UTC


def importable(loaded) -> str:
    """The node's path to the runner class around a loaded source."""
    return f"engine.run:{run._runner_class(loaded).__name__}"


SOURCE = '''from dataclasses import dataclass
from nautilus_trader.trading import Strategy

@dataclass
class NativeValue:
    value: int

class ProbeStrategy(Strategy):
    def replay_diagnostics(self):
        return {'signals': 1}

    def replay_integrity_findings(self, orders_denied_or_rejected=False):
        return ['native order failure'] if orders_denied_or_rejected else []

    def __init__(self, instrument_id, bar_type, **kwargs):
        super().__init__()
        self.received = (instrument_id, bar_type, None, kwargs)
'''


class StrategyLoaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "strategy.py"
        self.source.write_text(SOURCE)
        self.digest = hashlib.sha256(self.source.read_bytes()).hexdigest()

    def load(self, **kwargs):
        return load_strategy(
            kwargs.get("path", self.source), kwargs.get("entry_class", "ProbeStrategy"),
            kwargs.get("digest", self.digest),
        )

    def test_verified_source_and_native_module(self):
        loaded = self.load()
        self.assertTrue(issubclass(loaded.strategy_class, Strategy))
        self.assertIs(
            importlib.import_module(loaded.strategy_class.__module__).ProbeStrategy,
            loaded.strategy_class,
        )
        self.assertEqual(strategy_metadata(loaded), {"source_sha256": loaded.content_hash,
                                                     "strategy_entry_class": "ProbeStrategy"})

    def test_hash_rejection_happens_before_source_execution(self):
        marker = self.root / "executed"
        self.source.write_text(f"from pathlib import Path\nPath({str(marker)!r}).touch()\n")
        with self.assertRaisesRegex(Refusal, "^CONTENT_HASH_MISMATCH: .*SHA-256 differs"):
            self.load()
        self.assertFalse(marker.exists())

    def test_reject_invalid_digest_and_entry_class(self):
        for digest in ("0" * 63, "A" * 64, "../source", None):
            with self.subTest(digest=digest), self.assertRaisesRegex(Refusal, "^CONTENT_HASH_INVALID: "):
                self.load(digest=digest)
        with self.assertRaisesRegex(Refusal, "^ENTRY_CLASS_INVALID: .*one Python class"):
            self.load(entry_class="module.Class")

    def test_reject_source_symlink_and_directory(self):
        alias = self.root / "alias.py"
        alias.symlink_to(self.source)
        for path in (alias, self.root):
            with self.subTest(path=path), self.assertRaisesRegex(Refusal, "^SOURCE_UNREADABLE: .*regular file"):
                self.load(path=path)

    def test_entry_class_must_be_native_and_defined_in_source(self):
        for source in (
            "class ProbeStrategy: pass\n",
            "from nautilus_trader.trading import Strategy as ProbeStrategy\n",
        ):
            self.source.write_text(source)
            digest = hashlib.sha256(self.source.read_bytes()).hexdigest()
            with self.subTest(source=source), self.assertRaisesRegex(Refusal, "^ENTRY_CLASS_INVALID: .*native Strategy"):
                self.load(digest=digest)
        self.source.write_text("raise KeyError('boom')\n")
        with self.assertRaisesRegex(Refusal, "^SOURCE_EXECUTION_FAILED: KeyError"):
            self.load(digest=hashlib.sha256(self.source.read_bytes()).hexdigest())

    def test_source_reach_is_refused_before_execution(self):
        marker = self.root / "executed"
        touch = f"from pathlib import Path\nPath({str(marker)!r}).touch()\n"
        for reach, found in (
            ("import engine.run as runner\nrunner.fee_model = None\n", "import engine.run"),
            ("from nautilus_trader.persistence import ParquetDataCatalog\n", "from nautilus_trader.persistence"),
            ("import nautilus_trader\n", "import nautilus_trader"),
            ("from .helper import x\n", "from .helper import"),
            ("data = open('/inputs/market/x').read()\n", "name open"),
            ("f = getattr(object, 'x')\n", "name getattr"),
            ("subclasses = object.__subclasses__()\n", "attribute __subclasses__"),
            ("def g():\n    yield\nfound = g().gi_frame.f_back\n", "attribute gi_frame"),
            ("from nautilus_trader.trading import Strategy\nStrategy.on_bar = None\n", "assignment to Strategy.on_bar"),
            ("class P:\n    def f(self):\n        type(self).g = None\n", "assignment to type(self).g"),
            ("from typing import sys\n", "from typing import"),
            ("from statistics import sys\n", "from statistics import sys (module sys)"),
            ("import statistics\nfound = statistics.sys.modules\n", "attribute statistics.sys (module sys)"),
            ("import calendar\nalias = calendar\n", "module calendar used other than by attribute"),
            ("import nautilus_trader.model\nc = nautilus_trader.persistence\n",
             "attribute nautilus_trader.persistence (module nautilus_trader.persistence)"),
            ("from decimal import getcontext\n", "from decimal import getcontext"),
            # It runs the text of annotations: get_annotations(x, eval_str=True), customdataclass.
            ("from nautilus_trader.model.custom import customdataclass\n", "from nautilus_trader.model.custom import"),
            ("import nautilus_trader.model.custom as custom\n", "import nautilus_trader.model.custom"),
            ("from nautilus_trader.model import custom\n", "(module nautilus_trader.model.custom)"),
            ("import nautilus_trader.model as model\nfound = model.custom.get_annotations\n",
             "attribute model.custom (module nautilus_trader.model.custom)"),
            ("match x:\n    case object(__globals__=g): pass\n", "attribute __globals__"),
            ("from nautilus_trader.trading import Strategy\nfor Strategy.a in []: pass\n",
             "assignment to Strategy.a"),
            ("class P:\n    def f(self):\n        cls = type(self)\n", "type(...) kept"),
            ("class P:\n    def f(self):\n        self.on_bar = None\n", "assignment to self.on_bar"),
            ("class P:\n    def f(self):\n        self.clock._clock.set_timer()\n", "private attribute self.clock._clock"),
            ("class P:\n    def f(self):\n        self._live.cancel_entries('source')\n", "name _live: the runner"),
            ("class P:\n    def _runner_foreign(self, ids):\n        return []\n", "name _runner_foreign: the runner"),
        ):
            self.source.write_text(touch + reach)
            digest = hashlib.sha256(self.source.read_bytes()).hexdigest()
            with self.subTest(reach=reach), self.assertRaisesRegex(Refusal, f"^SOURCE_REACH: .*{re.escape(found)}"):
                self.load(digest=digest)
        self.assertFalse(marker.exists())
        for honest in ("class P:\n    def f(self, a, b):\n        self.on_cooldown = isinstance(a, type(b))\n"
                       "        self._last = f'{type(a)}'\n",
                       "from decimal import localcontext\nwith localcontext() as context:\n    context.prec = 50\n"):
            with self.subTest(honest=honest):
                self.assertEqual(source_findings(honest.encode()), [])
        # Each name the runner keeps on the source's instance is native or begins with one of RUNNER_WORDS.
        from engine import feed, history, live_source, order_rules, paper_source, paper_terms, unsent, warmup_venue
        for cls in (strategy_runtime.Subscriptions, order_rules.OrderRules, history.Warming, warmup_venue.Warming,
                    feed.Feed, unsent.Waiting, paper_terms.Waiting, paper_source._PaperConfigured, live_source._LiveConfigured,
                    run._Configured):
            tree = ast.parse(textwrap.dedent(inspect.getsource(cls)))
            names = {*vars(cls), *(node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)
                                   and isinstance(node.value, ast.Name) and node.value.id == "self")}
            with self.subTest(runner=cls.__qualname__):
                self.assertEqual([name for name in names if not name.startswith("__")
                                  and not (_runner_name(name) if name.startswith("_") else hasattr(Strategy, name))], [])
        # So does each it keeps there from outside those classes: by text (`source.__dict__`, a class's namespace) or by assignment.
        others = {"_strategy_",  # a source's module
                  "_unsubscribed"}  # the Binance client's
        for path in sorted(Path(run.__file__).parent.glob("*.py")):
            found = {node.value if isinstance(node, ast.Constant) else node.attr for node in ast.walk(ast.parse(path.read_text()))
                     if isinstance(node, ast.Constant) and isinstance(node.value, str)
                     or isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
                     and not (isinstance(node.value, ast.Name) and node.value.id == "self")}
            with self.subTest(module=path.name):
                self.assertEqual([name for name in found - others if re.fullmatch(r"_[a-z]\w*", name) and not _runner_name(name)], [])

    def test_a_cache_write_fails_the_callback_that_made_it(self):
        self.source.write_text(SOURCE + "\n    def on_start(self):\n        self.cache.instruments()\n"
                                        "        self.cache.purge_closed_orders(0)\n")
        loaded = self.load(digest=hashlib.sha256(self.source.read_bytes()).hexdigest())
        strategy_runtime.clear_failures()
        self.addCleanup(strategy_runtime.clear_failures)
        STRATEGIES.clear()
        engine = BacktestEngine(BacktestEngineConfig(
            logging=LoggerConfig(stdout_level=LogLevel.OFF, print_config=False),
        ))
        self.addCleanup(engine.dispose)
        config = {"instrument_id": "BTCUSDT-PERP.BINANCE", "trade_start_ns": 0, "strategy_id": "R1-BTC",
                  "universe_membership": []}
        engine.add_strategy_from_config(ImportableStrategyConfig(
            strategy_path=importable(loaded), config_path="engine.run:StrategyInputs", config=config))
        with self.assertRaisesRegex(RuntimeError, "CACHE_WRITE"):
            engine.run(1)  # after T: the warm-up starts at once
        self.assertEqual([(item["stage"], item["code"]) for item in strategy_runtime.FAILURES], [("on_start", "CACHE_WRITE")])

    def universe(self) -> Path:
        path = self.root / "membership.json"
        path.write_text('{"membership": {"BTCUSDT": [[0, 1]]}}')
        return path

    def configuration(self, extra=None):
        argv = [
            "--market-root", "/inputs/market", "--market-day", "c" * 32, "--universe", str(self.universe()),
            "--symbols", "BTCUSDT", "ETHUSDT",
            "--start", "2025-10-07T00:00:00Z", "--end", "2026-10-07T08:30:00Z",
            "--output", "/reports", "--strategy-file", str(self.source),
            "--strategy-class", "ProbeStrategy", "--strategy-sha256", self.digest,
        ]
        return parse_configuration(argv + (extra or []))

    def test_starting_balance_enters_the_account_as_canonical_text(self):
        default = effective_configuration(self.configuration())
        small = effective_configuration(self.configuration(["--starting-balance", "100.50"]))
        self.assertEqual(small.values["account"]["starting_balance_usdt"], "100.5")
        self.assertEqual({**small.values["account"], "starting_balance_usdt": "100000"}, default.values["account"])
        self.assertNotEqual(small.digest, default.digest)
        self.assertEqual(effective_configuration(self.configuration(["--starting-balance", "1e5"])).digest,
                         default.digest)
        for text in ("0", "-1", "abc", "NaN", "Infinity"):
            with self.subTest(text=text):
                caught = refused(self.configuration, ["--starting-balance", text], error=Refusal)
            self.assertEqual(caught.code, "STARTING_BALANCE_NOT_POSITIVE")

    def test_leverage_enters_the_account_and_only_binances_range_is_taken(self):
        default = effective_configuration(self.configuration())
        self.assertEqual((default.values["account"]["default_leverage"], default.values["account"]["initial_margin_rate"],
                          default.values["account"]["maintenance_margin_rate"]), ("3", "1", "1"))
        ten = effective_configuration(self.configuration(["--leverage", "10"]))
        self.assertEqual({**ten.values["account"], "default_leverage": "3"}, default.values["account"])
        self.assertNotEqual(ten.digest, default.digest)
        for text in ("0", "126", "03", "2.5", "-1", "x"):
            with self.subTest(text=text):
                caught = refused(self.configuration, ["--leverage", text], error=Refusal)
            self.assertEqual(caught.code, "LEVERAGE_INVALID")

    def test_execution_binding_checks_resolved_defaults_and_complete_config(self):
        args = self.configuration()
        resolved = effective_configuration(args)
        effective = resolved.values
        self.assertEqual(effective["trade_start"], args.window.start)
        self.assertEqual(set(effective), {"runtime_contract", "execution_bar_minutes", "market_root", "market_day",
                                          "universe_path", "universe_sha256", "symbols", "start", "end",
                                          "trade_start", "account"})
        self.assertEqual((effective["execution_bar_minutes"], effective["universe_sha256"]),
                         (1, hashlib.sha256(self.universe().read_bytes()).hexdigest()))
        self.assertEqual(effective["account"]["starting_balance_usdt"], "100000")
        # Host locations are not part of the digest; the universe file's bytes are.
        moved = dataclasses.replace(args, market_root=Path("/elsewhere"), universe_path=self.universe().rename(
            self.root / "moved.json"))
        self.assertEqual(effective_configuration(moved).digest, resolved.digest)
        (self.root / "moved.json").write_text('{"membership": {}}')
        self.assertNotEqual(effective_configuration(moved).digest, resolved.digest)
        missing = dataclasses.replace(args, universe_path=self.root / "absent.json")
        self.assertEqual(refused(effective_configuration, missing, error=Refusal).code, "SOURCE_UNREADABLE")
        self.universe()
        identity = {
            "image_ref": "example/runtime@sha256:" + "a" * 64,
            "image_digest": "sha256:" + "a" * 64,
            "platform": "linux/arm64", "runtime_contract": RUNTIME_CONTRACT,
        }
        digest = hashlib.sha256(json.dumps(
            {key: value for key, value in effective.items() if key not in ("market_root", "universe_path")},
            sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
        ).encode()).hexdigest()
        self.assertEqual(digest, resolved.digest)
        execution = self.root / "execution.json"
        binding = {
            "runtime_identity": identity, "effective_config": effective,
            "effective_config_sha256": digest,
        }
        execution.write_text(json.dumps(binding))
        args = dataclasses.replace(args, execution_binding=execution)
        self.assertEqual(execution_metadata(args), {
            "runtime_identity": identity, "effective_config_sha256": digest,
        })
        # A valid hash of another experiment must still be rejected.
        changed = {**effective, "coins": ["BTC"]}
        changed_digest = hashlib.sha256(json.dumps(
            changed, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
            allow_nan=False,
        ).encode()).hexdigest()
        execution.write_text(json.dumps({
            **binding, "effective_config": changed, "effective_config_sha256": changed_digest,
        }))
        with self.assertRaisesRegex(Refusal, "EXECUTION_BINDING_MISMATCH: .*resolved runner"):
            execution_metadata(args)
        execution.write_text(json.dumps({
            **binding, "runtime_identity": {**identity, "runtime_contract": "other"},
        }))
        with self.assertRaisesRegex(Refusal, "EXECUTION_BINDING_MISMATCH: .*runtime contract"):
            execution_metadata(args)

    def test_missing_hooks_or_invalid_warmup_declaration_are_refused_before_inputs_load(self):
        for body, message in (("    def replay_diagnostics(self):\n        return {}\n", "^HOOK_MISSING: .*replay_integrity_findings"),
                              ("    WARMUP = 'yes'\n    def replay_diagnostics(self):\n        return {}\n"
                               "    def replay_integrity_findings(self, failed=False):\n        return []\n", "^WARMUP_INVALID: WARMUP is 'yes'"),
                              ("    WARMUP = {'1-WEEK': 1}\n    def replay_diagnostics(self):\n        return {}\n"
                               "    def replay_integrity_findings(self, failed=False):\n        return []\n", "^WARMUP_INVALID")):
            self.source.write_text("from nautilus_trader.trading import Strategy\nclass ProbeStrategy(Strategy):\n" + body)
            digest = hashlib.sha256(self.source.read_bytes()).hexdigest()
            with self.subTest(message=message), self.assertRaisesRegex(Refusal, message):
                self.load(digest=digest)

    def test_a_source_without_a_stop_loss_or_with_on_stop_is_refused(self):
        for changed, code in (
                (SOURCE.replace("class ProbeStrategy(Strategy):\n", "class ProbeStrategy(Strategy):\n    USES_STOP_LOSS = True\n"),
                 None),
                (SOURCE.replace("class ProbeStrategy(Strategy):\n", "class ProbeStrategy(Strategy):\n    USES_STOP_LOSS = False\n"),
                 "STOP_LOSS_REQUIRED"),
                (SOURCE.replace("class ProbeStrategy(Strategy):\n", "class ProbeStrategy(Strategy):\n    USES_STOP_LOSS = 1\n"),
                 "STOP_LOSS_REQUIRED"),
                (SOURCE.replace("class ProbeStrategy(Strategy):\n",
                                "class ProbeStrategy(Strategy):\n    def on_stop(self):\n        pass\n"), "ON_STOP_DEFINED"),
                (SOURCE.replace("class ProbeStrategy(Strategy):\n", "class Base(Strategy):\n    def on_stop(self):\n"
                                "        pass\nclass ProbeStrategy(Base):\n"), "ON_STOP_DEFINED")):
            with self.subTest(code=code, changed=changed):
                self.source.write_text(changed)
                digest = hashlib.sha256(changed.encode()).hexdigest()
                if code is None:
                    self.load(digest=digest)
                    continue
                self.assertEqual(refused(self.load, digest=digest, error=Refusal).code, code)

    def test_a_name_nothing_answers_to_is_refused_unless_the_source_reads_it(self):
        """#6911: such a source ran to its end on less than its author wrote."""
        head = "class ProbeStrategy(Strategy):\n"
        callback = "    def on_order_fill(self, event):\n        pass\n"
        for changed, code in (
                (SOURCE.replace(head, head + callback), "CALLBACK_UNKNOWN: .*on_order_filled"),
                (SOURCE.replace(head, "class Base(Strategy):\n" + callback + "class ProbeStrategy(Base):\n"), "CALLBACK_UNKNOWN"),
                (SOURCE.replace(head, head + callback + "    def on_order_filled(self, event):\n        self.on_order_fill(event)\n"), None),
                (SOURCE.replace(head, "class Feed:\n" + callback + head), None),
                (SOURCE.replace(head, head + "    WARM_UP = {'1-DAY': 200}\n"), "DECLARATION_UNKNOWN: WARM_UP .*declare WARMUP"),
                (SOURCE.replace(head, head + "    METRIC = '1-HOUR'\n"), "DECLARATION_UNKNOWN: METRIC .*declare METRICS"),
                (SOURCE.replace(head, "WARMUP = {'1-DAY': 200}\n" + head), "DECLARATION_UNKNOWN"),
                (SOURCE.replace(head, "WARMUP = {'1-DAY': 200}\n" + head + "    WARMUP = WARMUP\n"), None),
                (SOURCE.replace(head, head + "    WARMUPS = 3\n    def on_start(self):\n        self.left = self.WARMUPS\n"), None),
                (SOURCE.replace(head, head + "    def on_start(self):\n        self.WARMUP = {'1-DAY': 200}\n"), "DECLARATION_UNKNOWN: WARMUP"),
                (SOURCE.replace(head, head + "    WARM = {}\n    warmed_up = False\n    metrics = None\n"), None),
                (SOURCE + "\nProbeStrategy.WARMUP = {'1-MINUTE': 5}\n", None),
                (SOURCE.replace(head, head + "    metric = 0\n    def on_start(self):\n        self.metric += 1\n"), None)):
            with self.subTest(changed=changed):
                self.assertNotEqual(changed, SOURCE)
                self.source.write_text(changed)
                digest = hashlib.sha256(changed.encode()).hexdigest()
                if code is None:
                    self.load(digest=digest)
                else:
                    with self.assertRaisesRegex(Refusal, code):
                        self.load(digest=digest)

    def test_super_or_a_strategy_class_reaching_an_order_command_is_refused(self):
        """The runner's order rules, Paper and Live sit before the source: an order command reached through super()
        or a strategy class resolves past them to the native Strategy and reaches the venue unchecked (#3793)."""
        for body, code in (("        self.submit_order(order)\n", None),
                           ("        send(self, order)\n", None),  # the helper gets the composed instance
                           ("        return order.market_exit or isinstance(self, (Strategy, ProbeStrategy))\n", None),
                           ("        super(ProbeStrategy, self).on_start()\n", None),
                           ("        return Strategy.on_start(self)\n", None),
                           ("        super().submit_order(order)\n", "ORDER_RULE"),
                           ("        Strategy.submit_order(self, order)\n", "ORDER_RULE"),
                           ("        ProbeStrategy.cancel_order(self, order)\n", "ORDER_RULE"),
                           ("        trading.Strategy.modify_order(self, order)\n", "ORDER_RULE"),
                           ("        super(ProbeStrategy, self).close_position(order)\n", "ORDER_RULE"),
                           ("        self = super()\n        self.submit_order(order)\n", "ORDER_RULE"),
                           ("        send(super(), order)\n", "ORDER_RULE"),
                           ("        (lambda self: self.market_exit)(super())()\n", "ORDER_RULE"),
                           ("        match super():\n            case object(submit_order=sent):\n"
                            "                sent(order)\n", "ORDER_RULE"),
                           ("        native = Strategy\n        native.submit_order(self, order)\n", "ORDER_RULE"),
                           ("        found = super\n        found().submit_order(order)\n", "ORDER_RULE"),
                           ("        (native := Strategy).submit_order(self, order)\n", "ORDER_RULE"),
                           ("        held = (Strategy,)\n        held[0].submit_order(self, order)\n", "ORDER_RULE"),
                           ("        self.held = Strategy\n", "ORDER_RULE"),
                           ("        return isinstance(self, Strategy | int) and f'{ProbeStrategy}' != str(Strategy)\n",
                            None)):
            changed = (SOURCE.replace("from nautilus_trader.trading import Strategy\n",
                                      "import nautilus_trader.trading as trading\nfrom nautilus_trader.trading import Strategy\n")
                       + f"\n    def send(self, order):\n{body}\n\ndef send(strategy: Strategy, order) -> Strategy | None:\n"
                         "    strategy.submit_order(order)\n")
            with self.subTest(body=body):
                self.source.write_text(changed)
                digest = hashlib.sha256(changed.encode()).hexdigest()
                if code is None:
                    self.load(digest=digest)
                    continue
                self.assertEqual(refused(self.load, digest=digest, error=Refusal).code, code)

    def test_super_or_a_strategy_class_reaching_a_data_command_is_refused(self):
        """engine.strategy.Subscriptions, history.Warming and Paper sit before the source: a subscribe_*,
        unsubscribe_* or request_* reached through super() or a strategy class resolves past them to the native
        Strategy, so replay, Paper and Live could warm or stream differently with no breach recorded (#4500)."""
        for body, code in (("        self.subscribe_bars(order)\n", None),
                           ("        self.request_bars(order)\n", None),  # refused at run time, on the instance
                           ("        super().on_start()\n", None),
                           ("        return ProbeStrategy.request_window\n", None),  # its own name, not a command
                           ("        super().request_bars(order)\n", "SUBSCRIPTION_OUTSIDE_CONTRACT"),
                           ("        Strategy.request_bars(self, order)\n", "SUBSCRIPTION_OUTSIDE_CONTRACT"),
                           ("        ProbeStrategy.subscribe_quotes(self, order)\n", "SUBSCRIPTION_OUTSIDE_CONTRACT"),
                           ("        super().subscribe_bars(order)\n", "SUBSCRIPTION_OUTSIDE_CONTRACT"),
                           ("        super().publish_data(order, order)\n", "SUBSCRIPTION_OUTSIDE_CONTRACT"),
                           ("        super(ProbeStrategy, self).unsubscribe_bars(order)\n",
                            "SUBSCRIPTION_OUTSIDE_CONTRACT"),
                           ("        trading.Strategy.request_instrument(self, order)\n", "SUBSCRIPTION_OUTSIDE_CONTRACT"),
                           ("        super().submit_order(order)\n", "ORDER_RULE")):
            changed = (SOURCE.replace("from nautilus_trader.trading import Strategy\n",
                                      "import nautilus_trader.trading as trading\nfrom nautilus_trader.trading import Strategy\n")
                       + f"\n    request_window = 5\n\n    def send(self, order):\n{body}\n")
            with self.subTest(body=body):
                self.source.write_text(changed)
                digest = hashlib.sha256(changed.encode()).hexdigest()
                if code is None:
                    self.load(digest=digest)
                    continue
                self.assertEqual(refused(self.load, digest=digest, error=Refusal).code, code)

    def test_super_or_a_strategy_class_reaching_what_the_runner_wraps_is_refused(self):
        """The native cache can be written and the native clock has no guard (#7043)."""
        for body, code in (("        self.cache.reset()\n        return self.clock, self.order_factory\n", None),  # refused when it runs
                           ("        return ProbeStrategy.cached\n", None),
                           ("        super().cache.reset()\n", "SOURCE_REACH"),
                           ("        return super().clock\n", "SOURCE_REACH"),
                           ("        return super(ProbeStrategy, self).order_factory\n", "SOURCE_REACH"),
                           ("        Strategy.shutdown_system(self)\n", "SOURCE_REACH")):
            changed = SOURCE + f"\n    cached = 5\n\n    def send(self, order):\n{body}\n"
            with self.subTest(body=body):
                self.source.write_text(changed)
                digest = hashlib.sha256(changed.encode()).hexdigest()
                if code is None:
                    self.load(digest=digest)
                    continue
                self.assertEqual(refused(self.load, digest=digest, error=Refusal).code, code)

    def test_a_strategy_class_reached_as_a_value_is_refused(self):
        """A class object the source never names (a classmethod's cls, a nested or aliased base, a class hook) holds
        the native commands unbound as well; a helper class of its own keeps its own super() (#3793)."""
        head = "from nautilus_trader.trading import Strategy\n"
        hooks = "    def replay_diagnostics(self):\n        return {}\n    def replay_integrity_findings(self, failed=False):\n        return []\n"
        for text, code in (
                (head + "class Book:\n    def cancel_order(self, o):\n        return o\n"
                 "class Shadow(Book):\n    def cancel_order(self, o):\n        return super().cancel_order(o)\n"
                 "Native = Strategy\nclass ProbeStrategy(Native):\n" + hooks, None),
                (head + "class ProbeStrategy(Strategy):\n" + hooks + "    @classmethod\n    def native(cls):\n"
                 "        return cls\n", "ORDER_RULE"),
                (head + "class Holder:\n    class Base(Strategy):\n        pass\n"
                 "class ProbeStrategy(Holder.Base):\n" + hooks + "    def go(self, o):\n"
                 "        ProbeStrategy.submit_order(self, o)\n", "ORDER_RULE"),
                (head + "class Mixin:\n    def go(self, o):\n        super().submit_order(o)\n"
                 "class ProbeStrategy(Mixin, Strategy):\n" + hooks, "ORDER_RULE"),
                (head + "FOUND = []\nclass ProbeStrategy(Strategy):\n" + hooks
                 + "    def __init_subclass__(cls):\n        FOUND.append(cls)\n", "ORDER_RULE"),
                (head + "class Tool:\n    def __set_name__(self, owner, name):\n        self.owner = owner\n"
                 "class ProbeStrategy(Strategy):\n    tool = Tool()\n" + hooks, "ORDER_RULE"),
                (head + "from dataclasses import dataclass\n@dataclass\nclass Signal:\n    side: int\n"
                 "    @classmethod\n    def long(cls):\n        return cls(1)\n"
                 "class ProbeStrategy(Strategy):\n    LOOKBACK = 3\n" + hooks + "    @classmethod\n"
                 "    def lookback(cls):\n        return cls.LOOKBACK if cls is not Strategy else 0\n", None),
                (head + "class ProbeStrategy(Strategy):\n" + hooks + "    @classmethod\n    def native(cls, /):\n"
                 "        return cls\n", "ORDER_RULE"),
                (head + "def isinstance(value, kind):\n    return value\nclass ProbeStrategy(Strategy):\n" + hooks
                 + "    def go(self, o):\n        isinstance(Strategy, int).submit_order(self, o)\n", "ORDER_RULE"),
                (head + "class ProbeStrategy(Strategy):\n" + hooks + "    def go(self, catch):\n"
                 "        return Strategy == catch\n", "ORDER_RULE"),
                (head + "class Sender:\n    def go(self, o):\n        super().submit_order(o)\nHelper = Sender\n"
                 "class ProbeStrategy(Helper, Strategy):\n" + hooks, "ORDER_RULE"),
                (head + "class Sender:\n    def go(self, o):\n        super().submit_order(o)\nMIXINS = [Sender]\n"
                 "class ProbeStrategy(MIXINS[0], Strategy):\n" + hooks, "ORDER_RULE"),
                (head + "def native(kind):\n    return kind\nclass ProbeStrategy(Strategy):\n" + hooks
                 + "    found = classmethod(native)\n", "ORDER_RULE"),
                (head + "class Sender:\n    def go(self, o):\n        super().submit_order(o)\n"
                 "Helper = Sender if True else None\nclass ProbeStrategy(Helper, Strategy):\n" + hooks, "ORDER_RULE"),
                (head + "class Sender:\n    def go(self, o):\n        super().submit_order(o)\n"
                 "Helper: type = Sender\nclass ProbeStrategy(Helper, Strategy):\n" + hooks, "ORDER_RULE"),
                (head + "from enum import Enum\nclass Native(Enum):\n    BASE = Strategy\n"
                 "class ProbeStrategy(Strategy):\n" + hooks, "ORDER_RULE")):
            with self.subTest(text=text):
                self.source.write_text(text)
                digest = hashlib.sha256(text.encode()).hexdigest()
                if code is None:
                    self.load(digest=digest)
                    continue
                self.assertEqual(refused(self.load, digest=digest, error=Refusal).code, code)

    def test_the_execution_environment_is_a_runner_argument_in_the_effective_configuration(self):
        """--execution quotes needs both margin rates in (0, 1) with maintenance <= initial; bars takes none; the
        environment changes the effective configuration's account (so its digest and the comparability of runs),
        and a source declaring it is refused."""
        for extra, message in ((["--execution", "quotes"], "--initial-margin"),
                               (["--execution", "quotes", "--initial-margin", "0.02"], "--maintenance-margin"),
                               (["--execution", "quotes", "--initial-margin", "x", "--maintenance-margin", "0.01"], "--initial-margin"),
                               (["--execution", "quotes", "--initial-margin", "0.02", "--maintenance-margin", "1"], "--maintenance-margin"),
                               (["--execution", "quotes", "--initial-margin", "0.01", "--maintenance-margin", "0.02"], "must not exceed"),
                               (["--initial-margin", "0.02"], "bars takes no margin rates")):
            with self.subTest(extra=extra), self.assertRaisesRegex(Refusal, message) as caught:
                self.configuration(extra)
            self.assertEqual(caught.exception.code, "MARGIN_RATES_INVALID")
        with self.assertRaises(Refusal) as caught:
            self.configuration(["--execution", "depth"])
        self.assertEqual(caught.exception.code, "REPLAY_ARGUMENT_MISSING")  # argparse's invalid choice
        bars = effective_configuration(self.configuration())
        quotes = effective_configuration(self.configuration(["--execution", "quotes", "--initial-margin", "0.02",
                                                             "--maintenance-margin", "0.010"]))
        self.assertEqual((bars.values["account"]["execution"], bars.values["account"]["bar_execution"],
                          bars.values["account"]["liquidation_enabled"], bars.values["account"]["initial_margin_rate"]),
                         ("bars", True, False, "1"))
        self.assertEqual({key: quotes.values["account"][key] for key in ("execution", "bar_execution", "liquidation_enabled",
                                                                          "margin_model", "initial_margin_rate",
                                                                          "maintenance_margin_rate")},
                         {"execution": "quotes", "bar_execution": False, "liquidation_enabled": True,
                          "margin_model": "StandardMarginModel", "initial_margin_rate": "0.02",
                          "maintenance_margin_rate": "0.010"})
        self.assertNotEqual(bars.digest, quotes.digest)
        head = "from nautilus_trader.trading import Strategy\nclass ProbeStrategy(Strategy):\n"
        hooks = ("    def replay_diagnostics(self):\n        return {}\n"
                 "    def replay_integrity_findings(self, failed=False):\n        return []\n")
        for body in ("    QUOTE_EXECUTION = True\n", "    MAINTENANCE_MARGIN_RATE = '0.01'\n"):
            self.source.write_text(head + body + hooks)
            with self.subTest(body=body), self.assertRaises(Refusal) as caught:
                self.load(digest=hashlib.sha256(self.source.read_bytes()).hexdigest())
            self.assertEqual(caught.exception.code, "ENVIRONMENT_DECLARED")
        self.source.write_text(SOURCE)

    def test_pinned_native_node_importable_bridge(self):
        loaded = self.load()
        path = importable(loaded)
        config = StrategyInputs(
            instrument_id="BTCUSDT-PERP.BINANCE", trade_start_ns=123, strategy_id="R1-BTC",
            universe_membership=[[100, 200]],
        )
        engine = BacktestEngine(BacktestEngineConfig(
            logging=LoggerConfig(stdout_level=LogLevel.ERROR, print_config=False),
        ))
        self.addCleanup(engine.dispose)
        STRATEGIES.clear()
        engine.add_strategy_from_config(
            ImportableStrategyConfig(
                strategy_path=path,
                config_path="engine.run:StrategyInputs",
                config=config.__dict__,
            ),
        )
        strategy = STRATEGIES[config.instrument_id]
        self.assertIsInstance(strategy, loaded.strategy_class)
        self.assertEqual(strategy.received[0], InstrumentId.from_str(config.instrument_id))
        self.assertEqual(str(strategy.received[1]), "BTCUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL")
        self.assertEqual(set(strategy.received[3]), {"trade_start_ns", "execution_bar_minutes", "strategy_id",
                                                     "universe_membership"})
        self.assertEqual(strategy.received[3]["execution_bar_minutes"], 1)
        self.assertEqual(tuple(strategy.received[3]["universe_membership"]), ((100, 200),))
        self.assertEqual(str(strategy.config.strategy_id), "R1-BTC")

    def test_a_raising_callback_or_constructor_leaves_a_structured_receipt(self):
        self.source.write_text(SOURCE + "\n    def on_start(self):\n        raise ValueError('boom')\n")
        loaded = self.load(digest=hashlib.sha256(self.source.read_bytes()).hexdigest())
        receipts = self.root / "runtime_failures.jsonl"
        strategy_runtime.FAILURES.clear()
        STRATEGIES.clear()
        self.addCleanup(setattr, strategy_runtime, "FAILURE_PATH", None)
        strategy_runtime.FAILURE_PATH = receipts
        engine = BacktestEngine(BacktestEngineConfig(
            logging=LoggerConfig(stdout_level=LogLevel.OFF, print_config=False),
        ))
        self.addCleanup(engine.dispose)
        config = {"instrument_id": "BTCUSDT-PERP.BINANCE", "trade_start_ns": 0, "strategy_id": "R1-BTC",
                  "universe_membership": []}
        engine.add_strategy_from_config(ImportableStrategyConfig(
            strategy_path=importable(loaded), config_path="engine.run:StrategyInputs", config=config))
        with self.assertRaisesRegex(RuntimeError, "boom"):
            engine.run(1)  # after T: the warm-up starts at once
        self.assertEqual(refused(run.configure_strategy, loaded,
                                 StrategyInputs(**{**config, "instrument_id": "not an instrument"}),
                                 error=Refusal).code, "STRATEGY_CONSTRUCTION_FAILED")
        written = [json.loads(line) for line in receipts.read_text().splitlines()]
        self.assertEqual(written, strategy_runtime.FAILURES)
        self.assertEqual([(item["stage"], item["exception_type"], item["instrument_id"], item["count"], item["code"])
                          for item in written],
                         [("on_start", "ValueError", "BTCUSDT-PERP.BINANCE", 1, None),
                          ("constructor", "ValueError", "unconstructed", 1, None)])

    def test_a_failure_repeated_on_every_bar_is_one_record_with_its_count(self):
        receipts = self.root / "runtime_failures.jsonl"
        strategy_runtime.clear_failures()
        self.addCleanup(strategy_runtime.clear_failures)
        self.addCleanup(setattr, strategy_runtime, "FAILURE_PATH", None)
        strategy_runtime.FAILURE_PATH = receipts
        for _ in range(10_087):
            try:
                {}["equity"]
            except KeyError as exc:
                strategy_runtime.execution_failure("on_bar", exc, None)
        written = [json.loads(line) for line in receipts.read_text().splitlines()]
        self.assertEqual(len(written), 1)
        self.assertEqual((written[0]["count"], written[0]["stage"], written[0]["exception_type"]),
                         (8192, "on_bar", "KeyError"), "a killed runner leaves at least half the count")
        self.assertIn("{}[\"equity\"]", written[0]["traceback"])
        strategy_runtime.write_failures()  # as main does when it ends
        self.assertEqual(json.loads(receipts.read_text())["count"], 10_087)
        for number in range(strategy_runtime.MAX_FAILURE_RECORDS + 50):  # messages that differ every time stay bounded
            strategy_runtime.execution_failure("on_bar", ValueError(f"quantity {number} below the increment"), None)
        strategy_runtime.write_failures()
        written = [json.loads(line) for line in receipts.read_text().splitlines()]
        self.assertEqual(len(written), strategy_runtime.MAX_FAILURE_RECORDS + 1)
        self.assertEqual((written[-1]["stage"], written[-1]["count"]), (strategy_runtime.OVERFLOW_STAGE, 51))
        self.assertEqual(sum(item["count"] for item in written), 10_087 + strategy_runtime.MAX_FAILURE_RECORDS + 50)

    def test_a_refusal_before_the_replay_is_a_receipt_with_its_stage_and_code(self):
        output = self.root / "reports"
        argv = ["--market-root", str(self.root / "market"), "--market-day", "c" * 32, "--symbols", "BTCUSDT",
                "--start", "2025-10-07T00:00:00Z", "--end", "2025-10-08T00:00:00Z", "--output", str(output),
                "--strategy-file", str(self.source), "--strategy-class", "ProbeStrategy"]
        self.addCleanup(strategy_runtime.clear_failures)
        self.addCleanup(setattr, strategy_runtime, "FAILURE_PATH", None)

        def receipts(*extra):
            caught = refused(run.main, argv + list(extra), error=Refusal)
            return caught, [json.loads(line) for line in
                                      (output / "runtime_failures.jsonl").read_text().splitlines()]

        refusal, written = receipts("--strategy-sha256", "0" * 64)
        self.assertEqual(refusal.code, "CONTENT_HASH_MISMATCH")
        self.assertEqual([(item["stage"], item["exception_type"], item["code"], item["count"]) for item in written],
                         [("load", "Refusal", "CONTENT_HASH_MISMATCH", 1)])
        binding = self.root / "execution.json"
        binding.write_text(json.dumps({"runtime_identity": {}, "effective_config": {}, "strategy_binding": {}}))
        refusal, written = receipts("--strategy-sha256", self.digest, "--execution-binding", str(binding))
        self.assertEqual((refusal.code, written[0]["stage"], written[0]["code"]),
                         ("EXECUTION_BINDING_MISMATCH", "execution_binding", "EXECUTION_BINDING_MISMATCH"))
        self.assertIn("missing effective_config_sha256; extra strategy_binding", written[0]["message"])

    def test_every_clock_api_that_takes_a_callback_is_guarded(self):
        # A Clock method the pinned Nautilus adds with a callback must join CLOCK_CALLBACK_APIS, or its callback's
        # failure leaves no receipt (set_timer_zoned did not, doctor 20261114-35).
        from nautilus_trader.common import Clock
        found = {}
        for name in dir(Clock):
            signature = getattr(getattr(Clock, name), "__text_signature__", None) or ""
            parameters = [part.split("=")[0].strip() for part in signature.strip("()").split(",")]
            if "callback" in parameters:
                found[name] = parameters.index("callback") - parameters.index("$self") - 1
        self.assertEqual(found, strategy_runtime.CLOCK_CALLBACK_APIS)

    def test_the_lists_kept_by_hand_hold_every_native_name_of_their_kind(self):
        """A name the pinned Nautilus adds must be put into its list, or here beside it, before the version moves (#6916, #4512)."""
        from nautilus_trader.common import Cache
        from nautilus_trader.trading import Strategy
        from engine import source_check

        def native(holder, words: str) -> set[str]:
            return {name for name in dir(holder) if re.match(f"({words})(_|$)", name)}
        writes = native(Cache, "add|build|cache|check|clear|delete|dispose|drop|flush|insert|load|purge|remove|replace|reset|set|snapshot|sync|update")
        self.assertEqual({name for name in writes if not name.startswith("purge_")}, set(strategy_runtime.CACHE_WRITES))
        commands = native(Strategy, "amend|batch|cancel|close|flatten|market|modify|replace|send|submit")
        self.assertEqual(commands - source_check.FORBIDDEN_ORDER_APIS - {"cancel_gtd_expiry"}, source_check.ORDER_COMMANDS)
        data = {name for name in native(Strategy, "on") if not name.startswith(("on_order_", "on_position_", "on_historical_"))}
        unserved = {"on_book", "on_book_deltas", "on_book_depth", "on_instrument", "on_option_chain", "on_option_greeks", "on_signal"}
        own = {"on_degrade", "on_dispose", "on_fault", "on_load", "on_market_exit", "on_queue_state", "on_reset", "on_resume",
               "on_save", "on_socket_state", "on_start", "on_stop", "on_time_event"}
        self.assertEqual(data - unserved - own, set(strategy_runtime.DATA_CALLBACKS))

    def test_a_raising_clock_callback_leaves_a_receipt_though_the_engine_goes_on(self):
        from datetime import datetime
        from datetime import timedelta
        from nautilus_trader.model import (
            StrategyId,
        )
        from nautilus_trader.trading import StrategyConfig
        from tests.engine import test_fill_model as native

        class Timed(Strategy):
            def __init__(self):
                super().__init__(StrategyConfig(strategy_id=StrategyId("R1-AAA")))

            def on_start(self):
                self.subscribe_bars(native.BAR_TYPE)
                self.clock.set_timer("tick", timedelta(minutes=5), callback=self.tick)
                self.clock.set_time_alert_ns("alert", self.clock.timestamp_ns() + 60 * 10**9, self.alert)
                start = datetime.fromtimestamp(self.clock.timestamp_ns() / 10**9, tz=UTC)
                self.clock.set_timer_zoned("zoned", "PT5M", start, callback=self.zoned)
                self.clock.set_timer_zoned("placed", "PT5M", start, None, self.placed)

            def tick(self, event):
                raise ValueError("timer failed")

            def zoned(self, event):
                raise RuntimeError("zoned timer failed")

            def placed(self, event):
                raise LookupError("zoned timer failed")

            def alert(self, event):
                raise KeyError("alert failed")

        strategy_runtime.FAILURES.clear()
        guarded = type("GuardedTimed", (Timed,), strategy_runtime.guarded_callbacks(Timed))
        engine = self.enterContext(native.native_engine(guarded()))
        engine.add_data([item for ts in native.closes(12) for item in native.minute(ts)])
        engine.run()  # the engine logs and swallows a time event callback's exception
        stages = {(item["stage"], item["exception_type"], item["instrument_id"]) for item in strategy_runtime.FAILURES}
        self.assertEqual(stages, {("set_timer:tick", "ValueError", "unconstructed"),
                                  ("set_time_alert_ns:alert", "KeyError", "unconstructed"),
                                  ("set_timer_zoned:zoned", "RuntimeError", "unconstructed"),
                                  ("set_timer_zoned:placed", "LookupError", "unconstructed")})
