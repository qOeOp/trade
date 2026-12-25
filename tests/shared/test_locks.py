"""Where a lock file lies (shared.locks). If this fails, a lock on a Docker Desktop bind mount, where an flock does
not exclude another process (#5884), is taken for nothing, or locks of two directories share one file. And the bytes
processes share by such locks (shared.locks.Room)."""

import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

from shared import locks
from shared.errors import Refusal
from tests.helpers import bind_mounted, tempdir


class LockPlaceTests(unittest.TestCase):
    def setUp(self):
        self.root = tempdir(self.addCleanup, prefix="a dir ")
        self.enterContext(patch.dict(os.environ, {"TRADE_LOCKS": ""}))

    def test_a_lock_on_a_bind_mount_is_refused_and_one_on_a_volume_inside_it_is_not(self):
        inner = self.root / "volume"
        inner.mkdir()
        with bind_mounted(self.addCleanup, self.root):
            for call in (lambda: locks.directory(self.root / "locks"), lambda: locks.place(self.root / "lock", "x")):
                with self.assertRaises(Refusal) as caught:
                    call()
                self.assertEqual(caught.exception.code, "LOCK_UNSAFE")
        with bind_mounted(self.addCleanup, self.root, volumes=(inner,)):
            self.assertEqual(locks.directory(inner / "locks"), inner / "locks")
        with bind_mounted(self.addCleanup, volumes=(self.root,)):
            self.assertEqual(locks.place(self.root / "lock", "x"), self.root / "lock")

    def test_trade_locks_takes_each_lock_under_its_own_name(self):
        elsewhere = self.root / "locks"
        with bind_mounted(self.addCleanup, self.root / "market"), \
                patch.dict(os.environ, {"TRADE_LOCKS": str(elsewhere)}):
            one, two = locks.place(self.root / "market" / "lock", "market"), locks.place(self.root / "b" / "lock", "market")
            self.assertEqual(locks.directory(self.root / "unused"), elsewhere)
        self.assertEqual((one.parent, two.parent), (elsewhere, elsewhere))
        self.assertNotEqual(one, two)
        self.assertTrue(one.name.startswith("market-"))

    def test_no_mount_table_checks_nothing(self):
        with patch.object(locks, "MOUNTINFO", self.root / "absent"):
            self.assertEqual(locks.place(self.root / "lock", "x"), self.root / "lock")


