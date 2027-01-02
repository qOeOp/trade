"""Native Binance LiveNode assembly; replay and Sandbox keep their own builders."""
from __future__ import annotations
from nautilus_trader.adapters.binance import (
    BinanceEnvironment, BinanceExecutionClientConfig, BinanceExecutionClientFactory, BinanceInstrumentProviderConfig,
    BinanceProductType,
)
from nautilus_trader.common import Environment
from nautilus_trader.live import LiveExecutionEngineConfig, LiveRiskEngineConfig, SubmissionRecoveryPolicy
from nautilus_trader.model import AccountId, ExecAlgorithmId, OmsType
from nautilus_trader.trading import ExecutionAlgorithm, ExecutionAlgorithmConfig, Strategy
from engine import history, strategy as strategy_runtime, warmup_venue
from engine.live_errors import LiveRefusal as Refusal
from engine.live_venue import Credentials
from engine.live_lifecycle import Keeper, Observer
from engine.config import ACCOUNT_LOOKBACK_MINUTES, ACCOUNT_PURGE_MINUTES, MAX_ORDER_SUBMIT_RATE, instrument_id
from engine.live_records import strategy_ids
from engine.realtime import node_base
from engine.live_session import Session
from engine.live_source import live_source

ENTRY_GATE = ExecAlgorithmId("LIVE-GATE")
# Nautilus's check of all open orders and algo orders weighs 80 of the 2 400 Binance allows a minute, answered or not, and
# past 2 400 stops and closes are refused too (#6677). A failed read is sent again once, 20 seconds later (rc7: after 1, 2
# and 4 seconds), and no check starts while one runs: with a check every 18 seconds these checks send at most four in a
# minute, a rare one five, however they fail; at 16 seconds or less, or 19 or more, six (#6687). Without the one repeat a
# single failed read would end a start, one around held positions too.
OPEN_CHECK_SECONDS = 18.0
READ_RETRY_MS = 20_000
RECONCILIATION_SECONDS = 45  # Nautilus's limit (rc7: 30) of a start's reconciliation, and of a check: room for two such repeats
# The native adapter's environment of each Live environment (engine.live_venue.VENUES): DEMO is Binance Demo Trading.
NATIVE = {"live": BinanceEnvironment.LIVE, "demo": BinanceEnvironment.DEMO}


