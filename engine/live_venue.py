"""Private, GET-only Binance USD-M admission observations.

Orders, balances and positions remain owned by Binance and Nautilus. This client reads the account at
admission, for each entry, for the venue comparisons (engine.live_connection), a held start's reads
(engine.live_held) and the drawdown brake (engine.live_brake); it cannot place orders or change account settings.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
import contextlib
import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import stat
import time
from collections.abc import Mapping
import urllib.error
import urllib.parse
import urllib.request

from engine import binance_ban, rest_pace
from engine.contract_terms import terms_changed, venue_inactive, venue_terms
from engine.live_errors import EntryRefusal, LiveRefusal as Refusal

CLOCK_AHEAD_MS = 1000  # The venue's own limit.
CLOCK_BEHIND_MS = 2500  # Half of the 5000 ms recvWindow that native requests use, leaving the rest for transit.
# A read that fails for a passing reason (429, a 5xx, a dropped connection) is sent again, at most READ_ATTEMPTS
# times in all: after Binance's Retry-After on a 429 (one second without it), else after 1 s, then 2 s. No read is sent
# before the end a 418 or 429 gave (engine.binance_ban): one past RETRY_AFTER_LIMIT_SECONDS, a ban (418) or any other
# 4xx is refused at once.
READ_ATTEMPTS = 3
RETRY_AFTER_LIMIT_SECONDS = 5
USED_HEADER = "X-MBX-USED-WEIGHT-1M"  # on Binance's answers: the IP's weight in Binance's current minute, every process's
WEIGHT_CAP = 2400  # past it Binance refuses every request of the IP, closes and stops too
# What an entry's read leaves of it (BinanceReadOnly.crowded): Nautilus's own checks of two runs (340 a minute each,
# engine.rest_pace) from the last report to the minute's end, what else may have come since: another run's entry read
# and a comparison of each run (120), and the two reads of a run that stops (240).
CHECKS_PER_MINUTE, UNREPORTED = 2 * 340, 610
# A run alone on its IP leaves nothing more (BinanceReadOnly.heard). What Binance counts beside this process's own reads is
# then Nautilus's: 80 every OPEN_CHECK_SECONDS (engine.live_node) and up to 25. Another Live run, idle too, adds as much
# again: from second 42 on the two send at least 320, one alone at most 265 until second 54.
ALONE_SECOND, ALONE_WEIGHT = 42, 300
# While a start reads the commissions its own Nautilus sends nothing yet: what is counted beside its reads is another's, 160
# or more by second 42 from an idle run, or its own read counted on the minute's other side.
ALONE_STARTING = 80
ENTRY_WEIGHT = 125  # an entry's snapshot (117), clock (3) and native refresh (5)
MANIFEST_FORMAT = "live-run-6"  # one definition: the host writes it, the runner's image refuses any other
# Each Live environment's Binance USD-M hosts (the manifest's config.environment): REST and the public streams. "demo" is
# Binance Demo Trading, its own account, keys, order book, prices and funding. It publishes no /futures/data, so a run
# reads its metrics and index klines from production in either environment (engine.metrics, engine.index_read).
VENUES = {"live": {"rest": "https://fapi.binance.com", "stream": "fstream.binance.com"},
          "demo": {"rest": "https://demo-fapi.binance.com", "stream": "demo-fstream.binance.com"}}


@dataclass(frozen=True)
class Credentials:
    api_key: str = field(repr=False)
    api_secret: str = field(repr=False)

    @property
    def binding(self) -> str:
        """Same-key binding, not a claim that different keys identify different accounts."""
        return hashlib.sha256(self.api_key.encode()).hexdigest()


def read_credentials(path: Path) -> Credentials:
    """Only a private regular JSON file; no environment fallback or secret in an error."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            mode = os.fstat(stream.fileno())
            if not stat.S_ISREG(mode.st_mode) or mode.st_mode & 0o077:
                raise ValueError
            data = json.loads(stream.read(16385))
        if set(data) != {"api_key", "api_secret"} or any(
                not isinstance(value, str) or not value or value != value.strip() for value in data.values()):
            raise ValueError
        return Credentials(**data)
    except (OSError, ValueError, TypeError) as exc:
        raise Refusal("LIVE_CREDENTIAL_FILE", "Live needs a private regular credential file (mode 0600)") from exc


