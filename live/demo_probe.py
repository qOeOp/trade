"""A Demo-only order probe: which order rules Binance applies to reduce-only exits above a contract's market cap
(`MARKET_LOT_SIZE.maxQty`, #3869). It runs only in a workstation's Demo-only control (authority.Local) and only on
Binance Demo Trading, with that control's selected Demo key, under the account lock; it writes nothing but its output.

The orders are fixed: a limit entry above the market cap, a reduce-only MARKET close of the whole position, the entry
again, a reduce-only STOP_MARKET of the whole position triggering near the price, then, while the position is held, a
reduce-only TRAILING_STOP_MARKET of the probe's quantity, and a reduce-only limit close of whatever is left. Each is
held to NOTIONAL_CEILING. The output is each request sent (without its timestamp and signature) and Binance's answer,
at placement and, for a stop, at trigger. A Demo answer is no evidence that Live and a replay agree.

`hedge-leg` (run_hedge) asks instead what Binance does in Hedge mode, Live's mode, with a closing stop larger than its
leg: whether it resizes, cancels or expires a working stop when the leg shrinks below it, what it answers to a stop
placed beyond the leg, and what the stop does when it triggers. The loopback venue expires such a stop at trigger
(tests/live_loopback/venue.py, #5281); Binance's documentation does not say.
"""

from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
import hashlib
import hmac
import http.client
import json
from pathlib import Path
import time
from typing import Any
from collections.abc import Callable
import urllib.error
import urllib.parse
import urllib.request

from engine.live_errors import LiveRefusal
from engine.live_venue import VENUES, BinanceReadOnly, Credentials, read_credentials

NOTIONAL_CEILING = Decimal("100")  # USDT, every order's quantity at the mark price
ENTRY_OFFSET = Decimal("0.005")  # a limit entry 0.5% through the mark: filled at once, within PERCENT_PRICE
EXIT_OFFSET = Decimal("0.01")  # the closing limit: 1% through the mark
TRIGGER_TICKS = 2  # the stop's trigger, below the last price
CALLBACK_RATE = "0.1"  # percent, the trailing stop's callback: Binance's least
FILL_SECONDS = 30
TRIGGER_SECONDS = 900
POLL_SECONDS = 2
ORDERS = frozenset({("POST", "/fapi/v1/order"), ("POST", "/fapi/v1/algoOrder"), ("DELETE", "/fapi/v1/algoOrder"),
                    ("DELETE", "/fapi/v1/allOpenOrders"), ("DELETE", "/fapi/v1/algoOpenOrders")})


def fail(message: str) -> LiveRefusal:
    return LiveRefusal("LIVE_DEMO_PROBE", message)


class DemoOrders(BinanceReadOnly):
    """Binance Demo Trading's REST host only, its reads and the probe's order requests (ORDERS)."""

    ORIGIN = VENUES["demo"]["rest"]
    PUBLIC = BinanceReadOnly.PUBLIC | {"/fapi/v1/ticker/price"}
    PRIVATE = BinanceReadOnly.PRIVATE | {"/fapi/v1/order", "/fapi/v1/algoOrder"}

    def __init__(self, credentials: Credentials):
        super().__init__(credentials)

    def send(self, method: str, path: str, params: dict) -> dict:
        """One signed request, never sent again: {sent, status, answer}, Binance's answer whatever its status."""
        if (method, path) not in ORDERS:
            raise fail(f"the probe sends no {method} {path}")
        signed = {**params, "timestamp": self.server_time(), "recvWindow": 5000}
        query = urllib.parse.urlencode(signed)
        query += "&signature=" + hmac.new(self.credentials.api_secret.encode(), query.encode(), hashlib.sha256).hexdigest()
        request = urllib.request.Request(self.origin + path + "?" + query, data=b"" if method == "POST" else None,
                                         headers={"X-MBX-APIKEY": self.credentials.api_key}, method=method)
        sent = {"method": method, "path": path, "params": params}
        try:
            with self.opener.open(request, timeout=15) as response:
                return {"sent": sent, "status": response.status, "answer": json.load(response)}
        except urllib.error.HTTPError as exc:
            try:
                answer = json.load(exc)
            except ValueError:
                answer = None
            exc.close()
            return {"sent": sent, "status": exc.code, "answer": answer}
        except (OSError, http.client.HTTPException, ValueError) as exc:
            # Exception text can contain the signed URL; keep only the failure class.
            return {"sent": sent, "status": None, "answer": None, "failure": type(exc).__name__}