def build_node(session: Session, credentials: Credentials, cache_config, loaded=None,
               *, source_module: str = "engine.live"):
    manifest = session.manifest
    instrument_ids = [instrument_id(symbol) for symbol in manifest["symbols"]]
    proxy = manifest["config"].get("proxy_url")
    # A run warms its source up from its Catalog; a reconciliation constructs no source.
    binance = NATIVE[manifest["config"]["environment"]]
    builder = node_base("live", manifest["trader_id"], Environment.LIVE,
                        session.catalog() if session.mode == "run" else None, instrument_ids, proxy, binance,
                        refresh_secs=0)  # a start trades on the terms it loaded: after a reload engine.live_terms sees no change
    builder.with_cache_config(history.cache_config(loaded.warmup if loaded else (), flush_on_start=False))
    builder.with_cache_database_factory(cache_config)
    builder.with_load_state(False).with_save_state(False)
    builder.with_timeout_reconciliation(RECONCILIATION_SECONDS)
    builder.with_exec_engine_config(LiveExecutionEngineConfig(
        load_cache=True, reconciliation=True, reconciliation_instrument_ids=instrument_ids,
        filter_unclaimed_external_orders=True, open_check_interval_secs=OPEN_CHECK_SECONDS,
        # While a source trades, a position difference no trade explains stays one, for engine.live_connection to find:
        # rc7 would else invent a fill, which opens an opposite position in hedge mode (#6558). A start around positions
        # has no source, and without the invented fill rc7 refuses to start on such a difference.
        generate_missing_orders=session.mode != "run",
        # After a fill report position checks wait the threshold, in which a settlement is claimed
        # (engine.live_settlement); with the interval it is 35 seconds, as with rc7's 5 and a check every 30.
        position_check_interval_secs=20.0, position_check_threshold_ms=15_000,
        # Account states in memory only (rc7 never trims Redis); orders and positions stay whole for the reports.
        purge_account_events_interval_mins=ACCOUNT_PURGE_MINUTES,
        purge_account_events_lookback_mins=ACCOUNT_LOOKBACK_MINUTES,
        submission_recovery_policy=SubmissionRecoveryPolicy.RETAIN_UNRESOLVED))
    # The native per-order notional cap also blocks reductions. Each
    # entry is valued at the admission boundary; all remaining native risk stays on.
    builder.with_risk_engine_config(LiveRiskEngineConfig(max_order_submit_rate=MAX_ORDER_SUBMIT_RATE))
    builder.with_delay_post_stop_secs(5)
    builder.add_exec_client("BINANCE", BinanceExecutionClientFactory(), BinanceExecutionClientConfig(
        account_id=AccountId(manifest["account_id"]), product_type=BinanceProductType.USD_M,
        environment=binance, api_key=credentials.api_key, api_secret=credentials.api_secret,
        use_ws_trading=False, instrument_provider=BinanceInstrumentProviderConfig(load_all=False, load_ids=instrument_ids),
        instrument_refresh_interval_secs=0, proxy_url=proxy,
        oms_type=OmsType.HEDGING, use_position_ids=False, futures_leverages=None, futures_margin_types=None,
        max_retries=1, retry_delay_initial_ms=READ_RETRY_MS, retry_delay_max_ms=READ_RETRY_MS))
    node = builder.build()
    session.node = node

    def keep(symbols: list[str]) -> None:
        for symbol in symbols:
            config = strategy_runtime.source_config(strategy_ids(manifest)[symbol])
            session.keepers[symbol] = Strategy(config) if session.mode == "reconcile" else Keeper(session, config)
            node.add_strategy(session.keepers[symbol])

    try:
        # Observer is always registered first; reconnect never constructs a trading source.
        node.add_strategy(Observer(session))
        if session.mode == "run":
            if loaded is None:
                raise Refusal("LIVE_SOURCE_MISSING", "a fresh run needs the reviewed source")
            # A run stopped before it was built constructs no source: the Observer verifies the connected read and
            # ends it through the STOP path (engine.live_lifecycle), flat or not.
            if not session.observe_stop_intent():
                session.sources = live_source(loaded, session, source_module=source_module)
                # Ends the source's unsent entries natively: denied (engine.live_connection) or cancelled (engine.unsent).
                session.entry_gate = ExecutionAlgorithm(ExecutionAlgorithmConfig(exec_algorithm_id=ENTRY_GATE))
                node.add_exec_algorithm(session.entry_gate)
                node.add_actor(warmup_venue.WarmupActor())
                for symbol, source in session.sources.items():
                    node.add_strategy(source)
                    # Native registration can apply Python-visible config fields (including
                    # order_id_tag), so validate the identity the running node will use.
                    strategy_runtime.require_source_config(source, strategy_ids(manifest)[symbol])
                # A contract delisted for good has no source (engine.live_settlement.traded), but its orders and
                # positions of earlier starts are in the native cache.
                keep([symbol for symbol in manifest["symbols"] if symbol not in session.sources])
        else:
            # Register OMS before native cache load/reconciliation, including accepted entries
            # which have no first fill or position mapping yet. No old source is imported. A held or finishing start
            # journals each instance's native events, as the source does (#5250): an inherited stop that fills during
            # a hold closes the run's position in its journal too.
            keep(manifest["symbols"])
    except BaseException:
        node.dispose()
        session.node, session.entry_gate = None, None
        session.sources, session.keepers = {}, {}
        raise
    return node
