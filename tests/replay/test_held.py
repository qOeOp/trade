"""replay.held (#5082): a Live segment's daily replay continues its held container only on an export that gives every
minute already replayed as the last one did, and checks itself against a replay from the start at ages 2, 4, 8, ..."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pyarrow as arrow
import pyarrow.parquet as parquet

from replay import held
from shared.errors import Refusal
from tests.engine.test_held import export
from tests.engine.test_stream import DAY, START

NS = 10**6
INSTRUCT, STATE = held._instruct, held.seams.state
DAY_ONE = (START + DAY) * NS


class SameDays(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.one, self.two = export(self.root / "one", 1), export(self.root / "two", 2)

    def tearDown(self):
        self.temp.cleanup()

    def bars(self, root: Path) -> Path:
        return next(root.glob("AAAUSDT/data/bars/*-1-MINUTE-*/*.parquet"))

    def test_a_later_export_of_the_same_minutes_continues_and_its_terms_are_left_to_the_engine(self):
        self.assertIsNone(held.same_days(self.one, self.two, DAY_ONE))
        self.assertIsNone(held.same_days(self.one, export(self.root / "terms", 2, margins=("0.5", "0.25")), DAY_ONE))

    def test_a_minute_already_replayed_given_otherwise_or_at_another_precision_restarts(self):
        path = self.bars(self.two)
        table = parquet.read_table(path)
        close = table["close"].to_pylist()
        close[10] = close[10] + 1
        changed = table.set_column(table.schema.get_field_index("close"), "close", arrow.array(close, table["close"].type))
        parquet.write_table(changed, path)
        self.assertIn("1-MINUTE", held.same_days(self.one, self.two, DAY_ONE))
        parquet.write_table(table.replace_schema_metadata({**table.schema.metadata, b"price_precision": b"9"}), path)
        self.assertIn("1-MINUTE", held.same_days(self.one, self.two, DAY_ONE))
        parquet.write_table(table, path)
        self.assertIsNone(held.same_days(self.one, self.two, DAY_ONE))
        self.bars(self.two).unlink()
        self.assertIn("1-MINUTE", held.same_days(self.one, self.two, DAY_ONE))

    def test_ages_checked_against_a_replay_from_the_start(self):
        self.assertEqual([cut for cut in range(1, 18) if held.checked(cut)], [2, 4, 8, 16])


class Replays(unittest.TestCase):
    """The held container played by a fake: each instruction's cut gets its reports and status at once."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.directory = self.root / "held"
        self.running, self.started, self.full, self.holds = set(), [], [], "engine/held.py"
        self.rebuild, self.diverged, self.said, self.exit, self.labels = False, False, [], 0, []
        patches = [mock.patch.object(held, "docker", side_effect=self.docker),
                   mock.patch.object(held.seams, "state", side_effect=lambda name: (
                       "running" if name in self.running else "", False)),
                   mock.patch.object(held, "same_days", side_effect=lambda old, new, end: self.differs),
                   held.registration_seams.use(
                       resolve_runtime=lambda ref: {"image_ref": ref},
                       inspect_runtime=lambda *args: self.said.append(args[4]) or {
                           "source_files_sha256": {self.holds: "0" * 64}}),
                   # #6271: the held container, which lives for days, is given no room label
                   held.seams.use(container_command=lambda identity, mounts, module, argv, name, memory=None:
                                  ["docker", "run", "--name", name, "image", *argv]),
                   mock.patch.object(held.entry, "_export", side_effect=self.exported),
                   mock.patch.object(held.entry, "_prepare", side_effect=self.prepared),
                   mock.patch.object(held.entry, "audited",
                                     side_effect=lambda identity, output, name, exit, *args: {"status": "passed",
                                                                                              "path": str(output)}),
                   mock.patch.object(held.entry, "replay_unrecorded", side_effect=self.from_start),
                   mock.patch.object(held.paths, "temporary_path", side_effect=Path),
                   mock.patch("engine.compare_reports.compare_reports",
                              side_effect=lambda reference, candidate: {"passed": not self.diverged})]
        for patch in patches:
            self.enterContext(patch)
        self.differs = None
        self.calls = 0
        self.interrupt = False

    def tearDown(self):
        self.temp.cleanup()

    def exported(self, *args):
        root = self.root / f"export-{self.calls}"
        (root / "market").mkdir(parents=True)
        membership = root / "membership.json"
        membership.write_text("{}")
        return None, {"root": root / "market", "membership_file": membership, "identity": {"market_day": "d"},
                      "symbols": ["AAAUSDT", "BBBUSDT"]}

    def prepared(self, output, *args):
        (output / "source").mkdir(parents=True)
        (output / "reports").mkdir()
        return b"", ["--output", "/reports"], [(output / "source", "/strategy", True)]

    def docker(self, argv):
        if argv[0] == "run":
            name = argv[argv.index("--name") + 1]
            self.running.add(name)
            self.started.append(name)
            self.labels.append(argv[argv.index("--label") + 1])
            self.answer(name, 1)
        elif argv[0] == "rm":
            self.running.discard(argv[-1])
        return mock.Mock(returncode=0, stdout="", stderr="")

    def answer(self, name, cut):
        base = self.directory / held.read_state(self.directory).get("base", "") if cut > 1 else max(
            self.directory.glob("held-*"), key=lambda path: path.stat().st_mtime_ns)
        out = base / held.OUT / f"cut-{cut}"
        out.mkdir(parents=True)
        status = {"rebuild": "terms"} if self.rebuild and cut > 1 else {"cut": cut, "exit": self.exit}
        (out / "status.json").write_text(json.dumps(status))

    def instructed(self, base, cut, exported, end):
        if self.interrupt:
            self.interrupt = False
            raise KeyboardInterrupt
        INSTRUCT(base, cut, exported, end)
        if self.running:
            self.answer(None, cut)

    def from_start(self, *args, **kwargs):
        self.full.append(args[6])
        return {"status": "passed", "path": str(args[6])}

    def day(self, end: int) -> dict:
        self.calls += 1
        argv = ["--symbols", "AAAUSDT", "--start", "2026-01-01T00:00:00Z", "--end", f"2026-01-{end:02d}T00:00:00Z"]
        state = held.read_state(self.directory)
        with mock.patch.object(held, "_instruct", side_effect=self.instructed):
            return held.replay({}, None, b"src", "S", "image", argv, self.root / f"out-{self.calls}", "n", 30,
                               None, None, None, self.directory) | {"before": state}

    def test_a_later_day_continues_the_held_container_and_checks_it_at_ages_two_and_four(self):
        for end in range(2, 7):
            self.day(end)
        state = held.read_state(self.directory)
        self.assertEqual((len(self.started), state["cut"], state["checked"]), (1, 5, 4))
        self.assertEqual(set(self.said), {(held.container.UNRECORDED, held.container.STAGE_MEMORY_BYTES)},
                         "#6271: each day's probe says the room no place has, at its stages' limit")
        self.assertEqual(self.labels, [f"{held.container.GROWS}={2 * held.container.CUT_BYTES}"],
                         "the held container says what a day's cut may add, for its two contracts")
        self.assertEqual([path.name for path in self.full], ["out-2-full", "out-4-full"])
        self.assertEqual(sorted(path.name for path in self.directory.iterdir()), [state["base"], "held.json"])

    def test_another_days_minutes_or_a_lost_container_start_again_and_say_why(self):
        self.day(2)
        self.differs = "AAAUSDT/data/bars/x: the export gives a minute already replayed otherwise"
        self.day(3)
        self.assertEqual((len(self.started), held.read_state(self.directory)["started"]), (2, self.differs))
        self.differs = None
        self.running.clear()
        self.day(4)
        self.assertEqual(held.read_state(self.directory)["started"], "its container is gone")
        self.rebuild = True
        self.day(5)
        self.assertEqual((len(self.started), held.read_state(self.directory)["started"]),
                         (4, "the engine holds otherwise: terms"))

    def test_a_run_that_ends_in_the_engine_is_replayed_from_the_start_with_what_it_refused(self):
        self.day(2)
        self.running.clear()  # its container exited at cut 2 without a cut: a breach, a shutdown, METRICS_NOT_SERVED
        with mock.patch.object(held.seams, "state", side_effect=[("running", False), ("exited", False)]):
            self.day(3)
        self.day(4)
        self.assertEqual([path.name for path in self.full], ["out-2", "out-3"])
        self.assertEqual(held.read_state(self.directory)["why"], "the run ended before cut 2")

    def test_a_held_container_killed_at_its_memory_limit_is_no_run_that_ended(self):
        """Docker may leave OOMKilled false for it (#5105). If this fails, a memory kill reads as the run's own end, and
        every later day of the segment is replayed from its start."""
        self.day(2)
        self.running.clear()
        states = iter(("false running 0", "false exited 137"))
        with (mock.patch.object(held.seams, "state", STATE),
              mock.patch.object(held.seams.subprocess, "run", side_effect=lambda argv, **_: subprocess.CompletedProcess(
                  argv, 0, next(states), ""))):
            self.day(3)
        self.assertEqual([path.name for path in self.full], ["out-2-start"], "replayed from the start this once")
        self.day(4)
        self.assertEqual((len(self.full), len(self.started)), (1, 2), "the next day is held again")
        # #6282: the kernel may kill the cut's forked child instead; the container lives on and reports the child's exit
        self.exit = -9
        self.day(5)
        self.exit = 0
        self.assertEqual([path.name for path in self.full[1:]], ["out-4-start"], "replayed from the start as well")
        self.day(6)
        self.assertEqual((len(self.full), len(self.started)), (2, 3), "and the day after is held again")

    def test_an_interrupt_before_the_next_instruction_starts_the_held_replay_again(self):
        self.day(2)
        self.interrupt = True
        with self.assertRaises(KeyboardInterrupt):
            self.day(3)
        self.day(3)
        self.assertEqual((len(self.started), held.read_state(self.directory)["started"]),
                         (2, "its last instruction was never written"))
        self.day(4)
        self.assertEqual((len(self.started), held.read_state(self.directory)["cut"]), (2, 2))

    def test_a_held_replay_unlike_the_replay_from_the_start_is_refused_and_starts_again(self):
        self.day(2)
        self.diverged = True
        with self.assertRaises(Refusal) as caught:
            self.day(3)
        self.assertEqual(caught.exception.code, "HELD_REPLAY_DIVERGED")
        self.assertEqual(held.read_state(self.directory), {})
        self.assertEqual(self.running, set())

    def test_an_image_without_the_held_runner_replays_from_the_start(self):
        self.holds = "engine/run.py"
        self.day(2)
        self.day(3)
        self.assertEqual((self.started, [path.name for path in self.full]), ([], ["out-1", "out-2"]))

    def test_releasing_a_run_stops_its_held_containers(self):
        self.directory = self.root / "runs" / "r1" / "1"
        self.day(2)
        held.release(self.root / "runs", lambda run_id: False)
        self.assertEqual((self.running, list((self.root / "runs").iterdir())), (set(), []))


if __name__ == "__main__":
    unittest.main()
