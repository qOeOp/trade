"""The release tick's failure notices: what fails outside Live, sent from the host to the chat the Live page bound."""

import contextlib
from datetime import UTC, datetime
import json
from pathlib import Path
import re
import shutil
import sys
import time

from .control import NOTICED
from .generation import JOURNAL
from .live_configuration import ROOT
from .durable import durable_json
from .release_host import LEDGER, NOTICE_TEXT, SERVICES
from .telegram import RETRIED, Failure, settings, telegram


# What it may quote from the last output of market-import's health check (market/health.py check), the one check
# that prints only its own reason, and from a Paper run's in-run comparison (crosscheck.rerun.divergence): words,
# numbers, kinds and scopes.
HEALTH_TEXT = re.compile(r"[A-Za-z0-9_.@:+/(),; -]{1,300}\Z")
QUOTED_HEALTH = frozenset({"market-import"})
# A sealed Paper run that ended by itself is noticed for a day after its end: older ends were sealed before this
# notice existed or were already noticed, and the seal keeps each one's reasons.
ENDED_NS = 86400 * 10**9
ASKED = frozenset({"STOP_FILE", "DURATION"})  # the user's Stop, and the duration the user set at its start
# A running Paper run whose last one-minute bar, or before its first bar its scheduled start, is this old: its runner
# is up but its data stopped or never started (the Paper page says so after two minutes); half an hour leaves a host
# restart or a release's switch room to catch up.
STALLED_NS = 1800 * 10**9
LEDGER_LAG_SECONDS = 1800  # the ledger service retries a publish and Paper's backup every 5 minutes: six retries have failed
# Free disk space: told below LOW, and again only after it was back above CLEAR, so a disk at the limit is one notice.
LOW_BYTES, CLEAR_BYTES = 10 * 2**30, 15 * 2**30
# What the routed Web serves beside its own pages, each read through the router every tick (doctor 20261116-03). The
# Live control's listing carries the Live pages' mark prices (live/prices.py), in the Market overview's place.
WEB_HEALTH = (("/api/live", "The Live control"), ("/api/paper/health", "The Paper controller"))
# What an unhealthy compose service's own health check says (deploy/compose.yaml), where it has words of its own.
UNHEALTHY = {"ledger": "its check cannot read the research ledger",
             "market-import": "an import is stopped or lagging, or its status is a day old"}


