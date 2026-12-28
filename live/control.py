"""Operator web commands over the existing Live custody and native lifecycle."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
import hashlib
import json
from pathlib import Path
import re
import time

from engine.config import is_leverage
from engine.live_errors import REFUSALS, LiveRefusal
from engine.live_venue import EVIDENCE_TOLERANCE
from ledger import db, paper as paper_records
from shared.errors import Refusal
from live import admission, authority, configuration, credentials, dossier, key, notify, passphrase, prices, reconcile
from live import release, runs, state, views, wallet_replay


REQUEST_ID = re.compile(r"[a-z0-9][a-z0-9-]{7,63}\Z")
# The actions on one prepared run (POST /api/live/runs/<run_id>/<action>, live.serve).
RUN_ACTIONS = frozenset({"preflight", "start", "reconcile", "stop"})
LAUNCHES = {"preflight": "preflight", "start": "run", "reconcile": "reconcile"}  # action: runner mode

MESSAGES = {
    "LIVE_RELEASE_UNAVAILABLE": "This Live control is not accepting new operations during release handover.",
    "LIVE_DEMO_ONLY": "This workstation's Live control trades only Binance Demo Trading.",
    "LIVE_CONFIG": "Check the candidate and the supported run settings.",
    "LIVE_SOURCE_MISSING": "This version is no candidate Live can run: it is absent at the research head or its source does not load.",
    "LIVE_SYMBOLS": "Name distinct Binance USDT perpetuals such as BTCUSDT.",
    "LIVE_UNIVERSE": "The market directory gives these contracts no membership this month.",
    "LIVE_REQUEST_CONFLICT": "This request ID already belongs to a different operation.",
    "LIVE_CREDENTIAL_CHANGED": "The selected credential changed. Prepare a new run.",
    "LIVE_CREDENTIAL_BUSY": "An active or unresolved execution still requires its credential version.",
    "LIVE_CREDENTIAL_UNAVAILABLE": "The required local credential version is unavailable.",
    "LIVE_CREDENTIAL_UNMANAGED": "This run has no managed credential version and cannot launch.",
    "LIVE_ACCOUNT_OWNED": "Another Live execution is active or cannot yet be verified as resolved.",
    "LIVE_KEY_WITHDRAWAL": "This API key permits withdrawals and cannot start this Live run.",
    "LIVE_KEY_IP_UNRESTRICTED": "A Live run needs an API key restricted to this host's IP at Binance.",
    "LIVE_KEY_UNVERIFIED": "The API key permissions could not be verified.",
    "LIVE_IDENTITY_CHANGED": "The retained inputs, confirmation or resource identity do not match.",
    "LIVE_EVIDENCE_MISSING": "No passed replay of this candidate on these instruments runs this image's replay code.",
    "LIVE_CANDIDATE_FALSIFIED": "The line's closing history test found this candidate failing the closing rule.",
    "LIVE_HISTORY_UNDECIDED": "The line's closing history test has not decided this candidate yet.",
    "LIVE_PAPER_UNRECONCILED": "No sealed Paper run of this candidate on these contracts matches its replay yet.",
    "LIVE_RESTART_REQUIRES_RECONCILIATION": "An attempted run cannot restart its strategy. Review the original execution.",
    "LIVE_NOTIFY_TOKEN": "Telegram did not accept this bot token. Copy it again from @BotFather.",
    "LIVE_NOTIFY_NO_CHAT": "No private chat has messaged this bot yet. Send it any message from Telegram, then save again.",
    "LIVE_NOTIFY_CHATS": "More than one private chat has messaged this bot. Create a new bot that only you message.",
    "LIVE_NOTIFY_TELEGRAM": "Telegram could not be reached or did not deliver. Try again later.",
    "LIVE_NOTIFY_UNCONFIGURED": "Save a Telegram bot token first.",
    "LIVE_NOTIFY_STORE": "The private notification settings are unavailable.",
    "LIVE_NOTIFY_BUSY": "Another Live control is sending notifications. Try again in a moment.",
    "LIVE_REPLAY_BUSY": "Live is replaying another candidate or balance. Ask again once it ends.",
    "LIVE_REPLAY_BASE_MISSING": "No passed sealed run of this candidate at this leverage to replay at the wallet.",
    "LIVE_EXECUTION_ONLY": "This Live control only executes: the workstation reads the research ledger and market for it.",
    "LIVE_KEY_ON_HOST": "Save or remove this host's API keys on the host itself: sudo /opt/trade-exec/live-key.",
    "LIVE_ADMISSION_ONLY": "This computer's Live control only reads research for the remote host; it takes no account action.",
    "LIVE_PASSPHRASE_UNSET": "Set the start passphrase on the host first: sudo /opt/trade-exec/exec-passphrase.",
    "LIVE_PASSPHRASE_WRONG": "The start passphrase is wrong. Nothing was started or changed.",
    "LIVE_PASSPHRASE_LOCKED": "Too many wrong passphrases: starts are paused for 15 minutes. Stop still works.",
    "LIVE_PASSPHRASE_UNAVAILABLE": "The start passphrase cannot be checked now. Nothing was started or changed.",
}


def code_of(exc: Exception) -> str:
    """The code an answer gives for `exc`: a refusal's own, else that the record cannot be read."""
    return exc.code if isinstance(exc, LiveRefusal) else "LIVE_RECORD_UNAVAILABLE"


