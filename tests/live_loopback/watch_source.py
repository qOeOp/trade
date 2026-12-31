"""The recorded feed's own source (tests.live_loopback.recorded): each funding settlement's decision reads the hour and the day that
closed at it, by the day and hour their bars' stamps fall in, so a kline handed late, out of the replay's order or on
another stamp changes its orders, sent on the next minute's bar; it follows open interest, and saves its state. A source under test may decide a minute
later or once in five days and show none of these."""

TRADING = 60  # contracts: Nautilus denies an order past 200 a second (engine.config.MAX_ORDER_SUBMIT_RATE), and Paper's per-second look for each
# position's stop takes as long as positions times orders, too long for a faster clock at a whole pool


def source(contracts: int) -> str:
    return SOURCE.replace("ONE_IN = 1 ", f"ONE_IN = {-(-contracts // TRADING)} ")


SOURCE = '''from decimal import Decimal, ROUND_DOWN, ROUND_UP
from nautilus_trader.model import BarType, DataType, OrderSide, Price, Quantity
from nautilus_trader.trading import Strategy

HOUR = 3_600 * 10**9
DAY = 24 * HOUR
ONE_IN = 1  # of the contracts, those that trade


class Watch(Strategy):
    WARMUP = {"1-MINUTE": 1, "1-HOUR": 2, "1-DAY": 2}
    METRICS = "1-HOUR"
    PAPER_RECOVERY = 1

    def __init__(self, instrument_id, bar_type, **kwargs):
        super().__init__()
        self.iid, self.minute = instrument_id, bar_type
        self.longer = {step: BarType.from_str(f"{instrument_id}-{name}-LAST-EXTERNAL") for name, step in (("1-HOUR", HOUR), ("1-DAY", DAY))}
        self.closes = {HOUR: {}, DAY: {}}
        self.interest, self.choice = None, ""

    def on_start(self):
        self.subscribe_bars(self.minute)
        for bar_type in self.longer.values():
            self.subscribe_bars(bar_type)
        self.subscribe_data(DataType("Metrics", metadata={"instrument_id": str(self.iid)}))
        self.subscribe_funding_rates(self.iid)
        self.subscribe_instrument_status(self.iid)

    def keep(self, bar):
        for step, bar_type in self.longer.items():
            if bar.bar_type == bar_type:
                rising = bar.close.as_decimal() >= bar.open.as_decimal()
                self.closes[step] = {**dict(list(self.closes[step].items())[-3:]), (bar.ts_event - 1) // step: rising}
                return

    def on_historical_bars(self, bars):
        for bar in bars:
            self.keep(bar)

    def on_bar(self, bar):
        self.keep(bar)
        if bar.bar_type == self.minute and self.choice:
            choice, self.choice = self.choice, ""
            self.act(choice, bar.close.as_decimal(), bar.volume.as_decimal())

    def on_data(self, data):
        self.interest = str(data.data.sum_open_interest)

    def on_funding_rate(self, update):
        at = update.ts_event // 60_000_000_000 * 60_000_000_000
        hour, day = self.closes[HOUR].get(at // HOUR - 1), self.closes[DAY].get(at // DAY - 1)
        # without both, nothing to decide on: flat, as the source of #4825 was
        self.choice = "flat" if hour is None or day is None else "long" if hour == day else "short"

    def act(self, choice, price, volume):
        position = next(iter(self.cache.positions_open(instrument_id=self.iid, strategy_id=self.strategy_id)), None)
        if position is not None:
            self.send(OrderSide.SELL if position.is_long else OrderSide.BUY, price, position.quantity.as_decimal(), position.id)
        instrument = self.cache.instrument(self.iid)
        least = Decimal("60") if instrument.min_notional is None else instrument.min_notional.as_decimal() * Decimal("1.5")
        step = instrument.size_increment.as_decimal()
        quantity = (least / price / step).to_integral_value(ROUND_UP) * step
        trades = sum(map(ord, str(self.iid))) % ONE_IN == 0
        if choice != "flat" and trades and quantity * 8 <= volume:  # a bar fills a quarter of its volume at a price: a thin one would fill it in parts
            self.send(OrderSide.BUY if choice == "long" else OrderSide.SELL, price, quantity, None)

    def send(self, side, price, quantity, position_id):
        instrument = self.cache.instrument(self.iid)
        tick, buy = instrument.price_increment.as_decimal(), side == OrderSide.BUY
        limit = (price * (Decimal("1.004") if buy else Decimal("0.996")) / tick).to_integral_value(ROUND_UP if buy else ROUND_DOWN) * tick
        order = self.order_factory.limit(self.iid, side, Quantity.from_decimal_dp(quantity, instrument.size_precision),
                                         Price.from_decimal_dp(limit, instrument.price_precision), reduce_only=position_id is not None)
        self.submit_order(order, position_id=position_id)

    def on_position_opened(self, event):
        position, instrument = self.cache.position(event.position_id), self.cache.instrument(self.iid)
        tick, long = instrument.price_increment.as_decimal(), position.is_long
        trigger = (Decimal(str(position.avg_px_open)) * (Decimal("0.8") if long else Decimal("1.2")) / tick).to_integral_value(ROUND_DOWN) * tick
        self.submit_order(self.order_factory.stop_market(
            self.iid, OrderSide.SELL if long else OrderSide.BUY, position.quantity,
            Price.from_decimal_dp(trigger, instrument.price_precision), reduce_only=True), position_id=position.id)

    def on_position_closed(self, event):
        for order in self.cache.orders_for_position(event.position_id):
            if order.is_open:
                self.cancel_order(order.client_order_id)

    def on_save(self):
        closes = [f"{step}:{key}:{int(value)}" for step, kept in self.closes.items() for key, value in kept.items()]
        return {"closes": " ".join(closes).encode(), "choice": self.choice.encode(), "interest": (self.interest or "").encode()}

    def on_load(self, state):
        self.closes = {HOUR: {}, DAY: {}}
        for item in state["closes"].decode().split():
            step, key, value = map(int, item.split(":"))
            self.closes[step][key] = bool(value)
        self.choice = state["choice"].decode()
        self.interest = state["interest"].decode() or None

    def replay_diagnostics(self):
        return {}

    def replay_integrity_findings(self, orders_denied_or_rejected=False):
        return []
'''
