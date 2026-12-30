"""A research world on a throwaway Dolt service for the registration tests: a research line,
published candidates, sealed native prechecks with independent reviews, and stand-ins for the
runtime, market and economic-evidence seams. Never the active ledger.

`World.close()` stops the service and removes every directory the world (and the code under test,
through the patched temporary root) created.
"""

from __future__ import annotations

from datetime import date
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

from ledger import db, evidence, judgments, lines, strategies, trials
from shared.refusals import refuse
from market import universe
from registration import precheck, register, seams
from tests.ledger.dolt import (DAY, IDENTITY, JAN, MARKET_DAY, RUNTIME, Service, context, coverage, january,
                               market as line_market, prechecked, sha, source)


OTHER_DAY = "n" * 32
DEC31 = JAN - DAY  # 2025-12-31T00:00:00Z
FEB = JAN + 31 * DAY
LINE_WINDOW = {"start": DEC31, "trade_start": JAN, "end": FEB}
RUNNER_WINDOW = ["--start", "2025-12-31T00:00:00Z", "--trade-start", "2026-01-01T00:00:00Z", "--end",
                 "2026-02-01T00:00:00Z"]
RUNNER_ARGV = [*RUNNER_WINDOW, "--universe", "pool"]
SYMBOLS = ["AAAUSDT", "BBBUSDT"]
MONTHS = ["2025-11", "2025-12", "2026-01", "2026-02"]
ACCOUNT = {"starting_balance_usdt": "100000", "execution": "bars", "default_leverage": "3", "oms_type": "HEDGING",
           "fees": "assumed-v1"}
DESIGN = {"method": "paired-circular-log-mean-v1", "block_days": 5, "resamples": 999, "inner_resamples": 99,
          "seed": 7, "alpha": 0.05, "minimum_effect": 0.01, "design_reason": "five-day blocks for weekly cycles"}
OUTCOMES = {"improved": "refine further", "not_significant": "keep priority, change control",
            "loss": "lower priority", "zero_activity": "check the volume cap", "invalid": "fix and retry"}


def config(symbols=SYMBOLS, start="2025-12-31T00:00:00Z", trade_start="2026-01-01T00:00:00Z",
           end="2026-02-01T00:00:00Z", account=ACCOUNT, root="/tmp/export-somewhere") -> dict:
    """An effective configuration with the engine's window keys; the fixtures replay daily bars."""
    return {"runtime_contract": IDENTITY["runtime_contract"], "execution_bar_minutes": 1440, "start": start,
            "end": end, "trade_start": trade_start, "symbols": list(symbols), "account": dict(account),
            "market_root": root, "universe_path": root + "/membership.json"}



def stored_body(body: dict, changed: list[str]) -> dict:
    """The body registration stores for `body`: its written keys and the changed duties it derives."""
    return {**{key: body[key] for key in register.BODY_KEYS if key in body}, "changed_duties": changed}

class FakeMarket:
    """A market stand-in: market days hold (month, symbol) universe rows; exports write
    deterministic files under the (patched) temporary root."""

    name = "market"

    def __init__(self, market_days: dict[str, list[tuple[str, str]]], timeframe: str = "1m"):
        self.market_days, self.timeframe, self.exports = market_days, timeframe, 0

    def resolve_day(self, at):
        if at is None:  # the head: the newest day, as market.resolve_day resolves it
            return max(self.market_days)
        if at not in self.market_days:
            raise refuse("MARKET_DAY_UNRESOLVED", f"no market day {at!r}", missing=(str(at),))
        return at

    def universe_rule(self, market_day):
        return "usdt-perp-listed30d-v1"

    def days(self, market_day):
        return date.fromisoformat(min(month for month, _ in self.market_days[market_day]) + "-01"), date(2026, 3, 31)

    def universe_month(self, market_day):
        return list(self.market_days[market_day])

    def listed_day(self, market_day, symbol):
        """The first day of the contract's first universe month, unless `listed` names the contract."""
        months = [month for month, member in self.market_days[market_day] if member == symbol]
        given = getattr(self, "listed", {})
        return given[symbol] if symbol in given else date.fromisoformat(min(months) + "-01") if months else None

    def track_months(self, market_day, table):
        """Every universe member holds every contract table in its months, unless `tracks` names the table."""
        return list(getattr(self, "tracks", {}).get(table, self.market_days[market_day]))

    def klines_unimported(self, market_day, end_ms, symbols, intervals=None):
        return dict(getattr(self, "unimported", {}))

    def membership_path(self, market_day, window_end):
        return {"universe_rule": "usdt-perp-listed30d-v1", "membership": universe.merge_months(
            [(date.fromisoformat(month + "-01"), symbol) for month, symbol in self.market_days[market_day]])}

    def export_catalogs(self, market_day, symbols, start_ns, end_ns, episodes, lifecycle_files, fresh, *, root=None, tracks=(),
                        split_halts=True, terms_day=None, settlements=None, notices=None):
        self.exports += 1
        if root is not None:
            root.mkdir(parents=True, exist_ok=True)
        root = Path(tempfile.mkdtemp(prefix="export-", dir=root))
        receipts = {}
        for symbol in symbols:
            (root / symbol).mkdir()
            # As the real exporter's: a window's bytes do not name the market day, so a later day exports the same
            # inputs (export_content_sha256) for a window inside both days' data (#5297).
            (root / symbol / "bars.parquet").write_bytes(f"{symbol}:{start_ns}:{end_ns}".encode())
            receipts[symbol] = {"symbol": symbol, "market_day": market_day, "timeframe": self.timeframe, "start_ns": start_ns,
                                "end_ns": end_ns, "assumed": {"taker_fee": "0.0005"},
                                "pieces": [{"episode": (episodes or {}).get(symbol)}]}
            (root / symbol / "export.json").write_text(json.dumps(receipts[symbol], indent=1))
        for name, data in (lifecycle_files or {}).items():
            (root / "lifecycle-evidence" / name).parent.mkdir(parents=True, exist_ok=True)
            (root / "lifecycle-evidence" / name).write_bytes(data)
        return {"root": root, "receipts": receipts}

    def validate_lifecycle(self, body, market_day, files):
        if not isinstance(body, dict) or body.get("market_day") != market_day:
            raise refuse("LIFECYCLE_INPUT", "the lifecycle manifest is bound to another market day")
        return body.get("episodes", {})