def error(code: str, request_id: str | None = None, exc: Exception | None = None) -> dict:
    known = code if code in REFUSALS else "LIVE_RECORD_UNAVAILABLE"
    body = {"ok": False, "error": {"code": known, "message": MESSAGES.get(
        known, exc.message if known == "LIVE_MEMORY" and isinstance(exc, LiveRefusal) else  # it says how much
        "Live could not confirm this operation. Check the run or key, then send the same request again.")}}
    if isinstance(request_id, str) and REQUEST_ID.fullmatch(request_id):
        body["request_id"] = request_id
    return body


# Refusals of a read that say Live cannot read now, not that the request or the candidate is wrong.
UNAVAILABLE = frozenset({"LIVE_RECORD_UNAVAILABLE", "LIVE_RELEASE_UNAVAILABLE", "LIVE_JOURNAL_UNAVAILABLE",
                         "LIVE_DOCKER_UNAVAILABLE"})


def read_status(code: str) -> int:
    """A read's HTTP status for its refusal `code`: 404 for a version that is no candidate, 503 while Live cannot read
    (UNAVAILABLE, or an error that is no refusal), else 400, the request's own refusal, which the page says (#4911)."""
    return 404 if code == "LIVE_SOURCE_MISSING" else 503 if code in UNAVAILABLE else 400


def _profile(config: configuration.Configuration) -> db.LedgerProfile:
    """The research reader; an execution-only control has none, so every research read it is asked for is refused."""
    if config.execution_only:
        raise state.fail("LIVE_EXECUTION_ONLY", "this Live control reads no research ledger")
    return db.LedgerProfile.from_json(state.read(config.research_ledger))


def _review(config: configuration.Configuration, root: Path, run_id: str) -> dict:
    _, manifest = runs.read_manifest(root, run_id, "candidate", "source.entry_class", "runtime.image_ref", "evidence")
    return runs.review(None if config.execution_only else _profile(config), manifest)


def run_view(config: configuration.Configuration, run_id: str, *, review: bool = True) -> dict:
    result = views.run_view(config.root, run_id)
    if review:
        try:
            with state.existing(config.root) as root:
                result["review"] = _review(config, root, run_id)
            result["review_error"] = None
        except Exception as exc:
            result["review"] = None
            result["review_error"] = {"code": exc.code if isinstance(exc, LiveRefusal) else "LIVE_RESEARCH_COMMIT"}
    return result


# What replay evidence is read for: a research commit, a source hash, the contracts in the run's order and its leverage.
EvidenceKey = tuple[str, str, tuple[str, ...], str]