class RoomTests(unittest.TestCase):
    """The bytes replays (replay.room) and a container's uses (shared.pools.room) hold and wait for."""

    def setUp(self):
        self.folder = tempdir(self.addCleanup)
        self.room = locks.Room(self.folder, "segments", "segment-", "wait-")

    @staticmethod
    def of(total: int, need: int):
        return lambda held: need if held + need <= total else None

    def test_room_is_given_in_arrival_order_and_goes_with_its_process(self):
        """#5920: a line history's segments end and start one after another. If this fails, one keeps every waiting
        replay out for as long as it has segments queued, or a killed one holds its room or its place for good."""
        running, none = self.room.take(self.of(10, 10))
        self.assertIsNone(none, "one with room waits behind nobody and holds nobody back")
        _, first = self.room.take(self.of(10, 10))
        none, second = self.room.take(self.of(100, 1))
        self.assertIsNone(none, "a later taker waits behind the ticket, whatever is free")
        self.assertEqual(self.room.take(self.of(10, 10), first), (None, first), "no room yet: it keeps its place")
        self.room.release(running)
        asked = []
        self.assertEqual(self.room.take(asked.append, second), (None, second), "the later one waits behind the first")
        self.assertEqual(asked, [], "without a look at what is free")
        mine, gone = self.room.take(self.of(10, 10), first)
        self.assertEqual((mine is None, gone, self.room.held()), (False, None, 10))
        self.assertEqual([path.name for path in self.folder.glob("wait-*")], [Path(second.name).name], "its ticket went")
        self.room.release(mine)
        self.room.release(second)
        holder = subprocess.Popen([sys.executable, "-c", (
            "import sys; from pathlib import Path; from shared import locks\n"
            "room = locks.Room(Path(sys.argv[1]), 'segments', 'segment-', 'wait-')\n"
            "held, ticket = room.take(lambda held: 10), room.take(lambda held: None)\n"
            "print('held', flush=True); sys.stdin.read()"), str(self.folder)],
            cwd=Path(__file__).resolve().parents[2], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.enterContext(holder)
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline(), "held\n")
        self.assertEqual((self.room.held(), len(list(self.folder.glob("wait-*")))), (10, 1))
        holder.kill()
        holder.wait()
        mine, _ = self.room.take(self.of(10, 10))
        self.assertIsNotNone(mine, "a killed holder's room and ticket count for nothing")
        self.room.release(mine)
        self.assertEqual([path.name for path in self.folder.iterdir()], ["segments"])

    def test_a_look_never_finds_a_file_its_holder_has_not_locked_yet(self):
        """#6193: a ticket was opened, then flocked, beside every look. If this fails, a look between the two removes
        the ticket or the hold of a use that has it, or reads a hold before its bytes are written, and a replay loses
        its place or its room is given twice."""
        opened, go, looked = threading.Event(), threading.Event(), threading.Event()
        real, steps, made = open, [], []

        def paused(path, *args, **kwargs):  # stands between a new file's open and its flock
            handle = real(path, *args, **kwargs)
            if Path(path).name == "segments" and threading.current_thread() is maker:
                steps.append(path)
            if Path(path).name.startswith(("wait-", "segment-")) and args == ("w",):
                opened.set()
                go.wait(10)
            return handle

        def look(found):
            found.append(self.room.held())
            looked.set()
        for make, held in ((lambda: self.room.take(lambda _: None)[1], 0),
                           (lambda: self.room.take(lambda _: 7, made[0])[0], 7)):
            for event in (opened, go, looked):
                event.clear()
            found: list[int] = []
            maker = threading.Thread(target=lambda make=make: made.append(make()))
            looker = threading.Thread(target=look, args=(found,))
            with patch.object(locks, "open", paused, create=True):
                maker.start()
                self.assertTrue(opened.wait(10))
                looker.start()
                self.assertFalse(looked.wait(0.3), "a look waits for the file to be whole")
                go.set()
                maker.join(10)
                looker.join(10)
            self.assertEqual(found, [held])
            self.assertEqual(len(steps), len(made), "a refused look and its ticket are one step: no later one starts between")
            self.assertTrue(Path(made[-1].name).exists(), "the look left the held file")
        self.room.release(made[1])

    def test_a_wait_says_so_and_an_end_leaves_nothing(self):
        """If this fails, a waiting replay looks hung, or one stopped or failed keeps its room or its place."""
        for stop in (None, KeyboardInterrupt, RuntimeError):
            with self.subTest(stop=stop), contextlib.redirect_stderr(io.StringIO()) as said:
                running, looks = self.room.take(lambda _: 4)[0], []

                def grant(held):
                    looks.append(held)
                    if len(looks) == 2:
                        if stop is KeyboardInterrupt:
                            raise stop
                        self.room.release(running)
                    return None if len(looks) < 4 else 3
                with contextlib.suppress(KeyboardInterrupt, RuntimeError):
                    with self.room.hold("the use", "room", grant, lambda held: f"({held} held)", 0):
                        self.assertEqual(self.room.held(), 3)
                        if stop is not None:
                            raise stop
                self.assertEqual(said.getvalue().splitlines(), ["the use waits for room (4 held)", *(
                    [] if stop is KeyboardInterrupt else ["the use starts after waiting 0 s for room"])])
                self.assertEqual(looks, [4, 4] if stop is KeyboardInterrupt else [4, 4, 0, 0])
                self.room.release(running)
                self.assertEqual([path.name for path in self.folder.iterdir()], ["segments"])


if __name__ == "__main__":
    unittest.main()
