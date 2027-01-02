"""Live admission's replay at the wallet (user 2026-11-29, "Keep gates, add buttons"; docs/plans/stored-fields.zh.md,
Live 运行清单).

A run starts only near a replay of its source on its own contracts (engine.live_venue.require_evidence: within 10% of the
USDT wallet), and a sealed run starts at the research balance, a pool's on contracts some of which Binance has since
delisted. So the serving control replays one itself when the page asks: the newest passed sealed run of the source, in
either execution environment, at Live's leverage (`base`), over its own window with its own warm-up and tracks
(replay.reproduce.stored_runner_argv) but always in the bars environment (#7050), on Live's contracts at the market's
latest day, whose terms Live trades on, from the wallet an account check read, on Live's execution image. A contract that only listed after the window has
no bar there and takes no part (market.listed_later). Only a candidate its line's closing test judged passing
is replayed, so the window is one its own research or closing test ran, and no other (owner, 2026-12-27, #6508); a closed
line stays closed and its trial counts as they were, since no trial is written. The replay says that this image trades
these contracts from this wallet; it is no reading to change the strategy or choose another one by. It runs in a child
container of the control's own image (`live wallet-replay`, `replay_one`, under the root's wallet-replay.lock in
wallet-replay-tmp/), as the Paper comparison does, and passes when the replay's audit does
(replay.unrecorded.replay_unrecorded).

Nothing is stored: the control holds each attempt, passed or not, in memory (`WalletReplays`) and the page shows them;
a restart loses them. Preparation reads the passed ones through the serving control's evidence view (`ask`) and
records each as the evidence entry {trial_id: the sealed run, starting_balance_usdt: the wallet, image_ref: the
execution image} (live.dossier.evidence), which it accepts only for a passed sealed run of the source at that leverage.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from decimal import Decimal, InvalidOperation
import http.client
import json
from pathlib import Path
import subprocess
import threading

from engine.live_errors import LiveRefusal
from ledger import db
from live import admission, configuration, daily, reconcile, state
from shared.errors import Refusal

TMP = "wallet-replay-tmp"
LOCK = "wallet-replay.lock"
MAX_ATTEMPTS = 8  # attempts kept per key, the newest last

# A source hash, the contracts in the run's order and the leverage. No research commit: a sealed run never changes, and
# preparation checks the run again at its own commit (live.dossier.evidence).
Key = tuple[str, tuple[str, ...], str]


def balance(text: str) -> str:
    """A wallet balance as a replay's starting balance: a positive USDT amount to the cent, normalized."""
    try:
        value = Decimal(text)
    except (InvalidOperation, TypeError):
        raise configuration.fail() from None
    if not value.is_finite() or value <= 0 or value > Decimal("1e12") or value != value.quantize(Decimal("0.01")):
        raise configuration.fail()
    return format(value.normalize(), "f")


def base(reader: db.ReadConnection, source_sha256: str, leverage: str) -> int | None:
    """The trial a replay at the wallet re-scales: the newest (by its window's end) passed sealed run of this source,
    research or closing test, in either execution environment (owner, 2027-01-02, #7050), whose effective
    configuration's leverage is `leverage`; None without one."""
    from ledger import execution
    runs = [trial_id for (trial_id,) in reader.rows(
        "SELECT t.trial_id FROM trial t JOIN run r ON r.trial_id = t.trial_id WHERE t.source_sha256 = %s "
        "AND r.status = 'passed' ORDER BY t.trade_end DESC, t.trial_id DESC", (source_sha256,))]
    captures = execution.read_captures(reader, runs, listing=True)
    return next((trial_id for trial_id in runs if admission.leverage(captures.get(trial_id)) == leverage), None)


def runner_argv(stored: dict, symbols: list[str], starting_balance: str) -> list[str]:
    """The runner argv of a sealed run (`stored`: sealed_runs.load_run) replayed over its own window, on `symbols` and from
    `starting_balance` instead of its own, in the bars environment: a quote run's source that needs single trades fails
    there (TRADES_NOT_SERVED), as it would in Live (#7050)."""
    from replay import reproduce
    trial = stored["trial"]
    _, argv, _ = reproduce.stored_runner_argv(stored, trial["input_start"], trial["trade_start"],
                                              trial["trade_end"], symbols)
    argv[argv.index("--starting-balance") + 1] = starting_balance
    for name in ("--execution", "--initial-margin", "--maintenance-margin"):  # the quote environment's own
        if name in argv:
            del argv[argv.index(name):argv.index(name) + 2]
    return argv


