"""The fill model of Replay's venue in bars execution (#5317) and the native one of Paper's Sandbox and quote execution.

rc7 leaves the L1 level of an earlier bar in the book after a bar that puts no sized price leg into it: one under four
size steps of volume, whose quarter rounds to zero, or a flat one at the previous close. A limit-priced order in such a
minute met volume another minute had. Sent at that bar's stamp, it now meets the bar's own: the size a flat one leaves
its close leg, at the close, once per side; nothing in the thinner one. Otherwise it rests until a bar renews the
level. A market order sent at a flat one's stamp meets what is left of its close leg there and the rest one tick worse,
as the engine slips a remainder, not the earlier level; finding the leg taken it is rejected, as the engine's own is. The
stream hands the model those minutes (`minute_levels`) as custom data the venue and the cache never see and a source
may neither read nor publish, so everything else, any other market order included, is the engine's own. They come
before each of its bars, so the model knows when a contract's bar has begun: until then a limit-priced order sent
before that stamp meets nothing (#5964). rc7 otherwise matches it again, at another contract's command or a timer, on
what its last bar left: the rest of its last leg, filled at a later stamp, and a maker's price as the contract's last,
which gives its next bar a leg it never traded. An order sent at a stamp before its own contract's bar of that minute
still meets the earlier minute's level: rc7 gives no point between that bar's legs and the next data where it could
meet the bar's close, and a limit kept back until then fills at its own price as a maker. The audit refuses such a
limit fill beyond the minute's range (engine.audit_prices.fill_price_findings) or above its volume."""

from collections.abc import Callable

from nautilus_trader.common import DataActor
from nautilus_trader.execution import DefaultFillModel, FillModel
from nautilus_trader.model import (
    BookOrder, BookType, CustomData, DataType, InstrumentId, OrderBook, OrderSide, OrderType, Price, Quantity,
    QuoteTick, TimeInForce,
)

from engine.strategy import MINUTE_LEVEL, execution_failure


LEVEL = DataType(MINUTE_LEVEL)