def months_rows(months=MONTHS, symbols=SYMBOLS) -> list[tuple[str, str]]:
    return [(month, symbol) for month in months for symbol in symbols]


class Qualification:
    """A stand-in for registration.require / assess: runs listed in `unavailable` lack evidence."""

    def __init__(self):
        self.unavailable: set[int] = set()

    def assess(self, conn, run, **options):
        available = run["trial_id"] not in self.unavailable
        return {"economic_evidence_available": available, "reasons": [] if available else ["zero_fills"]}

    def require(self, conn, run):
        value = self.assess(conn, run)
        if not value["economic_evidence_available"]:
            raise refuse("ECONOMIC_EVIDENCE_UNAVAILABLE", f"run {run['trial_id']} has no economic evidence",
                         missing=(str(run["trial_id"]),))
        return value


def inspect_stand_in(identity, runner_argv, inputs, *_):
    return {"runtime_contract": identity["runtime_contract"],
            "effective_config": config(symbols=inputs["symbols"], root=str(inputs["root"]))}


def capture(conn, trial_id: int, source_bytes: bytes, purpose: str = "precheck", native_exit: int = 0,
            audit_exit: int | None = 0, outcome: str = "completed", runtime_errors: bytes = b"",
            extra: dict[str, bytes] | None = None, fingerprint: dict | None = None) -> str:
    """Seal the trial's capture as execution.seal_capture writes it: the trial_capture row with each stage and the
    outcome, a trial_file row per file (the source and the coverage receipt hashed) and the captured bytes in
    trial-<id>-capture."""
    files = {"native.stdout.txt": b"native ran\n", "native.stderr.txt": b"",
             "reports/runtime_failures.jsonl": runtime_errors, **(extra or {})}
    if audit_exit is not None:
        files.update({"audit.stdout.txt": b"audit ran\n", "audit/audit.json": b'{"passed": true}'})
    if fingerprint is not None:
        files["fingerprint/fingerprint.json"] = json.dumps(fingerprint, sort_keys=True, indent=2).encode() + b"\n"
    rows, stored = [], {}
    for path, data in files.items():
        rows.append((trial_id, path, "captured" if data else "captured_empty", None, None))
        if data:
            stored[path] = data
    if audit_exit is None:
        rows.append((trial_id, "audit.stdout.txt", "not_started", None, None))
    receipt = evidence.load_bundle(conn, f"trial-{trial_id}-start")["files"]["input-coverage.json"]
    for path, data in (("source/strategy.py", source_bytes), ("input-coverage.json", receipt)):
        rows.append((trial_id, path, "hashed", hashlib.sha256(data).hexdigest(), len(data)))
    audit = (None, None) if audit_exit is None else ("exited", audit_exit)
    printed = ("exited", 0) if fingerprint is not None else (None, None)
    bundle = f"trial-{trial_id}-capture"

    def insert(c, op):
        c.rows("INSERT INTO trial_capture (trial_id, native_state, native_exit_code, audit_state, audit_exit_code, "
               "fingerprint_state, fingerprint_exit_code, outcome_kind, outcome_detail) "
               "VALUES (%s, 'exited', %s, %s, %s, %s, %s, %s, NULL)",
               (trial_id, native_exit, *audit, *printed, outcome))
        c.many("INSERT INTO trial_file (trial_id, path, status, sha256, length) VALUES (%s, %s, %s, %s, %s)",
               sorted(rows, key=lambda row: row[1]))
        if stored:
            evidence.write_files(c, bundle, stored, kind="capture", trial_id=trial_id)
        return {"bundle": bundle}

    db.write(conn, "seal_fixture", {"trial_id": trial_id}, "trial_capture", insert, key=("trial_id", trial_id))
    return bundle


