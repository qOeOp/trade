"""The four strategy shapes of the long replays (test_long_replay): a limit entry with a stop, decisions on a long
kline, decisions on the open interest, and a rotation over every contract. One contract's instance each; every
position has a stop market and is closed by its shape's own rule. Each reports the most account states it saw the
native account hold (`states_held`)."""

from decimal import Decimal

from nautilus_trader.model import BarType, DataType, OrderSide
from nautilus_trader.trading import Strategy

NOTIONAL = Decimal(1000)


class Shape(Strategy):
    def __init__(self, instrument_id, bar_type, **kwargs):
        super().__init__()
        self.instrument_id, self.bar_type = instrument_id, bar_type
        self.bars = self.states_held = 0
        self.close = None

    def on_start(self):
        self.subscribe_bars(self.bar_type)

    def on_bar(self, bar):
        if bar.bar_type != self.bar_type:
            self.on_kline(bar)
            return
        self.bars += 1
        self.close = bar.close.as_decimal()
        self.states_held = max(self.states_held, self.portfolio.account(self.instrument_id.venue).event_count)
        self.on_minute(bar)

    def on_minute(self, bar):
        pass

    def on_kline(self, bar):
        pass

    def held(self):
        return next(iter(self.cache.positions_open(instrument_id=self.instrument_id, strategy_id=self.strategy_id)), None)

    def hold(self, side):
        """Hold `side` (None: nothing): close what is held the other way, enter when flat and nothing works."""
        position = self.held()
        if position is not None:
            if side is None or side != position.entry:
                self.close_position(position)
        elif side is not None and self.close is not None and not self.cache.orders_open(
                instrument_id=self.instrument_id, strategy_id=self.strategy_id):
            instrument = self.cache.instrument(self.instrument_id)
            worst = self.close * (Decimal("1.002") if side == OrderSide.BUY else Decimal("0.998"))
            self.submit_order(self.order_factory.limit(
                self.instrument_id, side, instrument.make_qty(NOTIONAL / self.close), instrument.make_price(worst)))

    def on_position_opened(self, event):
        position = self.cache.position(event.position_id)
        long = position.entry == OrderSide.BUY
        trigger = Decimal(str(position.avg_px_open)) * (Decimal("0.98") if long else Decimal("1.02"))
        self.submit_order(self.order_factory.stop_market(
            self.instrument_id, OrderSide.SELL if long else OrderSide.BUY, position.quantity,
            self.cache.instrument(self.instrument_id).make_price(trigger), reduce_only=True), position_id=position.id)

    def on_position_closed(self, event):
        self.cancel_all_orders(self.instrument_id)

    def replay_diagnostics(self):
        return {"states_held": self.states_held}

    def replay_integrity_findings(self, orders_denied_or_rejected=False):
        return []


class LimitAndStop(Shape):
    """In for 90 minutes of every 120, long and short in turn."""

    def on_minute(self, bar):
        if self.bars % 120 == 0:
            self.hold(OrderSide.BUY if self.bars % 240 else OrderSide.SELL)
        elif self.bars % 120 == 90:
            self.hold(None)


class LongKline(Shape):
    """With the 4-hour close against the mean of the last six."""

    WARMUP = {"4-HOUR": 6}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.closes = []

    def on_start(self):
        super().on_start()
        self.subscribe_bars(BarType.from_str(f"{self.instrument_id}-4-HOUR-LAST-EXTERNAL"))

    def on_historical_bars(self, bars):
        self.closes += [bar.close.as_decimal() for bar in bars]

    def on_kline(self, bar):
        self.closes = [*self.closes[-5:], bar.close.as_decimal()]
        self.hold(OrderSide.BUY if self.closes[-1] * len(self.closes) > sum(self.closes) else OrderSide.SELL)


class OpenInterest(Shape):
    """Every hour, long while the open interest stands above an hour ago, else flat."""

    def on_start(self):
        super().on_start()
        self.interest = []
        self.subscribe_data(DataType("Metrics", metadata={"instrument_id": str(self.instrument_id)}))

    def on_data(self, data):
        self.interest = [*self.interest[-12:], data.data.sum_open_interest]

    def on_minute(self, bar):
        if self.bars % 60 == 0 and len(self.interest) == 13:
            self.hold(OrderSide.BUY if self.interest[-1] > self.interest[0] else None)


class Rotation(Shape):
    """Every two hours, long the third of the contracts that rose most over them."""

    rises = {}  # contract: (minute, rise), of every instance

    def on_start(self):
        super().on_start()
        self.before = None

    def on_minute(self, bar):
        turn = self.bars % 120
        if turn == 0:
            if self.before is not None:
                self.rises[str(self.instrument_id)] = self.close / self.before
            self.before = self.close
        elif turn == 1 and self.rises:  # every contract's rise is in
            best = sorted(self.rises, key=self.rises.get, reverse=True)[:len(self.rises) // 3]
            self.hold(OrderSide.BUY if str(self.instrument_id) in best else None)