def minute_levels(bars: list, step: Quantity, carried: list, count: list) -> list:
    """One contract's one-minute bars in stream order, each after a MINUTE_LEVEL: for a bar that renews no level in the
    book, what it offers a limit on either side (its close and its close leg's size, 0 under four size steps),
    otherwise one without a price. `carried[0]` is the contract's last close before these bars (None at its first),
    updated; `count[0]` grows by the levels given."""
    if not bars:
        return []
    out, last, unit, contract = [], carried[0], step.raw, bars[0].bar_type.instrument_id
    # its empty price and size, made again only when a bar's precision differs
    none, empty = Price.from_raw(0, bars[0].close.precision), Quantity.from_raw(0, bars[0].volume.precision)
    for event in bars:
        close, volume = event.close, event.volume
        size = volume.raw // unit
        if none.precision != close.precision or empty.precision != volume.precision:
            none, empty = Price.from_raw(0, close.precision), Quantity.from_raw(0, volume.precision)
        if size < 4:
            level = QuoteTick(contract, close, close, empty, empty, event.ts_event, event.ts_init)
        elif last == close and event.open == event.high == event.low == close:
            leg = Quantity.from_raw((size - 3 * (size // 4)) * unit, volume.precision)
            level = QuoteTick(contract, close, close, leg, leg, event.ts_event, event.ts_init)
        else:
            level = QuoteTick(contract, none, none, empty, empty, event.ts_event, event.ts_init)
        last = close
        out.append(CustomData(LEVEL, level))
        out.append(event)
    carried[0] = last
    count[0] += len(bars)
    return out


class MinuteFillModel(FillModel):
    """Nautilus's default fill model with both probabilities 0 (a touch alone never fills a limit, no slippage), except
    that while a contract has a MINUTE_LEVEL a limit-priced order meets that level, or nothing, instead of the book's,
    a market order sent at a flat one's stamp meets what is left of it, and a limit-priced order sent before the stamp
    meets nothing until its contract's bar of that stamp begins."""

    def __init__(self):
        # contract -> the bar's stamp, its close, what each side can still take, whether its minute traded (flat)
        self.levels: dict[InstrumentId, tuple[int, Price, dict[OrderSide, Quantity], bool]] = {}
        self.bars: dict[InstrumentId, int] = {}  # contract -> the stamp of its last bar the venue has begun (#5964)
        self.now: Callable[[], int] = lambda: 0  # the replay's time, from MinuteLevels

    def is_limit_filled(self) -> bool:
        return False

    def is_slipped(self) -> bool:
        return False

    def fill_limit_inside_spread(self) -> bool:
        return False

    def get_orderbook_for_fill_simulation(self, _instrument, _order, _best_bid=None, _best_ask=None) -> OrderBook | None:
        try:
            key = _instrument.id
            if (level := self.levels.get(key)) is not None:
                return self.take(_instrument, _order, *level)
            if (getattr(_order, "price", None) is not None and key in self.bars
                    and _order.ts_init < self.now() != self.bars[key]):
                return OrderBook(_instrument.id, BookType.L2_MBP)  # what its last bar left is no longer offered
            return None
        except Exception as exc:  # the engine only logs it and leaves the order unfilled: the run must fail
            execution_failure("fill_model", exc, None)
            raise

    def take(self, instrument, order, stamp: int, price: Price, offered: dict[OrderSide, Quantity],
             flat: bool) -> OrderBook | None:
        """The book an order meets, its quantity taken from what the level still offers. A limit meets nothing unless
        it is sent and matched at the bar's stamp, nor for a FOK order the level cannot fill whole. A market order sent
        at a flat minute's stamp meets the rest one tick worse, as the engine slips its own remainder, or nothing once
        the leg is taken, which the engine rejects; any other keeps
        the engine's own book. What either fills is no longer offered."""
        book, buys, left = OrderBook(instrument.id, BookType.L2_MBP), order.side == OrderSide.BUY, offered[order.side]
        limit, quantity = getattr(order, "price", None), min(left, order.leaves_qty)
        at_stamp = order.ts_init == stamp == self.now()
        if limit is not None and (
                quantity.is_zero() or not at_stamp
                or (price.raw > limit.raw if buys else price.raw < limit.raw)
                or order.time_in_force == TimeInForce.FOK and left < order.leaves_qty):
            return book
        offered[order.side] = Quantity.from_raw(left.raw - quantity.raw, left.precision)
        side = OrderSide.SELL if buys else OrderSide.BUY
        if limit is None:
            if not (flat and at_stamp and order.order_type == OrderType.MARKET):
                return None
            if quantity.is_zero():  # the engine rejects a market order that finds its level taken (#5209)
                return book
            rest, step = order.leaves_qty.raw - quantity.raw, instrument.price_increment.raw
            worse = price.raw + step if buys else price.raw - step
            if rest > 0 and worse > 0:
                book.add(BookOrder(side, Price.from_raw(worse, price.precision),
                                   Quantity.from_raw(rest, quantity.precision), 2), 0, 2, 0)
        book.add(BookOrder(side, price, quantity, 1), 0, 1, 0)
        return book


class MinuteLevels(DataActor):
    """Hands the stream's levels to the venue's model."""

    def __new__(cls, _model):
        return super().__new__(cls)

    def __init__(self, model: MinuteFillModel):
        super().__init__(None)
        self.model = model

    def on_start(self):
        self.model.now = self.clock.timestamp_ns
        self.subscribe_data(LEVEL)

    def on_data(self, data):
        level = data.data
        contract = level.instrument_id
        self.model.bars[contract] = level.ts_init
        if level.bid_price.is_zero():
            self.model.levels.pop(contract, None)
        else:
            self.model.levels[contract] = (
                level.ts_init, level.bid_price, {OrderSide.BUY: level.ask_size, OrderSide.SELL: level.bid_size},
                not level.bid_size.is_zero())


def fill_model(account) -> DefaultFillModel:
    """engine.fill_model: the native model of Paper, whose rc7 Sandbox takes built-in ones only and so still meets a
    level an earlier minute left, and of quote execution; with probabilities 0 it draws nothing."""
    return DefaultFillModel(prob_fill_on_limit=float(account["prob_fill_on_limit"]),
                            prob_slippage=float(account["prob_slippage"]))


def replay_model(engine, account) -> MinuteFillModel | DefaultFillModel:
    """The model of the replay's venue, its actor added to `engine` in bars execution."""
    if not account["bar_execution"]:
        return fill_model(account)
    engine.add_actor(MinuteLevels(model := MinuteFillModel()))
    return model
