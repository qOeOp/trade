"""Live admission's replay at the wallet (user 2026-11-29, "Keep gates, add buttons"; docs/plans/stored-fields.zh.md,
Live 运行清单).

A run starts only near a replay of its source (engine.live_venue.require_evidence: within 10% of the USDT wallet), and
a sealed research run starts at the research balance. So the serving control replays one itself when the page asks:
the newest passed sealed run of the source on exactly Live's contracts, in the bars environment, at Live's leverage
(`base`), by its own recorded identity (replay.reproduce.stored_runner_argv: window, warm-up, metrics, membership and
market day), changing only the starting balance, to the wallet an account check read, and the image, to Live's
execution image. It runs in a child container of the control's own image (`live wallet-replay`, `replay_one`, under
the root's wallet-replay.lock in wallet-replay-tmp/), as the Paper comparison does, and passes when the replay's audit
does (replay.entry.replay_unrecorded).

Nothing is stored: the control holds each attempt, passed or not, in memory (`WalletReplays`) and the page shows them;
a restart loses them. Preparation reads the passed ones through the serving control's evidence view (`ask`) and
records each as the evidence entry {trial_id: the sealed run, starting_balance_usdt: the wallet, image_ref: the
execution image} (live.dossier.evidence), which it accepts only for a sealed run that would back the run itself.
"""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal, InvalidOperation
import http.client
import json
from pathlib import Path
import subprocess
import threading

from engine.live_errors import LiveRefusal
from ledger import db
from live import admission, configuration, daily, reconcile, state
from shared import clock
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


def base(reader: db.ReadConnection, source_sha256: str, symbols: list[str], leverage: str) -> int | None:
    """The trial a replay at the wallet re-scales: the newest (by its window's end) passed sealed run of this source,
    in the bars environment, on exactly `symbols`, whose effective configuration's leverage is `leverage`; None
    without one."""
    from ledger import execution
    rows = reader.dicts("SELECT t.trial_id, t.trade_end FROM trial t JOIN run r ON r.trial_id = t.trial_id "
                        "WHERE t.source_sha256 = %s AND t.execution = 'bars' AND r.status = 'passed' "
                        "ORDER BY t.trade_end DESC, t.trial_id DESC", (source_sha256,))
    instruments = admission.instruments(reader, source_sha256)
    exact = [row["trial_id"] for row in rows if instruments.get(row["trial_id"]) == set(symbols)]
    captures = execution.read_captures(reader, exact, listing=True)
    for trial_id in exact:
        traded = admission.leverage(captures.get(trial_id))
        if traded == leverage:
            return trial_id
    return None


def runner_argv(stored: dict, starting_balance: str) -> tuple[dict, list[str]]:
    """(its recorded input identity, the runner argv) of a sealed run (`stored`: sealed_runs.load_run) replayed by its
    identity over its own window, from `starting_balance` instead of its own."""
    from replay import reproduce
    trial = stored["trial"]
    recorded, argv, _ = reproduce.stored_runner_argv(stored, trial["input_start"], trial["trade_start"],
                                                     trial["trade_end"])
    argv[argv.index("--starting-balance") + 1] = starting_balance
    return recorded, argv