def _terms(client: DemoOrders, symbol: str) -> dict:
    rows = [row for row in client.get("/fapi/v1/exchangeInfo")["symbols"] if row["symbol"] == symbol]
    if len(rows) != 1:
        raise fail(f"Binance Demo Trading lists no unique {symbol}")
    filters = {row["filterType"]: row for row in rows[0]["filters"]}
    return {"market_max": Decimal(filters["MARKET_LOT_SIZE"]["maxQty"]), "lot_max": Decimal(filters["LOT_SIZE"]["maxQty"]),
            "step": Decimal(filters["LOT_SIZE"]["stepSize"]), "tick": Decimal(filters["PRICE_FILTER"]["tickSize"])}


def _round(value: Decimal, tick: Decimal, rounding: str) -> str:
    return format((value / tick).to_integral_value(rounding) * tick, "f")


def _position(client: DemoOrders, symbol: str) -> Decimal:
    return sum((Decimal(row["positionAmt"]) for row in client.get("/fapi/v3/positionRisk", symbol=symbol)), Decimal(0))


def require_ready(client: DemoOrders, symbol: str, quantity: Decimal) -> dict:
    """The quantity is above the market cap, within the limit cap and NOTIONAL_CEILING; the account is in one-way mode
    and holds nothing on the contract."""
    terms = _terms(client, symbol)
    mark = Decimal(client.get("/fapi/v1/premiumIndex", symbol=symbol)["markPrice"])
    if quantity % terms["step"] or not terms["market_max"] < quantity <= terms["lot_max"]:
        raise fail(f"the quantity must be a multiple of {terms['step']} above the market cap {terms['market_max']} "
                   f"and at most {terms['lot_max']}")
    if quantity * mark > NOTIONAL_CEILING:
        raise fail(f"{quantity} {symbol} is {quantity * mark} USDT at the mark, above {NOTIONAL_CEILING}")
    if client.get("/fapi/v1/accountConfig").get("dualSidePosition") is not False:
        raise fail("reduce-only orders need the account in one-way position mode")
    if (_position(client, symbol) or client.get("/fapi/v1/openOrders", symbol=symbol)
            or client.get("/fapi/v1/openAlgoOrders", symbol=symbol)):
        raise fail(f"the account already holds a position or orders on {symbol}")
    return {**terms, "mark": mark}