class World:
    """One service, one research ledger and a selected line; helpers build the records around it."""

    def __init__(self, name: str = "registration"):
        self.service = Service()
        try:
            self.tmp = self.service.root / "tmp"
            self.tmp.mkdir()
            self._tempdir = patch.object(tempfile, "tempdir", str(self.tmp))
            self._tempdir.start()
            self.market = FakeMarket({MARKET_DAY: months_rows(), OTHER_DAY: months_rows()})
            self.qualification = Qualification()
            self.checkout = clean_checkout(self.service.root / "checkout")
            self.warmup: dict = {}  # each grid source's declared WARMUP (registration.register.closing_warmup)
            self._seams = seams.use(resolve_runtime=lambda ref: dict(IDENTITY), inspect_runtime=inspect_stand_in,
                                    planned=lambda identity, argv, inputs, sources, held: [None] * len(sources),
                                    declared_warmup=lambda identity, source, entry_class: self.declared(),
                                    checkout=lambda: self.checkout,
                                    market=lambda profile: profile, qualification_require=self.qualification.require,
                                    qualification_assess=self.qualification.assess)
            self._seams.__enter__()
            self.profile = self.service.ledger(name)
            self.conn = db.connect(self.profile, "writer")
            strategies.publish_candidate(self.profile, source("root"), "rsi", "Fixture", "the line's start")
            # January 2026 is the development period for the world's life: a line's and a precheck's (whose
            # rule's three-year period lies before the fixtures' market)
            self._period = january()
            self._period.start()
            self.line = lines.select_line(self.conn, MARKET_DAY, "rsi@1", slug="rsi-root",
                                          market=line_market(latest_complete_day=date(2026, 3, 31)),
                                          precheck=prechecked(source("root")))
            self.counter = 0
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        try:
            if getattr(self, "conn", None) is not None:
                self.conn.close()
            if getattr(self, "_seams", None) is not None:
                self._seams.__exit__(None, None, None)
            if getattr(self, "_tempdir", None) is not None:
                self._tempdir.stop()
            if getattr(self, "_period", None) is not None:
                self._period.stop()
        finally:
            self.service.close()

    def declared(self) -> dict:
        if isinstance(self.warmup, Exception):
            raise self.warmup
        return dict(self.warmup)

    # Candidates and prechecks

    def publish(self, tag: str, parent: str | None = "rsi@1", difference: str | None = "cap volume at 5%",
                changed: tuple[str, ...] = ("G3",)) -> dict:
        """A candidate whose header changes the `changed` duty lines of a root's (none for a root)."""
        data = source(tag, *(changed if parent else ()))
        published = strategies.publish_candidate(self.profile, data, "rsi", "Fixture", f"variant {tag}",
                                                 parent=parent, difference=difference if parent else None)
        return {**published, "source": data}

    def workdir(self) -> str:
        self.counter += 1
        path = self.tmp / f"replay-{self.counter}"
        path.mkdir()
        return str(path)

    def start(self, data: bytes) -> dict:
        """A start context in a fresh working directory whose runner argv names it: two replays with equal
        inputs are two trials (open_trial replays a start of equal argv and inputs)."""
        workdir = self.workdir()
        return {**context(data, workdir), "argv": [*context(data)["argv"], "--output", f"/work/{Path(workdir).name}"]}

    def open_precheck(self, data: bytes, identity_overrides: dict | None = None, effective_config: dict | None = None,
                      runtime: dict | None = None, days: int = 2, purpose: str = "precheck") -> int:
        """A precheck (or another `purpose`) trading `days` days from 2026-01-06."""
        identity = {"symbols": ["AAAUSDT"], **(identity_overrides or {})}
        effective = effective_config or config(symbols=["AAAUSDT"], start="2026-01-05T00:00:00Z",
                                               trade_start="2026-01-06T00:00:00Z", end="2026-01-08T00:00:00Z")
        return trials.open_trial(self.conn, purpose, sha(data), runtime or RUNTIME,
                                 coverage(effective_config=effective, **identity),
                                 {"start": JAN + 4 * DAY, "trade_start": JAN + 5 * DAY, "end": JAN + (5 + days) * DAY},
                                 self.start(data))["trial_id"]

    def review_body(self, trial_id: int, verdict: str = "passed", **items) -> dict:
        body = {"trial_id": trial_id, "verdict": verdict}
        for item in precheck.ITEMS:
            body[item] = items.get(item, {"status": "passed", "note": f"{item} checked against the capture"})
        return body

    def prechecked(self, data: bytes, days: int = 2, **capture_options) -> int:
        """Precheck, seal and review a source; returns the review ID."""
        trial_id = self.open_precheck(data, days=days)
        capture(self.conn, trial_id, data, **capture_options)
        return precheck.record_review(self.profile, self.review_body(trial_id), "reviewer-b")["review_id"]

    # Registrations

    def body(self, grid: list[str], reviews: dict[str, int], control_trial_id: int | None = None,
             duties: list[str] | None = None, **overrides) -> dict:
        mechanism = [{"slice": "capital_scaled", "measure": "unit_return", "direction": "up", "duty": duty,
                      "reason": "smaller orders fill closer to the signal"} for duty in (duties or [])]
        body = {"prediction": {"mechanism": mechanism, "outcomes": dict(OUTCOMES)}, "control_trial_id": control_trial_id,
                "rationale": {"external": "", "local": "the parent fills large orders late",
                              "conjecture": "capacity limits the edge"},
                "sources": [], "comparison": dict(DESIGN),
                "grid": list(grid), "conditions": "the full pool in the development window",
                "prechecks": dict(reviews)}
        body.update(overrides)
        if "comparison" not in overrides and body["control_trial_id"] is None:
            body["comparison"] = None  # a design only with a control run
        return body

    def register(self, body: dict, **kwargs) -> dict:
        return register.register(self.profile, body, None, kwargs.pop("market", self.market),
                                 kwargs.pop("runner_argv", RUNNER_ARGV), **kwargs)

    def plan(self, registration_id: int) -> dict:
        return register.load_registration(self.conn, registration_id)

    def receipt(self, registration_id: int, effective_config: dict | None = None, **identity) -> bytes:
        """A coverage receipt with the registration's execution identity (`identity` and `effective_config`
        override it)."""
        execution = self.plan(registration_id)["execution"]
        given = {"market_day": execution["market_day"], "universe_rule": execution["universe_rule"],
                 "export_content_sha256": execution["export_sha256"], "symbols": list(SYMBOLS),
                 **({"lifecycle_bundle": execution["lifecycle_bundle"]} if execution["lifecycle_bundle"] else {}),
                 **identity}
        return coverage(effective_config=effective_config or config(), **given)

    def research_trial(self, registration_id: int, data: bytes, receipt: bytes | None = None, window: dict | None = None,
                       binder=None, runtime: dict | None = None) -> int:
        """Open a research trial bound through registration.bind, its start receipt `receipt` (default: the
        registration's execution identity); returns its trial ID."""
        return trials.open_trial(
            self.conn, "research", sha(data), runtime or RUNTIME, receipt or self.receipt(registration_id),
            window or LINE_WINDOW, self.start(data),
            binder or register.Binder(registration_id, sha(data)))["trial_id"]

    def seal_run(self, trial_id: int, status: str = "passed", fills: int | None = None) -> int:
        """A run row; a passed one's reading holds a real_fills fact counting `fills` fills, none without `fills`."""
        def insert(conn, op):
            passed = status == "passed"
            fact = {} if fills is None else {
                "activity": {"real_fills": {"passed": fills > 0, "code": None if fills else "NO_FILLS", "count": fills}}}
            conn.rows("INSERT INTO run (trial_id, failure_reasons, fingerprints, report, product_commit, op_id) "
                      "VALUES (%s, %s, %s, %s, %s, %s)",
                      (trial_id, None if passed else '[{"code": "AUDIT"}]', '{}' if passed else None,
                       json.dumps(fact) if passed else None, "f" * 40 if passed else None, op))
            return {"trial_id": trial_id}
        return db.write(self.conn, "ingest_fixture", {"trial_id": trial_id}, "run", insert)["record"]["trial_id"]

    def judge(self, kind: str, subjects=None) -> int:
        return judgments.add_judgment(self.profile, kind, self.line["line"], db.head_commit(self.conn),
                                      f"{kind} fixture", subjects=subjects)["judgment_id"]

    def seq(self) -> int:
        return self.service.sql(self.profile, "SELECT seq FROM ledger_head")[0][0]


def clean_checkout(root: Path) -> Path:
    """A Git work tree with one commit of one tracked file (product.py): the product checkout research registers
    and replays from, whose HEAD a run records."""
    root.mkdir()
    (root / "product.py").write_text("PRODUCT = 1\n")
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_GLOBAL": "/dev/null",
           "GIT_CONFIG_SYSTEM": "/dev/null",
           "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"}
    for argv in (["init", "-q"], ["add", "product.py"], ["commit", "-q", "-m", "product"]):
        subprocess.run(["git", *argv], cwd=root, env=env, check=True, capture_output=True)
    return root
