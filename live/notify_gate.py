"""What Telegram says of a Live run's entry gate and account checks (live.notify)."""
from __future__ import annotations

from engine.config import MINUTE_NS

STOPS_APART_NS = 60 * 10**9  # denied stops of one contract closer than this are one notice


HELD = {"unknown_orders": "Binance still works an order of the run that had ended for the run; every order on the contract was canceled",
        "account_mode": "the account's modes changed"}
FOREIGN = ("The run touches nothing of it, and positions keep their stops and the strategy's exits. Close or cancel it at Binance, and "
           "entries open again within about two minutes. Until then the strategy only reduces, so long and short may be uneven. "
           "If it changes the run's own positions, the next entry ends the run, which closes them.")


# Why an entry was denied alone, for the denials the user is told of (views.TOLD_DENIALS).
DENIED = {"entry_account_incomplete": "Binance's answer about the account was incomplete",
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
          "entry_minimum_too_large": "the contract's smallest order is more than 3 times equity"}


def open_text(run: dict) -> str:
    """What a reopening opens: every contract but those that do not trade or whose terms changed."""
    halted = run.get("halted") or []
    named = ", ".join(row["symbol"] + (f" ({row['status']})" if row["status"] else "") for row in halted)
    if not halted:
        return "entries are open"
    if {row["symbol"] for row in halted} >= set(run.get("symbols") or [None]):
        return f"entries stay closed on every contract: {named}"
    return f"entries are open except on {named}"


def gate_messages(run: dict, name: str) -> list[tuple[str, str]]:
    """Entries closed beyond a brief reconnect (engine.live_connection): a lost connection, a check that has not
    passed for ten minutes, a reason that holds them closed for the run, a contract not trading, and the reopening
    after a notice or once such a contract trades again; an entry denied alone (DENIED), once a minute for each
    cause; and a stop not sent while the one it replaces was being canceled."""
    result, noticed = [], False
    denied: dict[str | None, int] = {}  # contract -> its latest denied stop (ns)
    for row in run.get("gate") or []:
        key = f"{run['run_id']}:gate:{row['observed_ns']}"
        event, reasons = row["event"], row.get("reasons") or []
        if event == "connection_lost":
            noticed = True
            result.append((key, f"{name}: a Binance connection has been down for over a minute. Entries are closed; "
                                "positions keep their exchange stops and the strategy's exits."))
        elif reasons == ["foreign"] and event in ("entries_closed", "entries_held"):
            noticed = True
            result.append((key, f"{name}: the account holds a position or an order that is not this run's ({row.get('symbol') or 'a contract'}, "
                                f"perhaps others too), so new entries are refused. {FOREIGN}" if event == "entries_closed" else
                                f"{name}: the account still holds what is not this run's, so new entries are still refused. {FOREIGN}"))
        elif event == "entries_held":
            noticed = True
            result.append((key, f"{name}: entries are still closed after ten minutes: Binance and the run's records "
                                "do not agree yet."))
        elif event == "entries_closed" and reasons and reasons[0] == "bars_missing":
            noticed = True
            on = f" ({row['symbol']}, perhaps others too)" if row.get("symbol") else ""
            result.append((key, f"{name}: a bar is missing from the feed{on}, so entries are closed. Positions keep their "
                                "exits; once the run holds nothing and no contract is paused, it starts again and "
                                "warms up on Binance's complete bars (a minute or two), then trades."))
        elif event == "entry_denied":
            key = f"{run['run_id']}:gate:{row['detail']}:{int(row['observed_ns']) // MINUTE_NS * MINUTE_NS}"
            noticed = noticed or row["detail"] == "entry_position_smaller"
            if all(key != told for told, _ in result):
                result.append((key, f"{name}: an entry was refused: {DENIED[row['detail']]}. This neither ends the "
                                    "run nor closes a position. The strategy misses this entry, so long and short may be uneven."))
        elif event == "entries_checking":
            noticed = True
        elif event == "entries_closed" and reasons and reasons[0] == "contract_status":
            symbol = row.get("symbol") or "a contract"
            if row.get("status") == "TERMS_CHANGED":
                result.append((key, f"{name}: Binance changed the trading rules of {symbol} ({row.get('detail') or 'not read'}), so "
                                    "this run opens nothing more on it until it starts again. Its positions keep their stops and the "
                                    "strategy's exits, and the other contracts go on. The strategy misses these entries, so long "
                                    "and short may be uneven."))
                continue
            why = (f"Binance lists {symbol} as {row['status']}" if row.get("status")
                   else f"the delisting time of {symbol} has come")
            result.append((key, f"{name}: {why}, so entries on it are closed: a new one from the strategy is denied and "
                                "the run goes on. Positions keep their exchange stops; if it only paused, entries on "
                                "it reopen once it trades again."))
        elif event == "entries_closed" and reasons and reasons[0] in HELD:
            noticed = True
            result.append((key, f"{name}: entries are closed for the rest of the run: {HELD[reasons[0]]}. "
                                "Positions keep their exits; stop the run to end it."))
        elif event == "contract_settled":
            what = f"{name}: Binance settled {row.get('symbol') or 'a contract'}, which it delisted"
            result.append((key, f"{what}, and closed the run's position there itself." if row.get("held", False) is None else
                                f"{what}, and the run cannot book that. It closes no other position because of it: it "
                                "holds them with their stops at Binance and opens nothing until the account is flat "
                                "or the run's set duration has passed, and then ends without trading again. Close "
                                "them at Binance to end it sooner, then start a new run." if row.get("held") else
                                f"{what}, and closed the run's position there itself. The run takes no more entries "
                                "on that contract and closes no other position because of it. If it cannot book the "
                                "settlement (one of several trades), it starts again, only to hold its other "
                                "positions; the next notices say so."))
        elif event == "orphan_orders":
            # The user's decision of 2026-11-13: told, never canceled by the run.
            result.append((key, f"{name}: it holds no position, but Binance has kept its reduce-only orders for over "
                                "ten minutes. Entries stay closed and the run cannot warm up again until they are "
                                "gone; cancel them at Binance if nothing needs them."))
        elif event == "account_unread":
            result.append((key, f"{name}: for ten minutes the run's regular account check has had no usable answer from "
                                "Binance, so the run cannot see whether the two still agree. It goes on: an entry is sent only "
                                "after a check of its own, and positions keep their exchange stops. Look at the account at Binance."))
        elif event == "account_read":
            result.append((key, f"{name}: Binance answers the run's account check again."))
        elif event == "stops_exceed_position":
            result.append((key, f"{name}: a stop on {row.get('symbol') or 'a contract'} at Binance holds more than its "
                                "position, and the run holds another position on the same side of that contract. If "
                                "that stop fills, it also closes part or all of the other one. The run goes on and "
                                "changes nothing; the strategy should have replaced or cancelled the stop."))
        elif event == "stop_denied":
            symbol, at = row.get("symbol"), int(row["observed_ns"])
            if at - denied.get(symbol, 0) > STOPS_APART_NS:  # an entry in many parts denies several within a second
                result.append((key, f"{name}: a stop on {symbol or 'a contract'} was not sent, because the one it replaces was "
                                    "still being canceled. The run goes on and the strategy was told; a position "
                                    "without one for about 90 seconds ends the run, which closes its positions."))
            denied[symbol] = at
        elif event == "entries_opened" and noticed:
            noticed = False
            result.append((key, f"{name}: Binance and the run agree again; {open_text(run)}."))
    return result