class Evidence(reconcile.Asked):
    """The replay evidence (dossier.replay_evidence) of each (research commit, source, contracts) the page asked about,
    read in the background (reconcile.Asked) so the page shows it before a run is prepared. Display only: preparation
    reads it again and refuses as before. At a fixed research commit and execution image a found or missing answer
    stays; an unknown one (an image or ledger unreadable) is read again after RETRY_NS."""

    RETRY_NS = 300 * 1_000_000_000

    def __init__(self) -> None:
        super().__init__(self._read, lambda found, age: found["state"] == "unknown" and age >= self.RETRY_NS,
                         {"state": "checking", "replays": [], "tolerance": str(EVIDENCE_TOLERANCE)})

    @staticmethod
    def _read(config: configuration.Configuration, key: EvidenceKey) -> dict:
        research_at, source_sha256, symbols, leverage = key
        try:
            rows = dossier.replay_evidence(_profile(config), research_at, source_sha256, list(symbols), config.runtime,
                                        leverage)
        except Exception:
            rows = None
        return {"state": "unknown" if rows is None else "found" if rows else "missing",
                "tolerance": str(EVIDENCE_TOLERANCE), "replays": [
                    {"trial_id": row["trial_id"], "starting_balance_usdt": row["starting_balance_usdt"]}
                    for row in rows or []]}


def _head(config: configuration.Configuration, ref: str) -> dict:
    """The candidate `ref` at the research head, as a run of it would be prepared now (_prepare reads it again)."""
    with db.read_as_of(_profile(config)) as reader:
        found = dossier.runnable(reader, ref)
        research_at = reader.resolved_commit
    return {"candidate": ref, "research_at": research_at, "source_sha256": found["source_sha256"],
            "entry_class": found["entry_class"]}


def candidate(config: configuration.Configuration, ref: str) -> dict:
    """The candidate `ref` at the research head (_head) and the contracts the page offers: those of its last research
    replay (ledger.paper.last_research_symbols) the market's current month holds, or that month's pool when it replayed the
    pool (`pool`; market.universe.offered), and Binance trades (`last_symbols`), and
    the rest (`outside` that month; `not_trading` with Binance's status, None when it did not answer), as Paper offers
    them (paper.preparation.defaults); all None without a research replay. Until the market holds
    the current month's universe (a month's first hours), every contract of that replay is offered and `outside` is None: a preparation
    then refuses LIVE_UNIVERSE (_universe), and the page's other rows are still read."""
    from market.universe import offered
    head = _head(config, ref)
    with db.read_as_of(_profile(config), head["research_at"]) as reader:
        last = paper_records.last_research_symbols(reader, head["source_sha256"])
    if last is None:
        return {**head, "last_symbols": None, "pool": False, "outside": None, "not_trading": None}
    try:
        held, absent = offered({"root": str(config.market_root)}, last, time.time_ns())
    except Refusal:
        held, absent = last["symbols"], None
    stopped = prices.not_trading(held)
    return {**head, "last_symbols": [symbol for symbol in held if symbol not in (stopped or {})], "pool": last["pool"],
            "outside": absent, "not_trading": stopped}


def evidence_view(config: configuration.Configuration, evidence: Evidence, ref: str, symbols: list[str],
                  leverage: str, replays: wallet_replay.WalletReplays, wallet: str | None = None) -> dict:
    """The replay evidence of `ref` at the research head on `symbols` at `leverage`, read in the background
    (Evidence), with the control's replays at a wallet (`replays`, live.wallet_replay): `wallet` asks for one at that
    balance, started in the background. A passed one counts as found evidence, as preparation counts it."""
    if not is_leverage(leverage):
        raise configuration.fail()
    head = _head(config, ref)
    key = (head["research_at"], head["source_sha256"], tuple(symbols), leverage)
    at = (head["source_sha256"], tuple(symbols), leverage)
    result = evidence.request(config, key)
    attempts = replays.start(config, head["research_at"], at, wallet) if wallet is not None else replays.view(at)
    passed = [{"trial_id": item["trial_id"], "starting_balance_usdt": item["starting_balance_usdt"]}
              for item in attempts if item["state"] == "passed"]
    if passed and result["state"] in ("found", "missing"):
        result.update(state="found", replays=[*result["replays"], *passed])
    return {**result, "research_at": head["research_at"], "source_sha256": head["source_sha256"],
            "wallet_replays": attempts}


def history_view(config: configuration.Configuration, ref: str) -> dict:
    """`ref`'s closing history test at the research head, as preparation reads it (live.admission.unfalsified):
    {state: passed | falsified | undecided, line, missing, research_at}."""
    head = _head(config, ref)
    return {**admission.history(_profile(config), head["research_at"], head["source_sha256"], config.market_root),
            "research_at": head["research_at"]}