def run(client: DemoOrders, symbol: str, quantity: Decimal, *, sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic) -> dict:
    terms = require_ready(client, symbol, quantity)
    steps: list[dict] = []
    amount = format(quantity, "f")

    def order(step: str, **params: Any) -> dict:
        answer = client.send("POST", "/fapi/v1/order", {"symbol": symbol, **params})
        steps.append({"step": step, **answer})
        return answer

    def mark() -> Decimal:
        return Decimal(client.get("/fapi/v1/premiumIndex", symbol=symbol)["markPrice"])

    def settled(step: str, answer: dict) -> None:
        """Wait FILL_SECONDS for an accepted order to fill; record its last state."""
        if answer["status"] != 200:
            return
        deadline, found = clock() + FILL_SECONDS, answer["answer"]
        while found.get("status") not in ("FILLED", "CANCELED", "EXPIRED", "REJECTED") and clock() < deadline:
            sleep(POLL_SECONDS)
            found = client.get("/fapi/v1/order", symbol=symbol, orderId=answer["answer"]["orderId"])
        steps.append({"step": step, "order": found})

    def enter(step: str) -> bool:
        price = _round(mark() * (1 + ENTRY_OFFSET), terms["tick"], ROUND_CEILING)
        settled(step, order(step, side="BUY", type="LIMIT", timeInForce="GTC", quantity=amount, price=price))
        held = _position(client, symbol)
        steps.append({"step": step, "position": str(held)})
        return held == quantity

    try:
        held = quantity if enter("entry") else None
        if held is not None:
            settled("market_close", order("market_close", side="SELL", type="MARKET", quantity=amount,
                                          reduceOnly="true"))
            held = _position(client, symbol)
            steps.append({"step": "market_close", "position": str(held)})
            if held == 0:
                held = quantity if enter("entry_again") else None
        for step in ("stop", "trailing_stop"):
            if not held:
                break
            if step == "stop":
                last = Decimal(client.get("/fapi/v1/ticker/price", symbol=symbol)["price"])
                kind = {"type": "STOP_MARKET", "workingType": "CONTRACT_PRICE",
                        "triggerPrice": _round(last - TRIGGER_TICKS * terms["tick"], terms["tick"], ROUND_FLOOR)}
            else:
                kind = {"type": "TRAILING_STOP_MARKET", "workingType": "CONTRACT_PRICE", "callbackRate": CALLBACK_RATE}
            placed = client.send("POST", "/fapi/v1/algoOrder", {
                "algoType": "CONDITIONAL", "symbol": symbol, "side": "SELL", "quantity": amount, "reduceOnly": "true",
                **kind})
            steps.append({"step": step, **placed})
            if placed["status"] == 200:
                steps.append({"step": step + "_trigger", **_triggered(client, symbol, placed["answer"]["algoId"],
                                                                     sleep, clock)})
                held = _position(client, symbol)
                steps.append({"step": step + "_trigger", "position": str(held)})
                if held:  # an untriggered stop leaves no working order beside the next one
                    steps.append({"step": step, **client.send("DELETE", "/fapi/v1/algoOpenOrders", {"symbol": symbol})})
    except Exception as exc:  # the steps sent so far are the evidence: kept, with what stopped them
        steps.append({"step": "failure", **_failure(exc)})
    try:
        _flatten(steps, client, symbol, terms, mark, sleep, clock)
    except Exception as exc:
        steps.append({"step": "cleanup", **_failure(exc)})
    return {"symbol": symbol, "quantity": amount, "terms": _text(terms), "steps": steps}


def require_hedge_ready(client: DemoOrders, symbol: str, quantity: Decimal) -> dict:
    """Three times `quantity`, the largest order sent, is within the market cap and NOTIONAL_CEILING; the account is in
    Hedge mode, as Live requires, and holds nothing on either leg of the contract."""
    terms = _terms(client, symbol)
    mark = Decimal(client.get("/fapi/v1/premiumIndex", symbol=symbol)["markPrice"])
    if quantity <= 0 or quantity % terms["step"] or 3 * quantity > terms["market_max"]:
        raise fail(f"the quantity must be a positive multiple of {terms['step']} with three times it within the market "
                   f"cap {terms['market_max']}")
    if 3 * quantity * mark > NOTIONAL_CEILING:
        raise fail(f"3 x {quantity} {symbol} is {3 * quantity * mark} USDT at the mark, above {NOTIONAL_CEILING}")
    if client.get("/fapi/v1/accountConfig").get("dualSidePosition") is not True:
        raise fail("the hedge-leg probe needs the account in Hedge mode")
    if (any(Decimal(row["positionAmt"]) for row in client.get("/fapi/v3/positionRisk", symbol=symbol))
            or client.get("/fapi/v1/openOrders", symbol=symbol) or client.get("/fapi/v1/openAlgoOrders", symbol=symbol)):
        raise fail(f"the account already holds a position or orders on {symbol}")
    return {**terms, "mark": mark}