def replay_one(root: Path, research_ledger: Path, market_root: Path, research_at: str, trial_id: int,
               symbols: list[str], starting_balance: str, runtime: str, name: str | None = None) -> dict:
    """live wallet-replay: {trial_id, starting_balance_usdt, status (passed | invalid), problems, market_day,
    headline} of sealed run `trial_id` at `research_at` replayed by its identity on `runtime`, on `symbols` and from
    `starting_balance`; its source is first refused as Live refuses it unless its closing test judged it passing
    (admission.unfalsified). The market is read at its latest day, as Live's terms are (dossier.market_terms): at the
    run's own, a contract listed since would be unknown. It runs in a new working directory under wallet-replay-tmp/, removed after; its stage containers are
    named after `name` (default stage_name)."""
    from ledger import sealed_runs, strategies
    from crosscheck import rerun
    from market import files
    from replay import seams, unrecorded
    from report import runs as report_runs
    symbols, starting_balance = configuration.symbols(symbols), balance(starting_balance)
    profile = db.LedgerProfile.from_json(state.read(research_ledger))
    with state.existing(Path(root).expanduser().absolute()) as root:
        pass  # the account lock is never held through a replay, which a STOP would wait behind (#3915)
    with state.lock(root / LOCK), daily.working(root, TMP, "wallet-") as attempt:
        name = name or stage_name(root)
        for stage in ("native", "audit"):  # under the lock only a killed attempt of this root left them (#4998)
            seams.current.stop(f"{name}-{stage}")
        with db.read_as_of(profile, research_at) as reader:
            stored = sealed_runs.load_run(reader, trial_id)
            revision = strategies.candidate_by_sha(reader, stored["trial"]["source_sha256"])
        admission.unfalsified(profile, research_at, stored["trial"]["source_sha256"], market_root)
        argv = runner_argv(stored, symbols, starting_balance)
        # Its stages limited as a replay of these contracts with its sealed fills; a run whose fills cannot be read gets
        # the whole stage limit.
        fills = ((stored.get("run", {}).get("fingerprints") or {}).get("fills") or {}).get("rows")
        memory = rerun.stage_memory(len(symbols), fills) if type(fills) is int else None
        market = admission.market(market_root)
        market_day = files.resolve_day(files.open_market(market, "reader"), None)
        replayed = unrecorded.replay_unrecorded(unrecorded.Unrecorded(
            market=market, at=market_day, source=revision["source"],
            entry_class=revision["entry_class"], runtime=runtime, argv=argv, name=name,
            memory=memory), attempt / "replay")
        try:
            headline = report_runs.directory_report(Path(replayed["path"]), account=False).get("headline")
        except Refusal:  # reports that cannot be read leave the outcome to the audit
            headline = None
        return {"trial_id": trial_id, "starting_balance_usdt": starting_balance, "status": replayed["status"],
                "problems": replayed["problems"], "market_day": market_day, "headline": headline}


def stage_name(root: Path) -> str:
    """What a Live root's wallet replay names its stage containers after: Docker names are global to the host, so
    two roots never share it, and one root's replays take turns under its lock."""
    return f"trade-live-wallet-{state.root_key(root)}"


def launch(config: configuration.Configuration, research_at: str, trial_id: int, symbols: Sequence[str],
           starting_balance: str, *, local: bool = False) -> dict:
    """Run `live wallet-replay` in a child container of this control's image (daily.launch_argv) and read its result;
    outside a container (the control run by hand) it replays nothing. `local`: a workstation's research-only
    control's, as a process of its own container (daily.local_child), its stages named as Paper's containers, which
    its docker-api admits (deploy/compose.yaml docker-api-live)."""
    argv = ["live", "wallet-replay", "--root", str(config.root), "--research-ledger", str(config.research_ledger),
            "--market-root", str(config.market_root), "--research-at", research_at, "--trial-id", str(trial_id),
            "--symbols", *symbols, "--balance", starting_balance, "--runtime", config.runtime]
    try:
        done = (daily.local_child([*argv, "--stages", f"trade-paper-live-wallet-{state.root_key(config.root)}"])
                if local else daily.child("trade-live-wallet", argv))
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"the replay ran longer than {daily.CONTAINER_SECONDS // 3600} hours and was stopped") from None
    if done is None:
        raise RuntimeError("the Live control runs outside a container and replays nothing")
    if done.returncode != 0:
        raise RuntimeError(f"the replay container exited {done.returncode}: {reconcile.failure(done)}")
    value = json.loads(done.stdout)
    if not isinstance(value, dict) or value.get("trial_id") != trial_id or value.get("status") not in ("passed",
                                                                                                        "invalid"):
        raise RuntimeError("the replay container returned no result for its run")
    return value