def paper_view(config: configuration.Configuration, reconciliation: reconcile.Reconciliation, ref: str,
               symbols: list[str]) -> dict:
    """Whether a Paper run of `ref`'s source at the research head on `symbols` reconciles (live.reconcile), derived
    in the background: {state: checking | reconciled | unreconciled | failed, paper_id, reasons, source_sha256}."""
    configuration.symbols(symbols)
    head = _head(config, ref)
    return {**reconciliation.request(config, (head["source_sha256"], tuple(symbols))),
            "source_sha256": head["source_sha256"]}


def listing(config: configuration.Configuration, *, binding: release.Binding | None = None) -> dict:
    """What the page shows before a run: availability, keys, retained runs, notifications and the run settings'
    defaults. The candidate and its contracts are the page's choice (candidate, evidence_view)."""
    result = {"availability": "ready", "write_enabled": True, "write_reason": None,
              "execution_only": config.execution_only, "runtime": config.runtime,
              "defaults": dict(configuration.DEFAULTS),
              "credentials": {environment: [] for environment in configuration.ENVIRONMENTS}, "runs": [], "notify": notify.view(config.root)}
    if config.admission_only:  # no account, key or run here (execute)
        return {**result, "write_enabled": False, "write_reason": "LIVE_ADMISSION_ONLY"}
    def availability() -> None:
        try:
            authority.retained(config, binding).admit_locked(config.root)
        except LiveRefusal as exc:
            result.update(write_enabled=False, write_reason=exc.code)

    if not config.root.exists():
        availability()  # Pure derived display, never permission to perform a later effect.
        return result
    with state.existing(config.root) as root:
        availability()
        result["credentials"] = credentials.listing_locked(root)
        try:
            retained = state.retained(root)
        except ValueError:
            raise state.fail("LIVE_RECORD_UNAVAILABLE", "the retained runs directory is unavailable") from None
        result["runs"] = [run_view(config, path.name, review=False) for path in retained]
    return result


def material(config: configuration.Configuration, ref: str, symbols: list[str], leverage: str) -> dict:
    """The material (live.dossier.build) of a run of `ref` at the research head on `symbols` at `leverage`, for the
    IDE to send an execution-only control: what a full control's preparation reads (_stage), on this control's
    execution image, which must be the remote's version (its dossier.on_image refuses another, LIVE_IDENTITY_CHANGED)."""
    if not is_leverage(leverage):
        raise configuration.fail()
    _, read = _researched(config, ref, symbols, leverage)
    return read(runs.probe(config.runtime, symbols))


def _researched(config: configuration.Configuration, ref: str, symbols: list[str],
                leverage: str) -> tuple[bytes, Callable[[admission.Probe], dict]]:
    """The membership of a run of `ref` at the research head on `symbols` at `leverage`, and what reads its material on a
    probed execution image (dossier.build), with the replays at a wallet the serving control holds: a preparation runs
    in `live web-command`, so it asks that control (wallet_replay.ask)."""
    research = _profile(config)
    with db.read_as_of(research) as reader:
        research_at = reader.resolved_commit
    found, universe = dossier.candidate(research, research_at, ref), _universe(config, symbols)
    return universe, lambda probe: dossier.build(
        research, research_at, found, symbols, json.loads(universe), config.runtime, probe, leverage, config.market_root,
        lambda source_sha256, contracts: wallet_replay.ask(config, ref, source_sha256, contracts, leverage))


def _universe(config: configuration.Configuration, symbols: list[str]) -> bytes:
    """The membership file of `symbols` at the market's latest market day (market.universe.selection, as Paper
    derives it): what engine.config.read_universe reads, frozen in the run's inputs."""
    from market.universe import selection
    try:
        _, membership, _ = selection({"root": str(config.market_root)}, None, symbols, time.time_ns())
    except Refusal as exc:
        raise state.fail("LIVE_UNIVERSE", f"the market gives these contracts no membership: {exc}") from None
    return state.encode(membership)


def _settings(body: dict) -> dict:
    """The run settings of a preparation's body (runs._settings)."""
    return {**configuration.run_config(body["config"]), "memory": configuration.runner_memory(len(body["symbols"]))}


