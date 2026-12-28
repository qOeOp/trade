"""Sources for research-round's scenario runner (assets/scenarios.py): one that handles every case's defect and, per
case, a reproducer that is that source with the one handling the case exercises taken out.

The handling source enters long on every contract at its 30th one-minute bar with a marketable limit, then on its
position's opening sends a reduce-only target 20% above (first, so a timestamp's first order is not the stop) and a
reduce-only STOP_LIMIT 2% below the average open, its limit 0.5% below the trigger. It holds to the end. It closes a
stop the price ran past with research-round's passed_stop.py and sends a denied stop again on the next bar."""

from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[2] / ".agents/skills/research-round/templates/passed_stop.py"

BODY = '''
from nautilus_trader.trading import Strategy


class Holder(PassedStop, Strategy):
    def __init__(self, instrument_id, bar_type, **kwargs):
        super().__init__()
        self.instrument_id = instrument_id
        self.bar_type = bar_type
        self.bars = 0
        self.denied = False

    def on_start(self):
        self.subscribe_bars(self.bar_type)

    def on_bar(self, bar):
        self.bars += 1
        if self.close_passed_stops(bar):  # PASSED
            return  # PASSED
        if self.denied:  # DENIED
            self.denied = False  # DENIED
            for position in self.cache.positions_open(instrument_id=self.instrument_id, strategy_id=self.strategy_id):  # DENIED
                if not self.stops(position):  # DENIED
                    self.stop(position)  # DENIED
        if self.bars == 30:
            instrument = self.cache.instrument(self.instrument_id)
            close = bar.close.as_decimal()
            self.submit_order(self.order_factory.limit(
                self.instrument_id, OrderSide.BUY, instrument.make_qty(Decimal(10000) / close),
                instrument.make_price(close * Decimal("1.002")), tags=["plan:" + str(self.instrument_id)]))

    def stops(self, position):
        return [order for order in self.position_orders(position.id)
                if order.order_type == OrderType.STOP_LIMIT and order.is_open and not order.is_pending_cancel]

    def stop(self, position):
        instrument = self.cache.instrument(self.instrument_id)
        trigger = Decimal(str(position.avg_px_open)) * Decimal("0.98")
        self.submit_order(self.order_factory.stop_limit(
            self.instrument_id, OrderSide.SELL, position.quantity, price=instrument.make_price(trigger * Decimal("0.995")),
            trigger_price=instrument.make_price(trigger), reduce_only=True, tags=self.tags("exit:stop")),
            position_id=position.id)

    def tags(self, exit):
        return ["plan:" + str(self.instrument_id), exit]

    def on_position_opened(self, event):
        position = self.cache.position(event.position_id)
        instrument = self.cache.instrument(self.instrument_id)
        self.submit_order(self.order_factory.limit(
            self.instrument_id, OrderSide.SELL, position.quantity,
            instrument.make_price(Decimal(str(position.avg_px_open)) * Decimal("1.2")), reduce_only=True,
            tags=self.tags("exit:target")), position_id=position.id)
        self.stop(position)

    def on_order_canceled(self, event):
        if self.passed_stop_ended(event):  # PASSED
            return  # PASSED
        order = self.cache.order(event.client_order_id)
        position = self.cache.position_for_order(event.client_order_id)
        if order.order_type == OrderType.STOP_LIMIT and position is not None and position.is_open and not self.stops(position):
            self.stop(position)  # a stop cancelled for no other reason is sent again

    def on_order_expired(self, event):
        self.passed_stop_ended(event)  # PASSED
        return

    def on_order_denied(self, event):
        order = self.cache.order(event.client_order_id)
        if order.is_reduce_only:  # DENIED
            self.denied = True  # DENIED

    def on_position_closed(self, event):
        for order in self.position_orders(event.position_id):
            if order.is_open and not order.is_pending_cancel:
                self.cancel_order(order.client_order_id)

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected=False):
        return []
'''

# A reproducer is the handling source without the lines one marker tags (the case it fails), or with one changed.
SIMULTANEOUS = ("        if self.close_passed_stops(bar):  # PASSED\n            return  # PASSED\n",
                "        if Holder.closing != bar.ts_event and self.close_passed_stops(bar):\n"
                "            Holder.closing = bar.ts_event  # one instance closes a minute\n            return\n")