def replay_one(root: Path, research_ledger: Path, market_root: Path, research_at: str, trial_id: int,
               starting_balance: str, runtime: str, name: str | None = None) -> dict:
    """live wallet-replay: {trial_id, starting_balance_usdt, status (passed | invalid), problems, market_day,
    headline} of sealed run `trial_id` at `research_at` replayed by its identity on `runtime` from
    `starting_balance`, in a new working directory under wallet-replay-tmp/, removed after; its stage containers are
    named after `name` (default stage_name)."""
    from ledger import sealed_runs, strategies
    from crosscheck import rerun
    from replay import entry, seams
    from report import runs as report_runs
    starting_balance = balance(starting_balance)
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
        recorded, argv = runner_argv(stored, starting_balance)
        # Its stages limited as a replay of the contracts its inputs held (a pool's members, too) over its window with
        # its sealed fills; a run whose contracts or fills cannot be read gets the whole stage limit.
        fills = ((stored.get("run", {}).get("fingerprints") or {}).get("fills") or {}).get("rows")
        contracts, trial = recorded.get("symbols"), stored["trial"]
        memory = (rerun.stage_memory(len(contracts), clock.moment_ns(trial["input_start"]),
                                     clock.moment_ns(trial["trade_end"]), fills)
                  if isinstance(contracts, list) and contracts and type(fills) is int else None)
        replayed = entry.replay_unrecorded(admission.market(market_root), recorded.get("market_day"),
                                           revision["source"], revision["entry_class"], runtime, argv,
                                           attempt / "replay", name,
                                           research=profile, memory=memory)
        try:
            headline = report_runs.directory_report(Path(replayed["path"]), account=False).get("headline")
        except Refusal:  # reports that cannot be read leave the outcome to the audit
            headline = None
        return {"trial_id": trial_id, "starting_balance_usdt": starting_balance, "status": replayed["status"],
                "problems": replayed["problems"], "market_day": recorded.get("market_day"), "headline": headline}


def stage_name(root: Path) -> str:
    """What a Live root's wallet replay names its stage containers after: Docker names are global to the host, so
    two roots never share it, and one root's replays take turns under its lock."""
    return f"trade-live-wallet-{state.root_key(root)}"


def launch(config: configuration.Configuration, research_at: str, trial_id: int, starting_balance: str) -> dict:
    """Run `live wallet-replay` in a child container of this control's image (daily.launch_argv) and read its result;
    outside a container (the control run by hand) it replays nothing."""
    argv = ["live", "wallet-replay", "--root", str(config.root), "--research-ledger", str(config.research_ledger),
            "--market-root", str(config.market_root), "--research-at", research_at, "--trial-id", str(trial_id),
            "--balance", starting_balance, "--runtime", config.runtime]
    try:
        done = daily.child("trade-live-wallet", argv)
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


def in_process(config: configuration.Configuration, research_at: str, trial_id: int, starting_balance: str) -> dict:
    """launch's replay in this process, for a workstation's research-only control: its docker-api (deploy/compose.yaml
    docker-api-live) admits Paper's container names only, so its stages are named as one (trade-paper-live-wallet-)."""
    return replay_one(config.root, config.research_ledger, config.market_root, research_at, trial_id,
                      starting_balance, config.runtime, f"trade-paper-live-wallet-{state.root_key(config.root)}")


class WalletReplays:
    """The replays at the wallet the page asked for, per key, held in memory only: each attempt with its balance,
    the sealed run it re-scaled and its outcome (replaying, passed, invalid, or failed: the replay could not be run).
    One replays at a time; another balance asked meanwhile is refused until it ends."""

    def __init__(self, replay: Callable[[configuration.Configuration, str, int, str], dict] = launch,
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
            raise state.fail("LIVE_REPLAY_BASE_MISSING", f"no passed sealed run of this source on these contracts at "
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
            found = self._replay(config, item["research_at"], item["trial_id"], item["starting_balance_usdt"])
            update = {"state": "passed" if found["status"] == "passed" else "invalid",
                      "problems": list(found.get("problems") or []), "headline": found.get("headline"),
                      "market_day": found.get("market_day")}
        except Exception as exc:
            update = {"state": "failed", "reason": str(exc) or type(exc).__name__}
        with self._lock:
            item.update(update)
            self._busy = None


def _choose(config: configuration.Configuration, research_at: str, key: Key) -> int | None:
    source_sha256, symbols, leverage = key
    with db.read_as_of(db.LedgerProfile.from_json(state.read(config.research_ledger)), research_at) as reader:
        return base(reader, source_sha256, list(symbols), leverage)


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