def _published(root: Path, body: dict, request_id: str) -> bool:
    """Whether `request_id` already prepared body's run (runs.prepared_locked): sent again, it is returned as it is, never
    read again at a new head."""
    return runs.prepared_locked(root, body["run_id"], request_id, body["candidate"], body["symbols"],
                                body["credential_ref"], **_settings(body)) is not None


def _stage(config: configuration.Configuration, body: dict, request_id: str) -> Path | None:
    """Stage body's run before the account lock (runs.stage): the candidate at the research head, the chosen contracts,
    their membership and the run settings, frozen in its manifest; its reads take minutes and STOP never waits for them
    (#4995). None when a run of that ID is already published."""
    settings, candidate, symbols = _settings(body), body["candidate"], body["symbols"]
    with state.existing(config.root) as root:  # shared: names the run and its key only
        if _published(root, body, request_id):
            return None
        path = credentials.prepare_path_locked(root, settings["environment"], body["credential_ref"])
    if config.execution_only:  # the workstation read the material (live.dossier.build); this control checks it
        found = dossier.check(body["dossier"], candidate, symbols, settings["leverage"], datetime.now(UTC))
        universe, material = state.encode(found["universe"]), lambda probe: dossier.on_image(found, probe)
    else:
        universe, material = _researched(config, candidate, symbols, settings["leverage"])
    return runs.stage(root, body["run_id"], universe, symbols, path, config.runtime, material, **settings,
                      credential_ref=body["credential_ref"], request_id=request_id)


def _prepare(config: configuration.Configuration, root: Path, body: dict, request_id: str,
             staged: Path | Exception | None) -> None:
    """Publish body's run staged before the lock (`staged`, or the refusal staging met, raised only after the
    request's own checks), unless it was published already."""
    if _published(root, body, request_id):
        return
    if isinstance(staged, Exception):
        raise staged
    if staged is None:  # staged a run published since, which no Live code removes
        raise state.fail("LIVE_RECORD_UNAVAILABLE", "the prepared run cannot be read")
    runs.publish_locked(root, body["run_id"], staged, credentials.prepare_path_locked(
        root, body["config"]["environment"], body["credential_ref"]))


def _operation(config: configuration.Configuration, action: str, target: dict, body: dict, root: Path,
               request_id: str, staged: Path | Exception | None = None, live_code: dict | None = None) -> None:
    if action == "credential_save":
        credentials.save_locked(root, target["environment"], target["credential_ref"], body["api_key"], body["api_secret"])
    elif action == "credential_remove":
        credentials.remove_locked(root, target["environment"], target["credential_ref"])
    elif action == "prepare":
        _prepare(config, root, body, request_id, staged)
    elif action == "stop":
        runs.stop_locked(root, target["run_id"])
    else:
        run_id, mode = target["run_id"], LAUNCHES[action]
        if runs.sent_locked(root, run_id, request_id):
            return  # sent again: no key read, no passphrase, no second runner
        # Start's Paper check runs in `live web-command`, so it asks the serving control (paper_view); an
        # execution-only control checks the reconciliation the workstation sent (_paper_reconciled).
        reconciled: Callable[[dict], None] | None = None
        if action == "start" and config.execution_only:
            reconciled = partial(_paper_reconciled, body["paper"], live_code)
        elif action == "start":
            reconciled = partial(reconcile.run_reconciled, config)
        path = credentials.run_path_locked(root, run_id, mode)
        if action == "preflight":
            # The original preparation, read at its own research commit (or, execution only, its own inputs).
            _review(config, root, run_id)
        if action == "start":
            runs.require_confirmed_locked(root, run_id, body["confirm_real_orders"])
            directory, _ = runs.read_manifest(root, run_id)
            if config.execution_only and not runs.started(directory):
                passphrase.require_locked(root, run_id, body["passphrase"])  # a first start only (design §6, A14)
        runs.launch_locked(root, run_id, path, mode, request_id=request_id, reconciled=reconciled)


PAPER = frozenset({"paper_id", "state", "source_sha256", "symbols", "replay_code"})


