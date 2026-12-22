"""The fill model of Replay's venue in bars execution (#5317) and the native one of Paper's Sandbox and quote execution.

rc7 leaves the L1 level of an earlier bar in the book after a bar that puts no sized price leg into it: one under four
size steps of volume, whose quarter rounds to zero, or a flat one at the previous close. A limit-priced order in such a
minute met volume another minute had. Sent at that bar's stamp, it now meets the bar's own: the size a flat one leaves
its close leg, at the close, once per side; nothing in the thinner one. Otherwise it rests until a bar renews the
level. A market order sent at a flat one's stamp meets what is left of its close leg there and the rest one tick worse,
as the engine slips a remainder, not the earlier level; finding the leg taken it is rejected, as the engine's own is. A limit sent at a stamp before its own contract's bar of that
minute (from another contract's bar or a timer) meets that bar's own legs, never the previous minute's level. The
stream hands the model those minutes (`minute_levels`) as custom data the venue and the cache never see and a source
may neither read nor publish, so everything else, any other market order included, is the engine's own."""

from collections.abc import Callable, Iterable, Iterator

from nautilus_trader.common import DataActor
from nautilus_trader.execution import DefaultFillModel, FillModel
from nautilus_trader.model import (
    Bar, BookOrder, BookType, CustomData, DataType, OrderBook, OrderSide, OrderType, Price, Quantity, QuoteTick,
    TimeInForce,
)

from engine.config import EXECUTION_BAR_MINUTES, MINUTE_NS
from engine.strategy import MINUTE_LEVEL, execution_failure
from engine.warmup import bar_type


def minute_levels(events: Iterable, rows: Iterable[dict], count: list[int]) -> Iterator:
    """The replay's events with a MINUTE_LEVEL before each bar that renews no level in the book, holding what it offers
    a limit on either side (its close and its close leg's size, 0 under four size steps), and one without a price
    before the next other bar, for the contracts of `rows`. `count[0]` grows by the levels given."""
    steps = {bar_type(row["instrument_id"], f"{EXECUTION_BAR_MINUTES}-MINUTE"): row["instrument"].size_increment
             for row in rows}
    closes: dict = {}
    marked: dict = {}  # bar type -> the raw size of its last level
    for event in events:
        if type(event) is Bar and (step := steps.get(event.bar_type)) is not None:
            kind, close, before = event.bar_type, event.close, marked.pop(event.bar_type, None)
            size, level = event.volume.raw // step.raw, None
            if size < 4:
                marked[kind] = 0
                level = None if before == 0 else (close, 0)
            elif closes.get(kind) == close and event.open == event.high == event.low == close:
                marked[kind] = (size - 3 * (size // 4)) * step.raw
                level = (close, marked[kind])
            elif before is not None:
                level = (Price.from_raw(0, close.precision), 0)
            closes[kind] = close
            if level is not None:
                price, offered = level[0], Quantity.from_raw(level[1], event.volume.precision)
                count[0] += 1
                yield CustomData(DataType(MINUTE_LEVEL), QuoteTick(
                    kind.instrument_id, price, price, offered, offered, event.ts_event, event.ts_init))
        yield event


class MinuteFillModel(FillModel):
    """Nautilus's default fill model with both probabilities 0 (a touch alone never fills a limit, no slippage), except
    that while a contract has a MINUTE_LEVEL a limit-priced order meets that level, or nothing, instead of the book's,
    and one sent before its contract's bar of the minute meets nothing."""

    def __init__(self):
        # contract -> the bar's stamp, its close, what each side can still take, whether its minute traded (flat)
        self.levels: dict[str, tuple[int, Price, dict[OrderSide, Quantity], bool]] = {}
        self.now: Callable[[], int] = lambda: 0  # the replay's time, from MinuteLevels
        self.last_bar: Callable[[object], Bar | None] = lambda _instrument_id: None  # the cache's, from MinuteLevels

    def is_limit_filled(self) -> bool:
        return False

    def is_slipped(self) -> bool:
        return False

    def fill_limit_inside_spread(self) -> bool:
        return False

    def get_orderbook_for_fill_simulation(self, _instrument, _order, _best_bid=None, _best_ask=None) -> OrderBook | None:
        try:
            if self.before_own_bar(_instrument, _order, _best_bid, _best_ask):
                return OrderBook(_instrument.id, BookType.L2_MBP)
            level = self.levels.get(str(_instrument.id))
            return None if level is None else self.take(_instrument, _order, *level)
        except Exception as exc:  # the engine only logs it and leaves the order unfilled: the run must fail
            execution_failure("fill_model", exc, None)
            raise

    def before_own_bar(self, instrument, order, bid, ask) -> bool:
        """Whether a limit-priced order sent at or after its contract's last bar is matched at the next bar's stamp
        while the book still holds the last bar's close (`bid`, `ask`): sent from another contract's bar or a timer
        before its own, or matched again on another contract's command. The engine hands each bar to the venue before
        the cache, so the book's prices tell that next bar's own legs, which it meets, from the earlier level."""
        last = self.last_bar(instrument.id)
        return (getattr(order, "price", None) is not None and last is not None and order.ts_init >= last.ts_event
                and last.ts_event + EXECUTION_BAR_MINUTES * MINUTE_NS == self.now()
                and bid in (None, last.close) and ask in (None, last.close))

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
        cache, kinds = self.cache, {}  # not the actor itself: a cycle through it is freed on another thread
        self.model.last_bar = lambda instrument_id: cache.bar(kinds.get(instrument_id) or kinds.setdefault(
            instrument_id, bar_type(instrument_id, f"{EXECUTION_BAR_MINUTES}-MINUTE")))
        self.subscribe_data(DataType(MINUTE_LEVEL))

    def on_data(self, data):
        level = data.data
        if level.bid_price.is_zero():
            self.model.levels.pop(str(level.instrument_id), None)
        else:
            self.model.levels[str(level.instrument_id)] = (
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