class WalletReplays:
    """The replays at the wallet the page asked for, per key, held in memory only: each attempt with its balance,
    the sealed run it re-scaled and its outcome (replaying, passed, invalid, or failed: the replay could not be run).
    One replays at a time; another balance asked meanwhile is refused until it ends."""

    def __init__(self, replay: Callable[[configuration.Configuration, str, int, Sequence[str], str], dict] = launch,
                 choose: Callable[[configuration.Configuration, str, Key], int | None] | None = None) -> None:
        self._replay, self._choose = replay, choose or _choose
        self._attempts: dict[Key, list[dict]] = {}
        self._lock = threading.Lock()
        self._busy: tuple[Key, str] | None = None

    def view(self, key: Key) -> list[dict]:
        """The attempts for `key`, oldest first."""
        with self._lock:
            return [dict(item) for item in self._attempts.get(key, [])]

    def start(self, config: configuration.Configuration, research_at: str, key: Key, starting_balance: str) -> list[dict]:
        """Replay `key`'s base at `research_at` from `starting_balance` in the background unless an attempt at that
        balance passed or runs; LIVE_REPLAY_BUSY while another replays, LIVE_REPLAY_BASE_MISSING without a sealed run
        to re-scale."""
        starting_balance = balance(starting_balance)
        with self._lock:
            known = [item for item in self._attempts.get(key, []) if item["starting_balance_usdt"] == starting_balance]
            if any(item["state"] in ("passed", "replaying") for item in known) or self._busy == (key, starting_balance):
                return [dict(item) for item in self._attempts.get(key, [])]  # the same ask while it starts, too
            if self._busy is not None:
                raise state.fail("LIVE_REPLAY_BUSY", "the Live control is replaying another candidate or balance; "
                                                     "ask again once it ends")
            self._busy = (key, starting_balance)
        try:
            trial_id = self._choose(config, research_at, key)
        except BaseException:
            with self._lock:
                self._busy = None
            raise
        if trial_id is None:
            with self._lock:
                self._busy = None
            raise state.fail("LIVE_REPLAY_BASE_MISSING", f"no passed sealed run of this source at "
                                                         f"{key[2]}x to replay at the wallet")
        item = {"trial_id": trial_id, "starting_balance_usdt": starting_balance, "research_at": research_at,
                "state": "replaying",
                "problems": [], "headline": None, "market_day": None, "reason": None}
        with self._lock:
            attempts = self._attempts.setdefault(key, [])
            attempts.append(item)
            del attempts[:-MAX_ATTEMPTS]
        threading.Thread(target=self._run, args=(config, key, item), daemon=True).start()
        return self.view(key)

    def _run(self, config: configuration.Configuration, key: Key, item: dict) -> None:
        try:
            found = self._replay(config, item["research_at"], item["trial_id"], key[1], item["starting_balance_usdt"])
            update = {"state": "passed" if found["status"] == "passed" else "invalid",
                      "problems": list(found.get("problems") or []), "headline": found.get("headline"),
                      "market_day": found.get("market_day")}
        except Exception as exc:
            update = {"state": "failed", "reason": str(exc) or type(exc).__name__}
        with self._lock:
            item.update(update)
            self._busy = None


def _choose(config: configuration.Configuration, research_at: str, key: Key) -> int | None:
    source_sha256, _, leverage = key
    with db.read_as_of(db.LedgerProfile.from_json(state.read(config.research_ledger)), research_at) as reader:
        return base(reader, source_sha256, leverage)


def ask(config: configuration.Configuration, candidate: str, source_sha256: str, symbols: list[str],
        leverage: str) -> list[dict]:
    """The serving control's passed replays at a wallet of `candidate` (strategy_id@revision) on `symbols` at
    `leverage` (control.evidence_view), for preparation; none when the control does not answer or its candidate has
    another source now."""
    from urllib.parse import quote
    strategy_id, revision = candidate.rsplit("@", 1)
    try:
        found = reconcile.get(config, f"/api/live/candidates/{quote(strategy_id)}/{revision}/evidence/{leverage}/"
                            + ",".join(quote(symbol) for symbol in symbols))
    except (OSError, ValueError, http.client.HTTPException, LiveRefusal):
        return []
    if found.get("source_sha256") != source_sha256:
        return []
    return [{"trial_id": item["trial_id"], "starting_balance_usdt": item["starting_balance_usdt"]}
            for item in found.get("wallet_replays") or [] if isinstance(item, dict) and item.get("state") == "passed"
            and type(item.get("trial_id")) is int and isinstance(item.get("starting_balance_usdt"), str)]