def _replay_code(config: configuration.Configuration, run_id: str) -> dict | None:
    """The replay code of this control's execution image on the run's contracts, which an execution-only first start
    holds the reconciled Paper run against (_paper_reconciled): probed before the account lock, which STOP waits for
    (#4995). None for a run already started, which needs no Paper check, or an image that cannot be read now."""
    with state.existing(config.root) as root:  # shared: reads the run's manifest and rows only
        directory, manifest = runs.read_manifest(root, run_id, "symbols")
        if runs.started(directory):
            return None
    return admission.replay_code(config.runtime, admission.describe(list(manifest["symbols"])))


def _paper_reconciled(paper, live_code: dict | None, manifest: dict) -> None:
    """An execution-only control's Paper check at a first start (runs.launch_locked): the workstation compared a sealed
    Paper run with its replay (live.reconcile on its own Paper records), and names it with its source, contracts and
    replay code, which must be this run's and this control's execution image's (`live_code`, _replay_code)."""
    def unreconciled(reason: str) -> Exception:
        return state.fail("LIVE_PAPER_UNRECONCILED", reason)

    if (not isinstance(paper, dict) or set(paper) != PAPER or type(paper["paper_id"]) is not int
            or paper["state"] != "reconciled" or not isinstance(paper["symbols"], list)
            or not all(isinstance(symbol, str) for symbol in paper["symbols"])):
        raise unreconciled("a first start names the Paper run the workstation reconciled")
    if paper["source_sha256"] != manifest["source"]["source_sha256"]:
        raise unreconciled("the reconciled Paper run runs another source")
    if len(paper["symbols"]) != len(manifest["symbols"]) or set(paper["symbols"]) != set(manifest["symbols"]):
        raise unreconciled("the reconciled Paper run trades other contracts")
    if live_code is None or paper["replay_code"] != live_code:
        raise unreconciled("the reconciled Paper run's replay code is not this execution image's")


def _require_demo(root: Path, action: str, target: dict, body: dict) -> None:
    """A Demo-only control (authority.Local) saves, removes and binds only `demo` keys and prepares and launches only
    `demo` runs; STOP and maintenance stay available."""
    if action in {"credential_save", "credential_remove"}:
        environment = target["environment"]
    elif action == "prepare":
        environment = body["config"]["environment"]
    elif action in LAUNCHES:
        environment = runs.read_manifest(root, target["run_id"], "config.environment")[1]["config"]["environment"]
    else:
        return
    if environment != "demo":
        raise state.fail("LIVE_DEMO_ONLY", "this Live control trades only Binance Demo Trading")


def _credential_ref(request_id: str) -> str:
    """A save's version reference: stable for this one upload intent, never a key fingerprint."""
    return hashlib.sha256(("live-credential:" + request_id).encode()).hexdigest()[:32]


def _require_unused(root: Path, request_id: str, action: str, target: dict) -> None:
    """A request ID names one operation: the effect rows it already made (a preparation or launch row, or a saved
    version) must be this action's on this target, else LIVE_REQUEST_CONFLICT. A STOP is not refused for a journal that
    cannot be read, as `live stop` is not: it makes no effect a repeated ID could double, and its run may hold a position."""
    def read(rows: Callable[..., list[dict]], *of) -> list[dict]:
        try:
            return rows(*of)
        except LiveRefusal:
            if action != "stop":
                raise
            return []

    made_rows = ((run_id, row) for run_id in state.listed(root) for row in read(runs.host_events, root / "runs" / run_id))
    for run_id, row in made_rows:
        if row.get("request_id") != request_id:
            continue
        made = "prepare" if row["event"] == "prepared" else next(
            (name for name, mode in LAUNCHES.items() if mode == row.get("mode")), None)
        if made != action or run_id != target.get("run_id"):
            raise state.fail("LIVE_REQUEST_CONFLICT", "request-id already names a different Live operation")
    # A save sent again is the same save only in its own environment.
    if any(row["credential_ref"] == _credential_ref(request_id)
           and (action != "credential_save" or environment != target.get("environment"))
           for environment in configuration.ENVIRONMENTS for row in read(credentials.events_locked, root, environment)):
        raise state.fail("LIVE_REQUEST_CONFLICT", "request-id already names a different Live operation")