def run_hedge(client: DemoOrders, symbol: str, quantity: Decimal, *, sleep: Callable[[float], None] = time.sleep,
              clock: Callable[[], float] = time.monotonic) -> dict:
    """What Binance does in Hedge mode with a closing stop larger than its leg (a SELL of the LONG leg, no
    `reduceOnly`, as rc7 sends one): a LONG leg of twice `quantity` gets a STOP_MARKET for all of it near the price;
    a MARKET SELL then halves the leg; a second STOP_MARKET of three times `quantity` is placed beside the first; the
    first is left to trigger (TRIGGER_SECONDS)."""
    terms = require_hedge_ready(client, symbol, quantity)
    steps: list[dict] = []
    whole, half, beyond = (format(value, "f") for value in (2 * quantity, quantity, 3 * quantity))

    def order(step: str, **params: Any) -> dict:
        answer = client.send("POST", "/fapi/v1/order", {"symbol": symbol, "positionSide": "LONG", **params})
        steps.append({"step": step, **answer})
        if answer["status"] == 200:
            deadline, found = clock() + FILL_SECONDS, answer["answer"]
            while found.get("status") not in ("FILLED", "CANCELED", "EXPIRED", "REJECTED") and clock() < deadline:
                sleep(POLL_SECONDS)
                found = client.get("/fapi/v1/order", symbol=symbol, orderId=answer["answer"]["orderId"])
            steps.append({"step": step, "order": found})
        steps.append({"step": step, "position": str(_position(client, symbol))})
        return answer

    def stop(step: str, amount: str) -> dict:
        last = Decimal(client.get("/fapi/v1/ticker/price", symbol=symbol)["price"])
        placed = client.send("POST", "/fapi/v1/algoOrder", {
            "algoType": "CONDITIONAL", "symbol": symbol, "side": "SELL", "positionSide": "LONG", "quantity": amount,
            "type": "STOP_MARKET", "workingType": "CONTRACT_PRICE",
            "triggerPrice": _round(last - TRIGGER_TICKS * terms["tick"], terms["tick"], ROUND_FLOOR)})
        steps.append({"step": step, **placed})
        return placed

    try:
        mark = Decimal(client.get("/fapi/v1/premiumIndex", symbol=symbol)["markPrice"])
        order("entry", side="BUY", type="LIMIT", timeInForce="GTC", quantity=whole,
              price=_round(mark * (1 + ENTRY_OFFSET), terms["tick"], ROUND_CEILING))
        if _position(client, symbol) == 2 * quantity:
            placed = stop("stop_whole_leg", whole)
            if placed["status"] == 200:
                order("leg_halved", side="SELL", type="MARKET", quantity=half)
                steps.append({"step": "stop_after_halving",
                              "algo": client.get("/fapi/v1/algoOrder", algoId=placed["answer"]["algoId"])})
                beside = stop("stop_beyond_leg", beyond)
                if beside["status"] == 200:
                    steps.append({"step": "stop_beyond_leg", **client.send(
                        "DELETE", "/fapi/v1/algoOrder", {"symbol": symbol, "algoId": beside["answer"]["algoId"]})})
                steps.append({"step": "stop_whole_leg_trigger", **_triggered(
                    client, symbol, placed["answer"]["algoId"], sleep, clock)})
                steps.append({"step": "stop_whole_leg_trigger", "position": str(_position(client, symbol))})
    except Exception as exc:  # the steps sent so far are the evidence: kept, with what stopped them
        steps.append({"step": "failure", **_failure(exc)})
    try:
        _flatten_hedge(steps, client, symbol, terms, sleep, clock)
    except Exception as exc:
        steps.append({"step": "cleanup", **_failure(exc)})
    return {"symbol": symbol, "quantity": half, "kind": "hedge-leg", "terms": _text(terms), "steps": steps}


def _flatten_hedge(steps: list[dict], client: DemoOrders, symbol: str, terms: dict, sleep, clock) -> None:
    """Cancel what is left on the contract and close any LONG leg with SELL limits of that leg."""
    steps.append({"step": "cleanup", **client.send("DELETE", "/fapi/v1/algoOpenOrders", {"symbol": symbol})})
    steps.append({"step": "cleanup", **client.send("DELETE", "/fapi/v1/allOpenOrders", {"symbol": symbol})})
    deadline = clock() + FILL_SECONDS
    held = _position(client, symbol)
    while held > 0 and clock() < deadline:
        price = Decimal(client.get("/fapi/v1/premiumIndex", symbol=symbol)["markPrice"]) * (1 - EXIT_OFFSET)
        steps.append({"step": "cleanup", **client.send("POST", "/fapi/v1/order", {
            "symbol": symbol, "side": "SELL", "positionSide": "LONG", "type": "LIMIT", "timeInForce": "IOC",
            "quantity": format(held, "f"), "price": _round(price, terms["tick"], ROUND_FLOOR)})})
        sleep(POLL_SECONDS)
        held = _position(client, symbol)
    steps.append({"step": "cleanup", "position": str(held)})