class Notices:
    """Failures outside Live, sent to the chat the Live page bound (deploy/telegram.py): a release tick that failed;
    an admitted version that waits for the host (deploy/release.py Release.waits); a routed Web that does not
    answer, or whose Live control or Paper controller is not healthy behind it; a long-lived compose service
    (release_host.SERVICES) that exists and does not run, is unhealthy, was killed out of memory or restarted (not while
    a cutover's archive steps have some stopped); a Paper run that stopped and could not resume, that is running without a bar for STALLED_NS, that is
    held with a position no working stop protects (paper.serve unprotected), whose in-run comparison after a due UTC day
    boundary diverged from its replay, failed twice in a row or waited past a boundary (paper.parity), or that ended by itself (a refusal, a
    runner exit, a stop the user did not ask for); a research ledger whose publish has failed
    for LEDGER_LAG_SECONDS or whose origin history changed elsewhere (not while the admitted version waits for its new
    data generation, whose line's ledger replaced main); a Paper database whose backup has failed as long; a host disk
    with little free space; a compose service that does not follow the
    active version (deploy/services.py `drift`); and, once per version, the routed version against its admitted
    record (deploy/services.py `settled`).

    Each kind the tick observed replaces that kind's facts; one it could not observe keeps what was sent. A fact
    is sent when it first appears and again only after it has cleared. Without a saved token nothing is sent
    and nothing is marked sent. Sending never raises into the tick. Each new fact's text is also printed with its
    outcome to the tick's log (`journalctl -u trade-release.service`), since notices.json keeps only the keys.

    A tick that cannot save what it sends (a full disk) would send it again every tick. It sends one message with
    everything new instead, and the ticks after it only log until the record can be saved: the record set aside under
    HELD says that message went out, since a rename needs no free space.
    """

    HELD = "notices.held.json"

    def __init__(self, state: Path, call=telegram, log=lambda line: print(line, flush=True), now=time.time_ns):
        self.state, self.call, self.log, self.now = state, call, log, now
        self.found: dict[str, dict[str, str]] = {}

    def observe(self, kind: str, facts: dict[str, str]) -> None:
        self.found[kind] = facts

    def released(self, summary: str | None, key: str | None = None) -> None:
        """The tick's outcome: None when it succeeded, else its failure_summary (deploy/release.py), sent
        once for its `key` (a ReleaseRefusal's), else for its text."""
        if summary is None:
            self.observe("unit", {})  # a failed unit (`ended`) may be told again once it fails again
        self.observe("release", {} if summary is None else {
            f"release:{key or summary}": f"Release tick failed on the host: {summary}. Web and the Paper controller "
                                  "each stay on the route they last committed; see journalctl -u "
                                  "trade-release.service."})

    def ended(self, result: str | None, status: str | None) -> None:
        """trade-release.service ended failed (`OnFailure=`, trade-release-failed.service): systemd's MONITOR_SERVICE_RESULT
        and MONITOR_EXIT_STATUS. A tick that ran to its own notices exits NOTICED and is not told again; a tick that
        timed out, was killed, or failed before or outside them (the launcher, the lock, the env file) is. Sent once
        until a tick succeeds (`released(None)`)."""
        if result == "exit-code" and status == str(NOTICED):
            return
        said = (f"{result if result and NOTICE_TEXT.fullmatch(result) else 'unknown result'}"
                + (f", exit status {status}" if status and status.isdigit() else ""))
        self.observe("unit", {"unit:failed": (
            f"The release tick on the host failed without sending its own notice ({said}). Releases and these "
            "notices wait for a tick that succeeds; see journalctl -u trade-release.service.")})

    def watch(self, probe, condition, new_line=lambda: False) -> None:
        """Read the routed Web's health, then Paper runs and the ledger's publication from the active Web, and the
        compose services' containers. `probe(path, routed=False)` is the active Web's facts at `path`, read through
        the router when `routed`; `condition(container)` is DockerHost.condition; `new_line()` says whether the
        admitted version is of another line than the routed one (generation.new_line), asked only of a diverged
        ledger. While a cutover is at its archive steps (`archiving`) it stopped the ledger itself, so neither the
        Paper controller's health nor the services are read."""
        archiving = self.archiving()  # the cutover stopped the ledger itself: what it stopped is unknown this tick
        failing = {}
        for path, name in WEB_HEALTH:
            if archiving and path == "/api/paper/health":
                continue  # the Paper controller reads the ledger
            try:
                value = probe(path, routed=True)
                healthy = value["status"] == 200 and bool(value.get("ok", True))
            except Exception:
                healthy = False  # a Web that does not answer is the fact, not an unknown
            if not healthy:
                failing[f"web:{path}"] = (f"{name} does not answer healthy through the routed Web ({path}); its "
                                          "part of the IDE is unavailable.")
        if len(failing) == len(WEB_HEALTH):
            failing = {"web:unreachable": "The routed Web does not answer on the host: its Live and Paper "
                                          "health probes all fail, so the IDE is unavailable. See docker ps "
                                          "and the active Web container's log."}
        self.observe("web", failing)
        for service, container, _ in () if archiving else SERVICES:
            # Each on its own: one that Docker cannot show is unknown this tick (what was sent of it stays sent) and
            # hides no other.
            with contextlib.suppress(Exception):
                self.observe(f"service:{service}", self.service(service, container, condition(container)))
        if not archiving:
            with contextlib.suppress(Exception):
                self.observe("backup", self.backup(condition(LEDGER)))
        try:
            paper = {}
            for run in probe("/api/paper/runs")["runs"]:
                candidate, paper_id = run.get("candidate"), int(run["id"])
                named = f" ({candidate})" if isinstance(candidate, str) and NOTICE_TEXT.fullmatch(candidate) else ""
                code = run.get("recovery")
                if code not in (None, "PAPER_LIFECYCLE_BUSY"):  # waiting behind another operation: tried again
                    code = code if isinstance(code, str) and NOTICE_TEXT.fullmatch(code) else "other"
                    paper[f"paper:{paper_id}:{code}"] = (
                        f"Paper run {paper_id}{named} stopped and could not resume: {code}. It stays stopped "
                        "with its account and originals; see the Paper page.")
                stop, stopped, reasons = run.get("stop_reason"), run.get("stopped_ns"), run.get("reasons") or []
                if (run.get("state") == "sealed" and type(stopped) is int and self.now() - stopped <= ENDED_NS
                        and stop not in ASKED and "START_FAILED" not in reasons):
                    stop = stop if isinstance(stop, str) and NOTICE_TEXT.fullmatch(stop) else \
                        "no_summary" if stop is None else "other"
                    shown = [reason for reason in reasons if isinstance(reason, str) and NOTICE_TEXT.fullmatch(reason)]
                    paper[f"paper:{paper_id}:ended:{stop}"] = (
                        f"Paper run {paper_id}{named} ended by itself: {stop}. It is sealed with its journal and "
                        f"runner log ({', '.join(shown[:8]) or 'no reasons'}); see the Paper page.")
                last, start = run.get("last"), run.get("start")
                since = last if type(last) is int else start if last is None and type(start) is int else None
                if run.get("state") == "running" and since is not None and self.now() - since >= STALLED_NS:
                    minutes = (self.now() - since) // (60 * 10**9)
                    paper[f"paper:{paper_id}:stalled"] = (
                        f"Paper run {paper_id}{named} is running but has had no bar for {minutes} minutes. Its "
                        "runner is up and its data stopped; see the Paper page and the runner log." if last is not None
                        else f"Paper run {paper_id}{named} is running but its first bar has not come {minutes} "
                        "minutes after its scheduled start. Its runner is up and its data never started; see the "
                        "Paper page and the runner log.")
                parity = run.get("parity") or {}
                boundary = parity.get("boundary") if isinstance(parity.get("boundary"), str) and \
                    NOTICE_TEXT.fullmatch(parity["boundary"]) else "a day boundary"
                if parity.get("state") == "diverged":  # Gate B (paper.parity)
                    why = parity.get("reason")
                    why = why if isinstance(why, str) and HEALTH_TEXT.fullmatch(why) else "a difference with no known cause"
                    paper[f"paper:{paper_id}:diverged"] = (
                        f"Paper run {paper_id}{named} decides unlike its replay up to {boundary}: {why}. It keeps "
                        "running; see the Paper page and the comparison.")
                failures = parity.get("failures")
                # Two failed tries in a row (hourly retries included), or a boundary passed waiting for memory.
                if type(failures) is int and (parity.get("state") in ("failed", "comparing") and failures >= 2 or
                                              parity.get("state") == "waiting" and failures >= 1):
                    paper[f"paper:{paper_id}:parity-failed"] = (
                        f"Paper run {paper_id}{named} could not be compared with its replay {failures} times in a row "
                        f"(last at {boundary}): nothing checks it decides as its replay does; see the Paper page.")
                for position in run.get("unprotected") or ():
                    # Held after an interruption with no working stop: kept held, named at once (user 2026-11-17).
                    position = position if isinstance(position, str) and NOTICE_TEXT.fullmatch(position) else "other"
                    paper[f"paper:{paper_id}:unprotected:{position}"] = (
                        f"Paper run {paper_id}{named} is held after an interruption and its position {position} has "
                        "no working stop. It stays held until its other orders or a stop close it; see the Paper page.")
            self.observe("paper", paper)
        except Exception:
            pass  # unknown this tick: what was sent stays sent
        try:
            ledger = probe("/api/about")["ledger"]
            if isinstance(ledger, dict):
                behind = ledger.get("behind_seconds")
                if ledger.get("diverged") is True and self.cutover(new_line):
                    facts = {}  # main holds the new line's ledger; the old line's mirror holds no writes to publish
                elif ledger.get("diverged") is True:
                    facts = {"ledger:diverged": "The research ledger's origin history changed elsewhere; a "
                                                "publish retry cannot settle it. New writes stay unpublished."}
                elif ledger.get("unpublished") is True and type(behind) is int and behind >= LEDGER_LAG_SECONDS:
                    facts = {"ledger:behind": f"The research ledger has not been published for {behind // 60} "
                                              "minutes: its publish keeps failing (publish_failed)."}
                else:
                    facts = {}
                self.observe("ledger", facts)
        except Exception:
            pass

    def service(self, service: str, container: str, found: dict | None) -> dict[str, str]:
        """What is wrong with one compose service's container (`found`: DockerHost.condition)."""
        if found is None:
            return {}  # not deployed on this host
        services = {}
        if not found["running"]:
            services[f"service:{service}:stopped"] = (
                f"The {service} container is not running, and the release does not start a stopped service: see "
                f"docker logs {container}. Unless you stopped it on purpose, start it (docker start).")
        elif found["health"] == "unhealthy":
            output = found.get("output")
            said = output.strip() if service in QUOTED_HEALTH and isinstance(output, str) else ""
            services[f"service:{service}:unhealthy"] = (
                f"The {service} service reports unhealthy: {UNHEALTHY.get(service, 'its own health check fails')}"
                + (f" (its check: {said})." if HEALTH_TEXT.fullmatch(said) else "."))
        if found["oom"] is True:
            services[f"service:{service}:oom"] = (
                f"The {service} container was killed out of memory at its last exit.")
        restarts = found["restarts"]
        if type(restarts) is int and restarts > 0:
            step = 1 << (restarts.bit_length() - 1)  # 1, 2, 4, ...: a restart loop is not sent every tick
            services[f"service:{service}:restarted:{step}"] = (
                f"The {service} container has restarted {restarts} times since it was created; the next "
                f"notice comes at {2 * step}.")
        return services

    def backup(self, ledger: dict | None) -> dict[str, str]:
        """The Paper backup's delay, which the ledger service's health check prints (ledger/service.py check). Raises
        when it cannot be told, so what was sent stays sent: no answer, or a service not up for LEDGER_LAG_SECONDS yet,
        whose delay may be the time it was down."""
        if ledger is None:
            return {}  # not deployed on this host
        behind = json.loads(ledger["output"])["paper_backup_behind_seconds"]
        up = self.now() / 10**9 - datetime.fromisoformat(ledger["started"][:19] + "+00:00").timestamp()
        if type(behind) is not int or behind >= LEDGER_LAG_SECONDS > up:
            raise LookupError
        if behind < LEDGER_LAG_SECONDS:
            return {}
        return {"backup:paper": f"The Paper database has not been backed up for {behind // 60} minutes: its sync keeps "
                                "failing. That backup is the only copy of the Paper runs; see docker logs "
                                f"{LEDGER}."}

    def space(self, *paths: Path) -> None:
        """Free space on the disks that hold `paths`; one that cannot be read keeps what was sent of it."""
        with contextlib.suppress(Exception):  # unknown this tick: what was sent stays sent
            told, low, devices = self._record()[0].get("disk", []), {}, set()
            for path in paths:
                key = f"disk:{path}"
                try:
                    device, free = path.stat().st_dev, shutil.disk_usage(path).free
                except OSError:
                    free = 0 if key in told else CLEAR_BYTES
                else:
                    if device in devices:
                        continue
                    devices.add(device)
                if free < (CLEAR_BYTES if key in told else LOW_BYTES):
                    low[key] = (f"The host's disk that holds {path} has {free / 2**30:.1f} GiB free. Once it is full, "
                                "Live and Paper runs stop and the ledger refuses writes.")
            self.observe("disk", low)

    def archiving(self) -> bool:
        """Whether a cutover's journal is at its archive steps (deploy/generation.py Generation.step): it stopped the
        ledger and market import itself, and the next tick starts them; one that cannot start them fails that tick,
        which is noticed. An unreadable journal says no."""
        try:
            return json.loads((self.state / JOURNAL).read_text())["phase"] in ("archiving", "archived")
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def cutover(self, new_line) -> bool:
        """Whether the admitted version's new data generation is pending: it waited for it this tick
        (deploy/generation.py Generation.wait), or it is of another line than the routed version, which also holds
        while the release waits for Live before it asks. DoltHub's main may then already hold the new line's ledger,
        which the old line's mirror reads as a history changed elsewhere. An unreadable answer says no."""
        if any(key.startswith("wait:generation:") for key in self.found.get("wait", {})):
            return True
        try:
            return new_line() is True
        except Exception:
            return False

    def drifted(self, read) -> None:
        """What on the host does not follow the active version: `read()` is `drift`'s facts."""
        with contextlib.suppress(Exception):  # unknown this tick: what was sent stays sent
            self.observe("drift", read())

    def send(self) -> None:
        try:
            self._send()
        except Exception as error:  # the type only: a payload could carry what a file held
            print(f"Failure notices not sent: {type(error).__name__}", file=sys.stderr, flush=True)

    def _token(self) -> tuple[str, int] | None:
        return settings(self.state / ROOT / "notify")  # None until a Live page saves one

    def _record(self) -> tuple[dict, bool]:
        """What was sent, by kind, and whether the message that it can no longer be saved went out."""
        for name, held in (("notices.json", False), (self.HELD, True)):
            with contextlib.suppress(FileNotFoundError):
                return json.loads((self.state / name).read_text()), held
        return {}, False

    def _unsaved(self, held: bool, new: list[tuple[str, str, str]], error: OSError) -> None:
        """The one message of a host that cannot save its record (see the class)."""
        texts = [text for _, _, text in new]
        print(f"Failure notices cannot be saved ({type(error).__name__}): "
              f"{json.dumps(texts, ensure_ascii=False)}", file=sys.stderr, flush=True)
        found = None if held else self._token()
        if found is None:
            return
        path, aside = self.state / "notices.json", self.state / self.HELD
        path.rename(aside)  # first: what cannot be remembered is not sent
        try:
            self.call(found[0], "sendMessage", {"chat_id": found[1], "text": "\n".join((
                "The host cannot save which failure notices it sent (is its disk full?). Until it can, new ones are only "
                "in journalctl -u trade-release.service. New now:", *texts))[:4000]})
        except Failure:
            aside.rename(path)  # tried again next tick

    def _send(self) -> None:
        path = self.state / "notices.json"
        record, held = self._record()
        sent = {kind: set(keys) for kind, keys in record.items()}
        for kind, facts in self.found.items():
            sent[kind] = sent.get(kind, set()) & set(facts)  # a cleared fact may be sent again
        new = [(kind, key, text) for kind, facts in self.found.items()
               for key, text in facts.items() if key not in sent[kind]]
        if new or held or not path.exists():
            try:
                durable_json(path, record, mode=0o600)  # can what is sent now be saved?
            except OSError as error:
                return self._unsaved(held, new, error)
            (self.state / self.HELD).unlink(missing_ok=True)
        found = self._token() if new else None
        waiting = None  # a failure worth retrying: it and every later fact wait for the next tick, in order
        for kind, key, text in new:
            if found is None:
                outcome = "not sent: no Telegram chat saved"
            elif waiting is not None:
                outcome = f"not sent ({waiting}): retried next tick"
            else:
                token, chat = found
                try:
                    self.call(token, "sendMessage", {"chat_id": chat, "text": text[:4000]})
                    outcome = "sent"
                except Failure as error:
                    if error.status is None or not 400 <= error.status < 500 or error.status in RETRIED:
                        waiting, outcome = error.code, f"not sent ({error.code}): retried next tick"
                    else:
                        outcome = f"refused by Telegram ({error.code})"
                if waiting is None:
                    sent[kind].add(key)  # delivered, or the message refused by Telegram: retrying cannot deliver it
            moment = datetime.now(UTC).isoformat(timespec="seconds")
            self.log(f"Notice {moment} {kind} {key} {outcome}: {json.dumps(text, ensure_ascii=False)}")
        if {kind: sorted(keys) for kind, keys in sent.items()} != record:
            durable_json(path, {kind: sorted(keys) for kind, keys in sorted(sent.items())}, mode=0o600)