def restart_interrupted_locked(root: Path, run_id: str, now_ns: int) -> dict | None:
    """Start an interrupted run again as itself (design §3.4), with the credential it was started with; past
    runs.RESTARTS_PER_HOUR the control records restart_limited once and waits until fewer are from the last hour."""
    directory = state.directory(root, run_id)
    if not runs.restarts_due(directory, now_ns):
        rows = state.events(directory / "lifecycle.jsonl")
        launched = max((index for index, row in enumerate(rows) if row["event"] == "launch_requested"), default=-1)
        if not any(row["event"] == "restart_limited" for row in rows[launched + 1:]):
            state.append(directory / "lifecycle.jsonl", "restart_limited", run_id)
        return None
    path = credentials.run_path_locked(root, run_id, "run")
    return runs.launch_locked(root, run_id, path, "run")


_KEY_CHECKED: dict[str, float] = {}  # run ID -> monotonic time of this control's latest check of its key


def key_check_due(run_id: str, now: float) -> bool:
    return now - _KEY_CHECKED.get(run_id, float("-inf")) >= key.CHECK_SECONDS


def read_key(root: Path, run_id: str) -> str | None:
    """A running run's key read for check_key_locked: the refusal's code, None when it passed. Its round trips to
    Binance (minutes on a stalled network) are made with no account lock, which STOP waits for (#4995); a shared lock
    names the file only. The check refuses nothing, so it may journal what this read found. A run whose declared
    inputs are damaged is refused, not told as a key that failed: its key is not read (#6176)."""
    with state.existing(root):
        environment = runs.read_manifest(root, run_id, "config.environment")[1]["config"]["environment"]
    try:
        with state.existing(root):
            path = credentials.run_path_locked(root, run_id, "run")
        key.require_limits(path, environment)
    except LiveRefusal as exc:
        return exc.code
    return None


def check_key_locked(root: Path, run_id: str, now: float, code: str | None) -> None:
    """While a run trades, read its key's permissions every key.CHECK_SECONDS (design §3.9; read_key). A key that can
    withdraw, lost its IP restriction or cannot be read is journalled (`key_check_failed`, once per cause) and the user
    told; the run goes on, since stopping it would close its positions. A later pass is journalled once
    (`key_check_passed`)."""
    if not key_check_due(run_id, now):
        return
    _KEY_CHECKED[run_id] = now
    directory = state.directory(root, run_id)
    last = next((row for row in reversed(state.events(directory / "lifecycle.jsonl"))
                 if row["event"] in runs.KEY_EVENTS), None)
    failed = last is not None and last["event"] == "key_check_failed"
    if code is not None and not (failed and last is not None and last.get("code") == code):
        state.append(directory / "lifecycle.jsonl", "key_check_failed", run_id, code=code)
    elif code is None and failed:
        state.append(directory / "lifecycle.jsonl", "key_check_passed", run_id)


