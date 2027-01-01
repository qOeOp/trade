"""A changed or incomplete checkpoint must never be accepted as an unchanged Paper account."""

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from engine import paper_checkpoint as checkpoint, paper_journal
from engine.config import Refusal
from engine.paper_session import Session
from tests.helpers import refused


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output = Path(directory.name)
        self.identity = "a" * 64
        (self.output / "events.jsonl").write_bytes(b'{"kind":"started"}\n')
        (self.output / checkpoint.ACCOUNT_SPOOL).write_bytes(b"ts_event,a\n1,x\n")
        self.rdb = self.output / "native.rdb"
        self.rdb.write_bytes(b"opaque-native-original")
        checkpoint.dirty(self.output)
        self.point = checkpoint.publish(self.output, self.identity, self.rdb)

    def refuses(self):
        self.assertEqual(refused(checkpoint.read, self.output, self.identity,
                                 error=Refusal).code, "PAPER_RECOVERY_UNAVAILABLE")

    def test_committed_cut_and_native_original_are_bound(self):
        self.assertEqual(checkpoint.read(self.output, self.identity), self.point)
        with self.assertRaises(Refusal):
            checkpoint.read(self.output, "b" * 64)

    def test_a_kill_with_market_rows_not_written_yet_is_refused_as_one_with_them(self):
        """#6874: the marker of the callback that brought a row is on the disk before the row waits."""
        journal = paper_journal.Journal(self.output)
        self.addCleanup(journal.close)
        with mock.patch.object(paper_journal.time, "time_ns", return_value=1):
            journal.write("started")
            self.point = checkpoint.publish(self.output, self.identity, self.rdb)
            with Session.callback(SimpleNamespace(backend=SimpleNamespace(output=self.output), journal=journal, depth=0)):
                journal.market("bar", ts_event=0)
        self.assertEqual((self.output / "events.jsonl").stat().st_size, self.point["journal_bytes"])
        self.refuses()

    def test_a_callback_after_the_cut_is_not_silently_discarded(self):
        self.assertTrue(checkpoint.paused(self.output), "a published cut is what a pause leaves")
        checkpoint.dirty(self.output)
        self.assertFalse(checkpoint.paused(self.output), "the serve daemon seals such an end (20261117-04)")
        self.refuses()

    def test_both_complete_and_partial_journal_tails_are_retained_and_refused(self):
        original = (self.output / "events.jsonl").read_bytes()
        for tail in (b'{"kind":"order"}\n', b'{"kind":"ord'):
            with self.subTest(tail=tail):
                (self.output / "events.jsonl").write_bytes(original + tail)
                self.refuses()
                self.assertEqual((self.output / "events.jsonl").read_bytes(), original + tail)

    def test_a_missing_journal_is_refused(self):
        (self.output / "events.jsonl").unlink()
        self.refuses()

    def test_changed_prefix_and_cache_are_refused(self):
        original = (self.output / "events.jsonl").read_bytes()
        (self.output / "events.jsonl").write_bytes(original.replace(b"started", b"stopped"))
        self.refuses()
        (self.output / "events.jsonl").write_bytes(original)
        (self.output / "recovery" / f"{self.point['cache_sha256']}.rdb").write_bytes(b"changed")
        self.refuses()
        (self.output / "recovery" / f"{self.point['cache_sha256']}.rdb").write_bytes(self.rdb.read_bytes())
        # The account report (#5271): a tail after the cut is not in the checkpoint (a recovery cuts it back,
        # engine.paper_redis); a shorter or changed one is refused.
        spool = self.output / checkpoint.ACCOUNT_SPOOL
        account = spool.read_bytes()
        spool.write_bytes(account + b"2,y\n")
        self.assertEqual(checkpoint.read(self.output, self.identity), self.point)
        for changed in (account[:-1], account.replace(b"x", b"z")):
            with self.subTest(changed=changed):
                spool.write_bytes(changed)
                self.refuses()

    def test_a_cut_hashes_only_the_journal_appended_since_the_previous_cut(self):
        """The runner cuts every second; a whole-journal hash each time grew with the run (#4191)."""
        journal = self.output / "events.jsonl"
        journal.write_bytes(b'{"kind":"bar"}\n' * 65536)
        prefix = checkpoint.Prefix(journal)
        checkpoint.dirty(self.output)
        checkpoint.publish(self.output, self.identity, self.rdb, prefix)
        with journal.open("ab") as stream:
            stream.write(b'{"kind":"mark"}\n')
        read = []
        original = Path.open

        def counted(path, *args, **kwargs):
            handle = original(path, *args, **kwargs)
            if path == journal:
                inner = handle.read
                handle.read = lambda *size: read.append(len(data := inner(*size))) or data  # type: ignore[method-assign]
            return handle

        checkpoint.dirty(self.output)
        with mock.patch.object(Path, "open", counted):
            found = checkpoint.publish(self.output, self.identity, self.rdb, prefix)
        self.assertEqual(sum(read), len(b'{"kind":"mark"}\n'))
        self.assertEqual((found["journal_bytes"], found["journal_sha256"]), (journal.stat().st_size, checkpoint.digest(journal)))
        self.assertEqual(checkpoint.read(self.output, self.identity), found)

    def test_a_carried_journal_hash_never_hides_a_changed_journal(self):
        journal = self.output / "events.jsonl"
        prefix = checkpoint.Prefix(journal)
        prefix.digest()
        original = journal.read_bytes()
        journal.write_bytes(original.replace(b"started", b"stopped"))  # same size, prefix changed in place
        checkpoint.dirty(self.output)
        checkpoint.publish(self.output, self.identity, self.rdb, prefix)
        self.refuses()
        for changed in (b"short\n", original + b'{"kind":"order"}\n'):  # a truncated, a replaced file: hashed whole
            with self.subTest(changed=changed):
                replaced = self.output / "replaced"
                replaced.write_bytes(changed)
                replaced.replace(journal)
                self.assertEqual(prefix.digest(), (len(changed), checkpoint.digest(journal)))

    def test_failed_manifest_publication_leaves_the_previous_original_and_dirty_intent(self):
        checkpoint.dirty(self.output)
        self.rdb.write_bytes(b"newer-native-original")
        with mock.patch.object(checkpoint, "atomic", side_effect=OSError("write interrupted")):
            with self.assertRaises(OSError):
                checkpoint.publish(self.output, self.identity, self.rdb)
        self.assertEqual(json.loads((self.output / "recovery" / "current.json").read_bytes()), self.point)
        self.assertTrue((self.output / "recovery" / f"{self.point['cache_sha256']}.rdb").is_file())
        self.refuses()

    def test_used_original_survives_a_new_current_checkpoint(self):
        used = checkpoint.retain_used(self.output, self.point)
        checkpoint.dirty(self.output)
        self.rdb.write_bytes(b"a-later-cut")
        checkpoint.publish(self.output, self.identity, self.rdb)
        self.assertEqual(used.read_bytes(), b"opaque-native-original")
        self.assertEqual(json.loads((used.parent / "manifest.json").read_bytes()), self.point)

    def test_native_original_symlinks_are_not_followed(self):
        cached = self.output / "recovery" / f"{self.point['cache_sha256']}.rdb"
        cached.unlink()
        cached.symlink_to(self.rdb)
        self.refuses()