def _failure(exc: Exception) -> dict:
    """A refusal's code and message (already cleared of signed URLs and keys), else only the exception's class."""
    if isinstance(exc, LiveRefusal):
        return {"failure": {"code": exc.code, "message": exc.message}}
    return {"failure": {"error": type(exc).__name__}}


def _triggered(client: DemoOrders, symbol: str, algo_id: int, sleep, clock) -> dict:
    """The stop's state once it leaves NEW (or after TRIGGER_SECONDS) and the order it triggered, if any."""
    deadline = clock() + TRIGGER_SECONDS
    found = client.get("/fapi/v1/algoOrder", algoId=algo_id)
    while found.get("algoStatus") == "NEW" and clock() < deadline:
        sleep(POLL_SECONDS)
        found = client.get("/fapi/v1/algoOrder", algoId=algo_id)
    result: dict = {"algo": found}
    if found.get("actualOrderId") not in (None, ""):
        deadline = clock() + FILL_SECONDS
        actual = client.get("/fapi/v1/order", symbol=symbol, orderId=found["actualOrderId"])
        while actual.get("status") not in ("FILLED", "CANCELED", "EXPIRED", "REJECTED") and clock() < deadline:
            sleep(POLL_SECONDS)
            actual = client.get("/fapi/v1/order", symbol=symbol, orderId=found["actualOrderId"])
        result["order"] = actual
    return result


def _flatten(steps: list[dict], client: DemoOrders, symbol: str, terms: dict, mark, sleep, clock) -> None:
    """Cancel what is left on the contract and close any position with reduce-only limits (the limit cap applies),
    recording each step in `steps` as it is sent."""
    steps.append({"step": "cleanup", **client.send("DELETE", "/fapi/v1/algoOpenOrders", {"symbol": symbol})})
    steps.append({"step": "cleanup", **client.send("DELETE", "/fapi/v1/allOpenOrders", {"symbol": symbol})})
    deadline = clock() + FILL_SECONDS
    held = _position(client, symbol)
    while held and clock() < deadline:
        side = "SELL" if held > 0 else "BUY"
        price = mark() * (1 - EXIT_OFFSET if held > 0 else 1 + EXIT_OFFSET)
        steps.append({"step": "cleanup", **client.send("POST", "/fapi/v1/order", {
            "symbol": symbol, "side": side, "type": "LIMIT", "timeInForce": "IOC", "quantity": format(abs(held), "f"),
            "price": _round(price, terms["tick"], ROUND_FLOOR if held > 0 else ROUND_CEILING), "reduceOnly": "true"})})
        sleep(POLL_SECONDS)
        held = _position(client, symbol)
    steps.append({"step": "cleanup", "position": str(held)})


def _text(terms: dict) -> dict:
    return {name: str(value) for name, value in terms.items()}


def probe(file: Path, environment: str, symbol: str, quantity: str, kind: str = "market-cap") -> dict:
    """The probe in the Demo-only control whose snapshot is `file`, under its account lock, with its selected Demo
    key: LIVE_DEMO_ONLY for any other environment or a release host's control."""
    from live import authority, credentials, runs, state
    if environment != "demo":
        raise state.fail("LIVE_DEMO_ONLY", "the order probe trades only Binance Demo Trading")
    try:
        amount = Decimal(quantity)
        if not amount.is_finite():
            raise ArithmeticError
    except ArithmeticError:
        raise fail("name the quantity as a decimal number") from None
    scope = authority.local(file, None)
    with scope.mutation() as root:
        if runs.active_run(root) is not None:
            raise fail("a Demo run holds the account")
        selected = [row["credential_ref"] for row in credentials.listing_locked(root)["demo"]
                    if row["selected"] and row["available"]]
        if len(selected) != 1:
            raise state.fail("LIVE_CREDENTIAL_UNAVAILABLE", "this control has no selected Demo key")
        key = read_credentials(credentials.prepare_path_locked(root, "demo", selected[0]))
        return {**(run_hedge if kind == "hedge-leg" else run)(DemoOrders(key), symbol, amount),
                "note": "A Demo result is no evidence that Live and the replay agree."}
