"""What each fault a Live run journals by name does, in one table: the stops, the reasons that close the entry gate, and the
entries lost alone. When a fault holds stays in the code that names it. Names only, no import: the runner, the page and the
notices read it alike. A name the engine uses that is missing here fails a test (tests/live/test_stop_reasons.py,
test_gate_reasons.py) and changes no run's end: a stop not listed fails the run."""

# Why a run stops (live/README.md, "Why a run stops") -> whether that fails it, also when a later start finishes the stop.
LIVE_STOPS: dict[str, bool] = {
    "requested": False,
    "duration": False,
    "drawdown": False,
    "source_shutdown": False,
    "venue_flat": False,
    "held_flat": False,
    "interrupted": False,
    "rewarming": False,
    "source_failure": True,
    "source_not_running": True,
    "warmup_failed": True,
    "entry_admission_failed": True,
    "native_order_failure": True,
    "native_event_encoding": True,
    "submission_unresolved": True,
    "protection_missing": True,
    "protection_unverified": True,
    "exposure_unverified": True,
    "mark_missing": True,
    "drawdown_unverified": True,
    "persistence_failure": True,
    "venue_disconnected": True,
    "connected_account_unverified": True,
    "observer_failure": True,
}

# Why the entry gate is closed (engine.live_connection) -> what a new entry does then. "waits": a check can clear the reason.
# "denied": none can, and the entry is denied natively while the run goes on (the user, 2026-11-13): a missing bar, though one
# submitted while the run holds nothing ends it (engine.live_source), and the contract not TRADING at Binance, which reopens
# once it trades again and a check passes. "ends": none can, and it ends the run.
LIVE_GATES: dict[str, str] = {
    "disconnected": "waits",
    "unverified": "waits",
    "persistence_late": "waits",
    "first_data": "waits",
    "bars_missing": "denied",
    "contract_status": "denied",
    "unknown_orders": "ends",
    "account_mode": "ends",
    "foreign": "ends",
}

# Why one entry is lost and the run goes on (live/README.md, "Entries denied alone") -> what the user is told of it on the Live
# page and by Telegram; None: nothing.
LIVE_LOST: dict[str, str | None] = {
    "entry_account_incomplete": "Binance's answer about the account was incomplete",
    "entry_position_smaller": "Binance holds less of a position than the run's records. Working entries are canceled and entries stay closed until the two agree",
    "entry_equity_fell": "the open positions lost value while its account check ran, which took it past 3 times equity",
    "entry_margin_insufficient": "the account's free margin does not cover it",
    "entry_trigger_passed": "the price had passed its trigger before the order reached Binance",
    "entry_would_trade": "it is post-only and would have traded at once",
    "entry_never_arrived": "it was sent, but Binance has no such order: two checks a minute apart found neither it nor a position from it",
    "entry_over_with_lost": "with an entry of this contract that never reached Binance still counted, it passes 3 times equity",
    "entry_price_outside_band": "Binance does not take a limit price that far from the market",
    "entry_counterparty_outside_band": "the best price on the other side was further from the mark price than Binance allows",
    "entry_over_position_limit": "it would take the contract past the largest position Binance allows at this leverage",
    "entry_under_minimum": "it is smaller than the contract's minimum order value",
    "entry_wallet_low": "the USDT wallet is below 85% of what it was when the run first started. Every further entry is refused until it is not",
    "entry_minimum_too_large": "the contract's smallest order is more than 3 times equity",
    "bars_missing": None,
    "contract_status": None,
    "entry_account_unavailable": None,
    "entry_before_first_data": None,
    "entry_clock_skew": None,
    "entry_during_market_exit": None,
    "entry_hold_bar": None,
    "entry_hold_expired": None,
    "entry_outside_membership": None,
    "entry_terms_changed": None,
    "entry_while_another_waits": None,
    "entry_while_bars_missing": None,
    "entry_while_contract_not_trading": None,
    "entry_while_interrupted": None,
}


def gates(new_entry: str) -> frozenset[str]:
    """The reasons of LIVE_GATES under which a new entry does `new_entry`."""
    return frozenset(reason for reason, does in LIVE_GATES.items() if does == new_entry)