class _Passing(Exception):
    """A read failure another attempt may not meet."""


def not_found(error) -> bool:
    """Whether a refused order query is Binance's own "Order does not exist." (-2013)."""
    try:
        return json.load(error).get("code") == -2013
    except (OSError, ValueError, AttributeError, http.client.HTTPException):
        return False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class BinanceReadOnly:
    """A fixed Binance origin (ORIGIN, or an environment's VENUES REST host) and allowlisted GET paths; no write
    method exists."""

    ORIGIN = VENUES["live"]["rest"]
    TIME = "/fapi/v1/time"
    PUBLIC = frozenset({TIME, "/fapi/v1/exchangeInfo", "/fapi/v1/premiumIndex"})
    PRIVATE = frozenset({"/fapi/v2/account", "/fapi/v1/accountConfig", "/fapi/v1/symbolConfig",
                         "/fapi/v3/positionRisk", "/fapi/v1/openOrders", "/fapi/v1/openAlgoOrders",
                         "/fapi/v1/commissionRate", "/fapi/v1/allOrders",
                         "/fapi/v1/userTrades", "/fapi/v1/allAlgoOrders"})
    ORDER = frozenset({"/fapi/v1/order", "/fapi/v1/algoOrder"})  # private too, read by holds_none alone; one Binance does not know reads as None

    used, reported, resets = 0, 0.0, 0.0  # the weight Binance last reported, when, and that minute's end
    alone = False  # whether no other run was seen on the IP; until it is known, one may be there
    starting = False  # the commissions are being read: this run's Nautilus is not up
    failures = 0  # attempts that failed for a passing reason; of the class, as these: live.prices' reader has its own constructor

    def __init__(self, credentials: Credentials, *, origin: str | None = None, proxy_url: str | None = None):
        self.credentials = credentials
        self.origin = origin or self.ORIGIN
        proxy = {"https": proxy_url} if proxy_url else {}
        self.opener = urllib.request.build_opener(_NoRedirect(), urllib.request.ProxyHandler(proxy))
        self.commission: dict[str, dict] = {}  # each contract's, read once a process (snapshot)

    def get(self, path: str, *, brake: bool = False, **params):
        if path not in self.PUBLIC | self.PRIVATE:
            raise Refusal("LIVE_READ_PATH", "the account observer only accepts declared GET endpoints")
        return self._read(path, params, brake)

    def _read(self, path: str, params: dict, brake: bool = False):
        failure = "not sent: a ban's end is past the retry limit"
        for attempt in range(1, READ_ATTEMPTS + 1):
            if (banned := binance_ban.left(self.origin)) > RETRY_AFTER_LIMIT_SECONDS:
                break
            if banned:
                time.sleep(banned)
            try:
                return self._get_once(path, params, brake)
            except _Passing as passing:
                failure = str(passing)
                self.failures += 1
                if attempt < READ_ATTEMPTS and not binance_ban.left(self.origin):
                    time.sleep(attempt)
        raise Refusal("LIVE_ACCOUNT_UNAVAILABLE", f"Binance GET {path} {failure}")

    def _get_once(self, path: str, params: dict, brake: bool = False):
        """One signed (when private) GET; a failure worth another attempt raises _Passing."""
        headers = {}
        # Binance's weight of the read, within its minute; before the venue's time a signed read carries
        rest_pace.take(self.origin + path + "?" + urllib.parse.urlencode(params), account=True, brake=brake)
        private = path in self.PRIVATE | self.ORDER
        if private:
            params = {**params, "timestamp": self.server_time(brake=brake), "recvWindow": 5000}
            headers["X-MBX-APIKEY"] = self.credentials.api_key
        query = urllib.parse.urlencode(params)
        if private:
            signature = hmac.new(self.credentials.api_secret.encode(), query.encode(), hashlib.sha256).hexdigest()
            query += "&signature=" + signature
        request = urllib.request.Request(self.origin + path + ("?" + query if query else ""),
                                         headers=headers, method="GET")
        try:
            with self.opener.open(request, timeout=15) as response:
                if USED_HEADER in response.headers:
                    self.heard(int(response.headers[USED_HEADER]))
                return json.load(response)
        except urllib.error.HTTPError as exc:
            status, retry_after = exc.code, exc.headers.get("Retry-After") if exc.headers is not None else None
            unknown = status == 400 and path in self.ORDER and not_found(exc)
            exc.close()
            if unknown:
                return None
            binance_ban.record(self.origin, status, retry_after)
            if status == 429:
                raise _Passing(f"returned HTTP 429 (Retry-After {retry_after})") from None
            if status >= 500:
                raise _Passing(f"returned HTTP {status}") from None
            raise Refusal("LIVE_ACCOUNT_UNAVAILABLE", f"Binance GET {path} returned HTTP {status}") from None
        except (OSError, http.client.HTTPException) as exc:
            # Exception text can contain signed URLs; retain only the failure class.
            raise _Passing(f"failed ({type(exc).__name__})") from None
        except ValueError as exc:
            raise Refusal("LIVE_ACCOUNT_UNAVAILABLE", f"Binance GET {path} failed ({type(exc).__name__})") from None

    def holds_none(self, symbol: str, client_id: str, conditional: bool, sent_ms: int) -> bool:
        """Whether Binance says that it knows no order of this client ID: asked by the ID, and not in the contract's orders since
        a minute before it was sent. A full page of those may leave some out: refused, as any partial read."""
        names = [("/fapi/v1/order", "origClientOrderId", "/fapi/v1/allOrders", "clientOrderId")]
        if conditional:
            names.append(("/fapi/v1/algoOrder", "clientAlgoId", "/fapi/v1/allAlgoOrders", "clientAlgoId"))
        for one, asked, every, named in names:
            if self._read(one, {"symbol": symbol, asked: client_id}) is not None:
                return False
            rows = self.get(every, symbol=symbol, startTime=sent_ms - 60_000, limit=1000)
            if not isinstance(rows, list) or len(rows) >= 1000 or any(not row.get(named) for row in rows):
                raise Refusal("LIVE_ACCOUNT_RESPONSE", "the venue did not supply the contract's whole order list")
            if any(row[named] == client_id for row in rows):
                return False
        return True

    def server_time(self, *, brake: bool = False):
        """The venue's time. An answer that carries none (an error object sent with HTTP 200) is an incomplete
        response, a refusal like every other unusable read, not a KeyError the callers do not expect."""
        answer = self.get(self.TIME, brake=brake)
        try:
            self.resets = time.monotonic() + 60 - answer["serverTime"] % 60_000 / 1000
            return answer["serverTime"]
        except (KeyError, TypeError) as exc:
            raise Refusal("LIVE_ACCOUNT_RESPONSE", "the venue did not supply a usable server time") from exc

    def clock(self) -> list[dict]:
        """Signed reads here carry the venue's time, which would hide an offset native requests can still suffer.

        Each read is a fresh connection, so one stall must not read as an offset: see require_clock.
        """
        samples = []
        for _ in range(3):
            sent_ns = time.time_ns()
            server_ms = self.server_time()
            samples.append({"sent_ns": sent_ns, "server_ms": server_ms, "received_ns": time.time_ns()})
        return samples

    def wallet(self, *, brake: bool = True) -> dict:
        """The account alone: all the drawdown `brake` reads, so it pays for no order or per-contract read (#3982); else a
        snapshot's first read."""
        return {**moment(), "credential_binding": self.credentials.binding,
                "account": self.get("/fapi/v2/account", brake=brake)}

    def weight(self, symbols: list[str], *, fees: bool = False, wallet: bool = False, settlements: int = 0) -> int:
        """Binance's weight of a snapshot's reads (of wallet()'s, with `wallet`; and of `settlements` contracts' orders
        and each leg's trades, engine.live_settlement.read); each signed read first reads the venue's time (weight 1)."""
        reads = [("/fapi/v2/account", False)]
        if not wallet:
            reads += [(path, False) for path in ("/fapi/v1/accountConfig", "/fapi/v1/openAlgoOrders",
                                                 "/fapi/v1/openOrders", "/fapi/v3/positionRisk",
                                                 "/fapi/v1/exchangeInfo", "/fapi/v1/symbolConfig",
                                                 "/fapi/v1/premiumIndex")]
            reads += [("/fapi/v1/commissionRate", True)] * sum(fees and symbol not in self.commission
                                                               for symbol in symbols)
        reads += [("/fapi/v1/allOrders", True), *[("/fapi/v1/userTrades", True)] * 2] * settlements
        return sum(rest_pace.weight(path, symbol) + (path in self.PRIVATE) for path, symbol in reads)

    def wait_room(self, symbols: list[str], *, fees: bool = False, clock: bool = False, wallet: bool = False,
                  settlements: int = 0, orders: int = 0) -> None:
        """Wait until Binance's minute has room for an observation's reads (engine.live_observation): a snapshot's, or
        wallet()'s, clock()'s three with `clock`, and holds_none's for `orders` (each two signed reads, one of 5). Its reads then wait no more."""
        rest_pace.room(self.origin, self.weight(symbols, fees=fees, wallet=wallet, settlements=settlements)
                       + 3 * clock + 8 * orders, brake=wallet)

    def heard(self, used: int) -> None:
        """Keep the weight Binance reports, and judge by it whether this run is alone on its IP (#6758)."""
        self.used, self.reported = used, time.monotonic()
        second = self.reported - (self.resets - 60)
        if not 0 <= second < 60:
            return  # the minute's end is not known yet
        others = used - rest_pace.spent(self.origin, self.resets - 60)
        if others > (ALONE_STARTING if self.starting else 80 * (second // 18 + 1) + 25):
            self.alone = False
        elif second >= ALONE_SECOND and others <= ALONE_WEIGHT:
            self.alone = True

    def crowded(self, units: int = ENTRY_WEIGHT) -> float:
        """Seconds until Binance's next minute if the weight it last reported for the IP, another run's and Nautilus's included,
        leaves no room for `units` in this one; else 0, as for a run alone on its IP, whose own pace is enough (#6758). It
        asks nothing: every signed read reports both."""
        left = self.resets - time.monotonic()
        checks = CHECKS_PER_MINUTE * (self.resets - self.reported) / 60
        return left if left > 0 and not self.alone and self.used + units + UNREPORTED + checks > WEIGHT_CAP else 0.0

    def snapshot(self, symbols: list[str], *, fees: bool = False) -> dict:
        """Actual account state and instrument filters, never simulated starting capital. Every contract's settings and
        mark come in one read each, so a snapshot weighs the same (117) for one contract or hundreds (#4682). With
        `fees`, each contract's commission too (weight 20 a contract): read once a process, at the start's read of one that
        will trade (engine.live), before that read's account (observed_ns); its observations record it (live/compare.py),
        an entry's, a comparison's or a held start's do not need it. The account's reads wait for room for all of them first, never between."""
        unread = [symbol for symbol in symbols if symbol not in self.commission] if fees else []
        rest_pace.room(self.origin, self.weight(symbols, fees=fees))
        self.starting = bool(unread)
        for symbol in unread:
            if (early := self.crowded(21) - (60 - ALONE_SECOND)) > 0:  # no answer would come late enough to tell that it is alone
                time.sleep(early)
                with contextlib.suppress(Refusal):  # another run filled the minute meanwhile: not known still
                    self.server_time()
            time.sleep(self.crowded(21))
            self.commission[symbol] = self.get("/fapi/v1/commissionRate", symbol=symbol)
        self.starting = False
        if unread:  # many contracts' commissions take minutes and may have left no room for the account
            rest_pace.room(self.origin, self.weight(symbols))
        snapshot = self.wallet(brake=False)
        config = self.get("/fapi/v1/accountConfig")
        # Conditional orders, then orders, then positions: whatever triggers or fills between two reads shows up
        # in the later one, so an account that was not flat can never read as flat.
        algos = self.get("/fapi/v1/openAlgoOrders")
        orders = self.get("/fapi/v1/openOrders")
        positions = self.get("/fapi/v3/positionRisk")
        exchange = self.get("/fapi/v1/exchangeInfo")
        settings = self.get("/fapi/v1/symbolConfig")
        marks = self.get("/fapi/v1/premiumIndex")
        terms = {}
        for symbol in symbols:
            try:
                rows = [row for row in exchange["symbols"] if row["symbol"] == symbol]
                config_rows = [row for row in settings if row["symbol"] == symbol]
                mark_rows = [row for row in marks if row["symbol"] == symbol]
            except (KeyError, TypeError) as exc:
                raise Refusal("LIVE_ACCOUNT_RESPONSE", "the venue did not supply a complete instrument list, "
                                                       "settings or marks") from exc
            if len(rows) != 1:
                raise Refusal("LIVE_INSTRUMENT_UNKNOWN", f"Binance has no unique USD-M instrument {symbol}")
            if len(mark_rows) != 1:
                raise Refusal("LIVE_ACCOUNT_RESPONSE", f"the venue did not supply a unique mark price of {symbol}")
            # Settings as Binance answers a read for this contract alone: require_account_mode wants exactly one row.
            terms[symbol] = {"instrument": rows[0], "config": config_rows, "mark": mark_rows[0]}
            if fees:
                terms[symbol]["commission"] = self.commission[symbol]
        return {**snapshot, "config": config, "positions": positions, "orders": orders, "algo_orders": algos,
                "symbols": terms}


def moment() -> dict:
    """Now, on the system clock and on the monotonic one, which cannot be set back but may stand still while the host
    sleeps. The monotonic value means something in this process alone: engine.live_records.keep leaves it out."""
    return {"observed_ns": time.time_ns(), "monotonic_ns": time.monotonic_ns()}


def require_clock(snapshot: dict) -> int:
    """The venue accepts timestamp < serverTime + 1000 and serverTime - timestamp <= recvWindow. Only bounds are
    knowable: the venue stamped its time between sending and receiving, so each sample caps the offset and the
    tightest cap holds. Returns the most milliseconds this clock can be behind."""
    try:
        samples = snapshot["clock"]
        ahead_ms = min(row["received_ns"] // 1_000_000 - int(row["server_ms"]) for row in samples)
        behind_ms = min(int(row["server_ms"]) - row["sent_ns"] // 1_000_000 for row in samples)
    except (KeyError, TypeError, ValueError) as exc:
        raise Refusal("LIVE_ACCOUNT_RESPONSE", "the venue did not supply a usable server time") from exc
    if ahead_ms >= CLOCK_AHEAD_MS or behind_ms >= CLOCK_BEHIND_MS:
        raise Refusal("LIVE_CLOCK", f"this clock is up to {ahead_ms} ms ahead of or {behind_ms} ms behind Binance; "
                                    f"the limits are {CLOCK_AHEAD_MS} and {CLOCK_BEHIND_MS}")
    return max(behind_ms, 0)


def flat(snapshot: dict) -> bool:
    """Whether the account holds no position and no open or conditional order."""
    try:
        held = any(Decimal(row["positionAmt"]) != 0 for row in snapshot["positions"])
        working = bool(snapshot["orders"] or snapshot["algo_orders"])
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        raise Refusal("LIVE_ACCOUNT_RESPONSE", "the venue did not supply complete position/order observations") from exc
    return not (held or working)


def require_flat(snapshot: dict) -> None:
    """First arming never claims pre-existing positions or orders as strategy-owned."""
    if not flat(snapshot):
        raise Refusal("LIVE_ACCOUNT_NOT_FLAT", "new Live execution requires no account positions or open orders")


def require_own_symbol(snapshot: dict, manifest: dict) -> None:
    """A later entry may join the run's own positions and orders, but never exposure on a symbol outside the run."""
    symbols = set(manifest["symbols"])
    try:
        foreign = (any(Decimal(row["positionAmt"]) != 0 and row["symbol"] not in symbols for row in snapshot["positions"])
                   or any(row["symbol"] not in symbols for row in (*snapshot["orders"], *snapshot["algo_orders"])))
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        raise Refusal("LIVE_ACCOUNT_RESPONSE", "the venue did not supply complete position/order observations") from exc
    if foreign:
        raise Refusal("LIVE_ACCOUNT_NOT_FLAT", "an entry requires no position or open order on a symbol outside the run")


def require_account_mode(snapshot: dict, manifest: dict, *, answered: dict | None = None) -> None:
    """Check current account identity and modes without requiring funds or a flat account.

    Reconciliation can observe existing exposure and losses even when new trading is
    disabled. This check never changes venue leverage or margin settings.

    The read must be at most 30 s old on both clocks of `moment`: a system clock set back since does not refuse a fresh
    read (#6693), and the system clock counts a host's sleep. Its age counts from its first request, or from `answered`,
    when its last one was answered, which does not bound how old its positions are. Only a start again passes `answered`: its requests'
    bounded retries alone can outlast the limit, and the connected start reads the account again before a source
    command is admitted or a held start withdraws anything (engine.live_commands.verify_connected_account).
    """
    try:
        read, now = snapshot if answered is None else answered, moment()
        if max(now[clock] - read[clock] for clock in now) > 30_000_000_000:
            raise Refusal("LIVE_OBSERVATION_STALE", "account checks require a fresh account observation")
        if snapshot["credential_binding"] != manifest["credential_binding"]:
            raise Refusal("LIVE_ACCOUNT_BINDING", "this run is bound to another credential identity")
        mode = snapshot["config"]
        if mode["dualSidePosition"] is not True or mode["multiAssetsMargin"] is not True:
            raise Refusal("LIVE_ACCOUNT_MODE", "the trial requires hedge and multi-assets mode")
        declared = int(manifest["config"]["leverage"])
        for symbol in manifest["symbols"]:  # each contract's own settings (the user, 2026-11-13)
            settings = snapshot["symbols"][symbol]["config"]
            if len(settings) != 1 or settings[0]["symbol"] != symbol \
                    or settings[0]["marginType"] != "CROSSED" or int(settings[0]["leverage"]) != declared \
                    or settings[0]["isAutoAddMargin"] is not False:
                raise Refusal("LIVE_MARGIN_MODE", f"the trial requires cross margin, the declared leverage {declared} "
                                                  f"and automatic margin addition off on {symbol}")
    except Refusal:
        raise
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        raise Refusal("LIVE_ACCOUNT_RESPONSE", "complete account identity and mode observations are required") from exc


# Live also measures engine.order_rules.ENTRY_EQUITY_MULTIPLE against the account observation taken for each entry
# (custody: the native portfolio's equity is checked too). Each entry repeats admission with flat=False: the account
# may hold the run's own positions and orders. Its equity is replay's (engine.live_brake.equity: USDT wallet plus its
# unrealized result) and its cash floor reads the wallet alone: Binance's available balance subtracts the run's own
# initial margin, so neither may shrink with the run's own positions (issue #4211). The budget stays a cash floor.


def require_admission(snapshot: dict, manifest: dict, budget: Decimal | None, *, flat: bool = True,
                      symbols: list[str] | None = None, first: Decimal | None = None,
                      terms: Mapping[str, dict] | None = None) -> Decimal:
    """Admit a fresh USDT-funded trial without converting other collateral to cash; return the snapshot's USDT equity
    (wallet plus its unrealized result, as replay's equity), the base of the entry limit. `budget` is the run's cash
    floor (engine.live_brake: a share of the USDT wallet at its first arming): the USDT wallet must cover it, and so
    must the available balance of a flat account. The account must be flat when the run starts (`flat`); a later
    entry may join the run's own positions and orders (user, 2026-11-11), whose margin the available balance
    subtracts, so a later entry's floor reads the wallet alone. `symbols` are the contracts
    whose status, terms and minimum size are checked: every contract of the run by default, an entry's own for an
    entry (the user, 2026-11-13). `first` is the USDT wallet of the run's first arming: a refusal on the floor names
    what is gone since. `terms` are the terms each contract is held to: the market's at the run's market day by default,
    which it traded on when it was armed, or those a start has loaded (engine.contract_terms.loaded_terms).
    The floor and a contract's minimum size are refused last (EntryRefusal), once nothing else is found: they cost
    a running run its entry alone."""
    from engine.order_rules import ENTRY_EQUITY_MULTIPLE  # Nautilus: only the runner admits, the control never
    require_account_mode(snapshot, manifest)
    try:
        if snapshot["config"]["canTrade"] is not True:
            raise Refusal("LIVE_ACCOUNT_MODE", "fresh arming requires trading enabled")
        if budget is None or not budget.is_finite() or not budget > 0:
            raise Refusal("LIVE_BUDGET", "the run requires a positive cash floor (85% of the USDT wallet)")
        assets = snapshot["account"]["assets"]
        names = set()
        usdt = None
        for row in assets:
            name = row["asset"]
            if not isinstance(name, str) or not name or name != name.strip() or name in names:
                raise Refusal("LIVE_ACCOUNT_RESPONSE", "v2 assets require unique nonempty asset names")
            names.add(name)
            wallet = Decimal(row["walletBalance"])
            if not wallet.is_finite():
                raise Refusal("LIVE_ACCOUNT_RESPONSE", f"the venue did not report a finite {name} wallet balance")
            if wallet < 0:
                raise Refusal("LIVE_FUNDS", "fresh arming requires nonnegative wallet balances for every asset")
            if name == "USDT":
                usdt = row
        if usdt is None:
            raise Refusal("LIVE_FUNDS", "the venue did not report USDT cash for the declared trial budget")
        wallet = Decimal(usdt["walletBalance"])
        available = Decimal(usdt["availableBalance"])
        if not available.is_finite():
            raise Refusal("LIVE_ACCOUNT_RESPONSE", "the venue did not report a finite USDT available balance")
        if usdt["marginAvailable"] is not True:
            raise Refusal("LIVE_ACCOUNT_MODE", "the venue does not report USDT as usable margin (marginAvailable)")
        equity = wallet + Decimal(usdt["unrealizedProfit"])
        if not equity.is_finite():
            raise Refusal("LIVE_ACCOUNT_RESPONSE", "the venue did not report a finite USDT unrealized result")
        small, cash = None, min(wallet, available) if flat else wallet
        if cash < budget:
            gone = f"; the wallet is down {first - wallet} USDT since the run's first arming with {first}" \
                if first is not None and wallet < first else ""
            small = EntryRefusal("LIVE_FUNDS", "entry_wallet_low", f"the run's cash floor, {budget} USDT, exceeds the USDT wallet, {wallet}"
                                 + (f", or its available balance, {available}" if flat else "") + gone, equity)
        for symbol in manifest["symbols"] if symbols is None else symbols:
            details = snapshot["symbols"][symbol]
            row = details["instrument"]
            if venue_inactive(row):
                raise Refusal("LIVE_INSTRUMENT", f"the trial requires an active USDT-margined perpetual ({symbol})")
            filters = {item["filterType"]: item for item in row["filters"]}
            changed = terms_changed(manifest["market"]["terms"][symbol], venue_terms(row)) if terms is None else \
                terms_changed(terms[symbol], venue_terms(row), "loaded")
            if changed:
                held = f"the market's at {manifest['market']['market_day']}" if terms is None else "those this start loaded"
                raise Refusal("TERMS_CHANGED", f"the venue's terms of {symbol} differ from {held}: {'; '.join(changed)}")
            minimum = Decimal(filters["MIN_NOTIONAL"]["notional"])
            mark = Decimal(details["mark"]["markPrice"])
            lot = Decimal(filters["LOT_SIZE"]["minQty"])
            if not mark.is_finite() or mark <= 0:
                raise Refusal("LIVE_ACCOUNT_RESPONSE", f"the venue did not report a positive mark price of {symbol}")
            if max(minimum, lot * mark) > ENTRY_EQUITY_MULTIPLE * equity:
                small = small if flat and small else EntryRefusal(
                    "LIVE_MINIMUM_SIZE", "entry_minimum_too_large",
                    f"the venue minimum of {symbol} exceeds the entry limit of 3 times USDT equity", equity)
        if flat:
            require_flat(snapshot)
        else:
            require_own_symbol(snapshot, manifest)
        if small:
            raise small
        return equity
    except Refusal:
        raise
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        raise Refusal("LIVE_ACCOUNT_RESPONSE", "complete account, mode and instrument observations are required") from exc


# A replay backs a Live run when its starting balance is within this share of the USDT wallet (R2, user 2026-11-12).
EVIDENCE_TOLERANCE = Decimal("0.1")


def require_evidence(snapshot: dict, manifest: dict) -> dict:
    """The replay (live.runs.prepare_locked recorded each one of this source, on these instruments, on bars, by the
    same replay code as this image) that started nearest the USDT wallet the venue reports now, within
    EVIDENCE_TOLERANCE of it. A run prepared with none was only ever to check the account: LIVE_EVIDENCE_MISSING."""
    if not manifest["evidence"]:
        raise Refusal("LIVE_EVIDENCE_MISSING", "no replay at this run's leverage backs it; the account check read the "
                                               "wallet, which a replay of the candidate must start near; prepare a new run "
                                               "after it")
    try:
        wallet = Decimal(next(row["walletBalance"] for row in snapshot["account"]["assets"] if row["asset"] == "USDT"))
        if not wallet.is_finite() or wallet <= 0:
            raise ValueError
        found = min(manifest["evidence"], key=lambda item: abs(Decimal(item["starting_balance_usdt"]) - wallet),
                    default=None)
    except (StopIteration, KeyError, TypeError, ValueError, ArithmeticError) as exc:
        raise Refusal("LIVE_ACCOUNT_RESPONSE", "a complete USDT wallet observation is required") from exc
    if found is None or abs(Decimal(found["starting_balance_usdt"]) - wallet) > EVIDENCE_TOLERANCE * wallet:
        nearest = "none" if found is None else found["starting_balance_usdt"]
        raise Refusal("LIVE_EVIDENCE_BALANCE", f"no replay of this source started within {EVIDENCE_TOLERANCE:%} of "
                                               f"the USDT wallet {wallet} (nearest: {nearest}); replay it at the wallet")
    return found


def venue_legs(snapshot: dict) -> dict[tuple[str, str], Decimal]:
    """Binance's position on each contract and Hedge side that holds one; another side, or a row that cannot be
    judged, raises KeyError, TypeError, ValueError or ArithmeticError."""
    legs: dict[tuple[str, str], Decimal] = {}
    for row in snapshot["positions"]:
        amount, side = abs(Decimal(row["positionAmt"])), row["positionSide"]
        if amount:
            leg = (row["symbol"], {"LONG": "LONG", "SHORT": "SHORT"}[side])
            legs[leg] = legs.get(leg, Decimal(0)) + amount
    return legs