def execute(config: configuration.Configuration, action: str, target: str | None, body: dict, *,
            binding: release.Binding | None = None) -> tuple[int, dict]:
    """Called only by `live web-command` for the paired Web, never a general command-line proxy."""
    if config.admission_only and action not in ("history", "material"):  # it holds no account, key, run or chat
        return 403, error("LIVE_ADMISSION_ONLY", body.get("request_id") if isinstance(body, dict) else None)
    if action in notify.ACTIONS:
        # Notification settings are not account operations: no request ID or journal. The release admission (as for
        # maintenance) is checked before any Telegram call and again, under the account lock, around each settings
        # write; the account lock is never held across a Telegram call.
        try:
            scope = authority.retained(config, binding)
            if config.execution_only and action != "notify_test":  # a change sent over SSH names it (design §8.5)
                if not isinstance(body, dict) or "passphrase" not in body:
                    raise configuration.fail()
                given = body["passphrase"]
                body = {name: value for name, value in body.items() if name != "passphrase"}
            with scope.mutation(maintenance=True) as root:
                if config.execution_only and action != "notify_test":
                    passphrase.require_locked(root, action, given)
            admitted = partial(scope.mutation, maintenance=True)
            return 200, {"ok": True, "data": {"notify": notify.execute(config, action, body, admitted=admitted)}}
        except Exception as exc:
            code = code_of(exc)
            return (503 if code == "LIVE_RELEASE_UNAVAILABLE" else 502 if code == "LIVE_NOTIFY_TELEGRAM"
                    else 400 if isinstance(exc, LiveRefusal) else 500), error(code)
    if action in ("history", "material"):  # reads, not operations: no request ID, account lock or release admission
        try:
            ref = configuration.text(target, configuration.CANDIDATE)
            if action == "history":
                return 200, {"ok": True, "data": history_view(config, ref)}
            if not config.admission_only:  # only for the IDE's remote Live (live.serve MATERIAL)
                raise configuration.fail()
            configuration.fields(body, {"symbols", "leverage"})
            return 200, {"ok": True, "data": material(config, ref, configuration.symbols(body["symbols"]),
                                                      body["leverage"])}
        except Exception as exc:
            code = code_of(exc)
            return read_status(code), error(code)
    request_id = body.get("request_id") if isinstance(body, dict) else None
    try:
        if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
            raise state.fail("LIVE_REQUEST_ID", "provide one valid request identifier")
        if action == "prepare":
            configuration.fields(body, {"request_id", "run_id", "candidate", "symbols", "credential_ref", "config",
                                        *(("dossier",) if config.execution_only else ())})
            configuration.text(body["run_id"], state.RUN_ID)
            configuration.text(body["candidate"], configuration.CANDIDATE)
            configuration.symbols(body["symbols"])
            configuration.text(body["credential_ref"], credentials.REF)
            configuration.run_config(body["config"])
            subject = {"run_id": body["run_id"], "credential_ref": body["credential_ref"]}
        elif action == "credential_save":
            configuration.fields(body, {"request_id", "environment", "api_key", "api_secret"})
            subject = {"credential_ref": _credential_ref(request_id),
                       "environment": configuration.environment(body["environment"])}
        elif action == "credential_remove":
            configuration.fields(body, {"request_id", "environment"})
            subject = {"credential_ref": configuration.text(target, credentials.REF),
                       "environment": configuration.environment(body["environment"])}
        elif action in RUN_ACTIONS:
            configuration.fields(body, {"request_id"} if action != "start" else {
                "request_id", "confirm_real_orders", *(("passphrase", "paper") if config.execution_only else ())})
            if action == "start":
                configuration.text(body["confirm_real_orders"], configuration.DIGEST)
                if config.execution_only and not (
                        body["passphrase"] is None or isinstance(body["passphrase"], str)
                        and len(body["passphrase"]) <= passphrase.LONGEST):
                    raise configuration.fail()
            subject = {"run_id": configuration.text(target, state.RUN_ID)}
        else:
            raise configuration.fail()
        scope = authority.retained(config, binding)
        live_code = _replay_code(config, subject["run_id"]) if action == "start" and config.execution_only else None
        staged: Path | Exception | None = None
        if action == "prepare" and (not scope.demo_only or body["config"]["environment"] == "demo"):
            try:
                staged = _stage(config, body, request_id)
            except Exception as exc:  # reported after the checks below, as a preparation under the lock would be
                staged = exc
        try:
            # One account lock around the check, the admission and the effect: a request sent twice at once runs once.
            with scope.serialized(config.root) as root:
                _require_unused(root, request_id, action, subject)
                if action != "stop":  # STOP stays available during a release handover
                    scope.admit_locked(root)
                if scope.demo_only:
                    _require_demo(root, action, subject, body)
                _operation(config, action, subject, body, root, request_id, staged, live_code)
        finally:
            if isinstance(staged, Path):
                runs.clear_staging(staged)  # not published: nothing of it is kept
        return (202 if action in LAUNCHES else 200), {
            "ok": True, "data": {"request_id": request_id, "action": action, **subject}}
    except Exception as exc:
        code = code_of(exc)
        status = (503 if code == "LIVE_RELEASE_UNAVAILABLE" else
                  409 if code in {"LIVE_REQUEST_CONFLICT", "LIVE_CREDENTIAL_BUSY",
                                 "LIVE_CREDENTIAL_CHANGED", "LIVE_ACCOUNT_OWNED"}
                  else 400 if isinstance(exc, LiveRefusal) else 500)
        return status, error(code, request_id if isinstance(request_id, str) else None, exc)