def handling() -> str:
    return TEMPLATE.read_text(encoding="utf-8") + BODY


def without(marker: str) -> str:
    """The handling source without the lines tagged `# MARKER`."""
    kept = [line for line in handling().splitlines(keepends=True) if not line.rstrip().endswith(f"# {marker}")]
    return "".join(kept)


def reproducer(case: str) -> str:
    """The source each case catches: gap-k* without passed_stop.py's calls, denied without the resend, simultaneous
    with passed stops closed by one instance a minute."""
    if case.startswith("gap-"):
        return without("PASSED")
    if case == "denied":
        return without("DENIED")
    if case == "simultaneous":
        source = handling().replace("class Holder(PassedStop, Strategy):\n",
                                    "class Holder(PassedStop, Strategy):\n    closing = None\n\n")
        assert source.count(SIMULTANEOUS[0]) == 1
        return source.replace(*SIMULTANEOUS)
    raise ValueError(case)


def entering(source: str, bars: dict[str, int]) -> str:
    """`source` entering each contract, by its first letter, at that bar and the next instead of its 30th."""
    assert source.count("if self.bars == 30:") == 1
    return source.replace("if self.bars == 30:", f"if self.bars - {bars}[str(self.instrument_id)[0]] in (0, 1):")


def moving(on_denied: str) -> str:
    """The handling source cancelling its stop at its 60th bar for a new one, on whose denial it runs `on_denied`."""
    source = handling()
    for old, new in ((
            "        if self.bars == 30:\n", """        if self.bars == 60:
            for position in self.cache.positions_open(instrument_id=self.instrument_id, strategy_id=self.strategy_id):
                for order in self.stops(position):
                    self.cancel_order(order.client_order_id)
        if self.bars == 30:
"""), ("            self.denied = True  # DENIED\n", f"""            if self.bars < 60:
                self.denied = True
            else:
                {on_denied}
""")):
        assert source.count(old) == 1, old
        source = source.replace(old, new)
    return source


# The holder reading every kind of signal data: it enters once each came and a kline's taker-buy share passes LEAST.
READS = (
    ("class Holder(PassedStop, Strategy):\n", """class Holder(PassedStop, Strategy):
    WARMUP = {"15-MINUTE": 3}
    entered = False
    came = {}  # kind: rows received, of every instance

"""),
    ("        self.subscribe_bars(self.bar_type)\n", """        self.subscribe_bars(self.bar_type)
        quarters = BarType.from_str(f"{self.instrument_id}-15-MINUTE-LAST-EXTERNAL")
        self.subscribe_bars(quarters)
        self.subscribe_data(DataType("BinanceBar", metadata={"bar_type": str(quarters)}))
        for kind in ("Metrics", "PremiumIndex", "IndexPrice"):
            self.subscribe_data(DataType(kind, metadata={"instrument_id": str(self.instrument_id)}))

    def on_historical_data(self, data):
        self.shares = [row.data.taker_buy_base_volume / row.data.volume.as_decimal() for row in data]

    def on_data(self, data):
        kind, row = data.data_type.type_name, data.data
        self.came[kind] = self.came.get(kind, 0) + 1
        if kind == "BinanceBar":
            self.shares.append(row.taker_buy_base_volume / row.volume.as_decimal())
        elif kind == "IndexPrice":
            self.index = row.close
        elif kind == "Metrics":
            self.interest = row.sum_open_interest
"""),
    ("        self.bars += 1\n", """        if bar.bar_type != self.bar_type:
            return
        self.bars += 1
"""),
    ("        if self.bars == 30:\n", """        if not self.entered and len(self.came) == 4 and max(self.shares) > LEAST and self.interest > 0 \\
                and abs(bar.close.as_decimal() / self.index - 1) < Decimal("0.1"):
            self.entered = True
"""),
    ("        return {}\n", "        return {\"came\": dict(self.came)}\n"),
)


def reading(source: str, least: str) -> str:
    """`source` (the holder or a reproducer) entering on the signal data instead of at its 30th bar."""
    for old, new in READS:
        assert source.count(old) == 1, old
        source = source.replace(old, new.replace("LEAST", f"Decimal(\"{least}\")"))
    return "from nautilus_trader.model import BarType, DataType\n" + source
