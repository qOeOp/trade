"""Evidence bundles: exact bytes, ledger-derived hashes, refusals that write nothing, idempotent retries."""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from ledger import db, evidence
from shared import pools
from shared.errors import Refusal
from tests.ledger.dolt import BINARY, SKIP, Service
from tests.helpers import refused, tempdir


class EvidenceShapeTests(unittest.TestCase):
    """Refusals decided from the name and the files alone, before any connection is used."""

    def setUp(self):
        self.root = tempdir(self.addCleanup, prefix="le-", dir="/tmp")

    def code(self, bundle, sources) -> str:
        return self.refused(bundle, sources).code

    def refused(self, bundle, sources) -> Refusal:
        caught = refused(evidence.add_bundle, None, bundle, sources)
        return caught

    def files(self, name: str, **contents) -> Path:
        directory = self.root / name
        for path, data in contents.items():
            (directory / path.replace("__", "/")).parent.mkdir(parents=True, exist_ok=True)
            (directory / path.replace("__", "/")).write_bytes(data)
        return directory

    def test_bundle_names_and_the_sealed_namespace(self):
        good = self.files("good", **{"a.txt": b"a"})
        for name in ("", "-x", "a" * 161, "a/b", "a b"):
            with self.subTest(name=name):
                self.assertEqual(self.code(name, [good]), "INVALID_BUNDLE_NAME")
        for name in ("trial-3-start", "trial-3-capture", "trial-3-recovery", "trial-3-recovery-1",
                     "lifecycle-" + "m" * 32):
            with self.subTest(name=name):
                self.assertEqual(self.code(name, [good]), "RESERVED_BUNDLE")

    def test_links_absolute_or_repeated_paths_are_refused_naming_the_cause(self):
        target = self.files("target", **{"a.txt": b"a"})
        os.symlink(target / "a.txt", self.root / "link.txt")
        nested = self.files("nested", **{"x.txt": b"x"})
        os.symlink(target, nested / "inner")
        other = self.files("other", **{"a.txt": b"b"})
        for sources, cause in (([self.root / "link.txt"], "is a link"), ([nested], "'inner' is a link"),
                               ([target / "a.txt", other / "a.txt"],
                                f"comes from both {target / 'a.txt'} and {other / 'a.txt'}"),
                               ([self.root / "missing.txt"], "does not exist")):
            with self.subTest(cause=cause):
                refused = self.refused("b", sources)
                self.assertEqual(refused.code, "INVALID_EVIDENCE_PATH")
                self.assertIn(cause, str(refused))

    def test_a_complete_transcript_is_refused_under_any_name_and_excerpts_pass(self):
        segment = b'{"start": 0.0, "end": 2.5, "text": "buy the break"}'
        whisper = b'{"language": "en", "text": "buy the break", "segments": [' + segment + b']}'
        for name, data in (("notes.txt", whisper), ("asr/transcript.json", whisper), ("talk.srt", b"1\n"),
                           ("talk.VTT", b"WEBVTT\n"), ("talk.ass", b"[Script Info]\n")):
            with self.subTest(name=name):
                caught = self.refused("b", [self.files(name.replace("/", "-"), **{name: data})])
                self.assertEqual((caught.code, caught.missing), ("MEDIA_NOT_KEPT", (name,)))
        kept = {"claims.json": b'{"transcript_sha256": "ab", "claims": [{"quote": "buy the break", "value": null, '
                               b'"evidence": {"segments": ["E001"]}}]}',
                "history.json": b'{"segments": [{"kind": "veto", "start": "2023-01-01", "end": "2024-01-01"}]}',
                "empty.json": b'{"segments": []}', "broken.json": b'{"segments": [', "list.json": b'["segments"]'}
        self.assertEqual(evidence._read_sources([self.files("kept", **kept)])[1], evidence.digests(kept))

    def test_empty_media_and_oversized_files_are_refused(self):
        self.assertEqual(self.code("b", [self.files("empty", **{"a.txt": b"a", "b.txt": b""})]), "EMPTY_EVIDENCE")
        (self.root / "none").mkdir()
        self.assertEqual(self.code("b", [self.root / "none"]), "EMPTY_EVIDENCE")
        self.assertEqual(self.code("b", [self.files("media", **{"talk.MP4": b"v"})]), "MEDIA_NOT_KEPT")
        with patch.object(evidence, "MAX_FILE_BYTES", 3):
            self.assertEqual(self.code("b", [self.files("big", **{"a.txt": b"abcd"})]), "EVIDENCE_TOO_LARGE")


@unittest.skipUnless(BINARY, SKIP)
class EvidenceLedgerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = Service()
        cls.addClassCleanup(cls.service.close)
        cls.profile = cls.service.ledger("evidence")

    def setUp(self):
        self.root = tempdir(self.addCleanup, prefix="le-", dir="/tmp")
        self.conn = db.connect(self.profile, "writer")
        self.addCleanup(self.conn.close)

    def directory(self, name: str, **contents) -> Path:
        directory = self.root / name
        for path, data in contents.items():
            (directory / path).parent.mkdir(parents=True, exist_ok=True)
            (directory / path).write_bytes(data)
        return directory

    def test_a_bundle_round_trips_exact_bytes_and_a_retry_is_a_replay(self):
        source = self.directory("notes", **{"claims.json": b'{"claims": []}\n', "sub/raw.bin": bytes(range(256))})
        first = evidence.add_bundle(self.conn, "notes-1", [source])
        again = evidence.add_bundle(self.conn, "notes-1", [source])
        self.assertEqual((first["write_status"], again["write_status"]), ("written", "replayed"))
        self.assertEqual((again["files"], again["ledger_commit"]), (first["files"], first["ledger_commit"]))
        self.assertEqual(set(first["files"]), {"claims.json", "sub/raw.bin"})
        with db.read_as_of(self.profile) as reader:
            loaded = evidence.load_bundle(reader, "notes-1")
        self.assertEqual(loaded["files"]["sub/raw.bin"], bytes(range(256)))
        self.assertEqual(loaded["digests"], first["files"])
        self.assertEqual(loaded["commit"], first["ledger_commit"])
        stored = dict(self.service.sql(self.profile, "SELECT e.path, LENGTH(c.content) FROM evidence e JOIN "
                                                     "evidence_content c ON c.sha256 = e.sha256 WHERE e.bundle = 'notes-1'"))
        self.assertEqual(stored, {"claims.json": 15, "sub/raw.bin": 256})

    def test_a_content_is_sent_in_chunks_and_only_a_large_write_to_a_service_here_holds_room(self):
        """If this fails, a writer holds a large file several times over, or a small write waits for the room the
        exports of its container hold, past its tool's time limit (#6216)."""
        data = bytes(range(256)) * 3 + b"\\'\"\0\n\r\x1a" * 9  # every escaped byte, across chunk ends
        source = self.directory("chunked", **{"raw.bin": data, "same.bin": data, "note.txt": b"n"})
        sent, held = [], []

        def rows(statement, params=None, real=self.conn.rows):
            sent.append(len(statement) + sum(len(value) for value in params or () if isinstance(value, bytes | str)))
            return real(statement, params)

        @contextlib.contextmanager
        def room(each, most, label):
            held.append((each, most, label))
            yield 1

        with patch.object(evidence, "CHUNK", 64, create=True), \
                patch.object(evidence, "SMALL", 2 * len(data) + 2, create=True), \
                patch.object(self.conn, "rows", rows), patch.object(pools, "room", room), \
                patch.object(self.conn, "many", side_effect=lambda statement, values: [rows(statement, row)
                                                                                      for row in values]):
            evidence.add_bundle(self.conn, "chunked-1", [source])
            self.assertEqual(held, [])
            evidence.add_bundle(self.conn, "chunked-2", [self.directory("more", **{"z.bin": data[::-1] * 3})])
        self.assertEqual(held, [(4 * 3 * len(data), 1, "the evidence write")])
        self.assertLess(max(sent), 64 * 2 + 400)
        self.assertEqual(evidence.load_bundle(self.conn, "chunked-1")["files"],
                         {"raw.bin": data, "same.bin": data, "note.txt": b"n"})
        self.assertEqual(self.service.sql(self.profile, "SELECT COUNT(*) FROM evidence_content WHERE content = "
                                                        "(SELECT c.content FROM evidence e JOIN evidence_content c ON "
                                                        "c.sha256 = e.sha256 WHERE e.bundle = 'chunked-1' AND "
                                                        "e.path = 'raw.bin')"), [(1,)])

    def test_a_file_that_changed_while_it_was_read_writes_nothing(self):
        source = self.directory("moving", **{"a.txt": b"first"})
        seq = self.service.sql(self.profile, "SELECT seq FROM ledger_head")
        gone = self.directory("gone", **{"a.txt": b"first"})
        hashed = evidence.hashlib.sha256

        def then_removed(data=b""):  # the file goes once it has been checked and hashed
            (gone / "a.txt").unlink(missing_ok=True)
            return hashed(data)

        for bundle, sources, patched in (
                ("moving", [source], patch.object(evidence, "_chunks", lambda source: iter([b"other"]), create=True)),
                ("gone", [gone], patch.object(evidence.hashlib, "sha256", then_removed))):
            with self.subTest(bundle=bundle), patched:
                caught = refused(evidence.add_bundle, self.conn, bundle, sources)
                self.assertEqual((caught.code, caught.missing), ("INVALID_EVIDENCE_PATH", ("a.txt",)))
        self.assertEqual(self.service.sql(self.profile, "SELECT seq FROM ledger_head"), seq)
        self.assertEqual(evidence.add_bundle(self.conn, "moving", [source])["write_status"], "written")

    def test_a_name_is_never_reused_for_other_content(self):
        evidence.add_bundle(self.conn, "taken", [self.directory("one", **{"a.txt": b"one"})])
        seq = self.service.sql(self.profile, "SELECT seq FROM ledger_head")
        caught = refused(evidence.add_bundle, self.conn, "taken", [self.directory("two", **{"a.txt": b"two"})])
        self.assertEqual((caught.code, caught.write_status), ("BUNDLE_EXISTS", "not_written"))
        self.assertEqual(self.service.sql(self.profile, "SELECT seq FROM ledger_head"), seq)

    def test_an_operation_id_never_returns_another_bundle(self):
        first = evidence.add_bundle(self.conn, "mine", [self.directory("mine", **{"a.txt": b"mine"})],
                                    op_id="evidence:x")
        for bundle, content in (("theirs", b"mine"), ("mine", b"changed")):
            with self.subTest(bundle=bundle):
                caught = refused(evidence.add_bundle, self.conn, bundle,
                                 [self.directory(bundle + "-src", **{"a.txt": content})], op_id="evidence:x")
            self.assertEqual(caught.code, "OP_ID_CONFLICT")
        again = evidence.add_bundle(self.conn, "mine", [self.directory("mine", **{"a.txt": b"mine"})],
                                    op_id="evidence:x")
        self.assertEqual((again["write_status"], again["files"]), ("replayed", first["files"]))

    def test_product_code_writes_its_namespaces_with_write_files(self):
        with self.assertRaises(ValueError):
            evidence.write_files(self.conn, "product-solo", {"a": b"a"}, kind="agent")

        def write(files, bundle="product-p", kind="agent", trial_id=None):
            return db.write(self.conn, "product", {"bundle": bundle, "files": evidence.digests(files)},
                            "evidence_bundle", lambda c, op: evidence.write_files(c, bundle, files, kind=kind,
                                                                                  trial_id=trial_id, op_id=op))

        write({"plan.json": b"{}"})
        self.assertEqual(write({"plan.json": b"{}"})["write_status"], "replayed")
        self.assertEqual(refused(write, {"plan.json": b"{\"other\": 1}"}).code, "BUNDLE_EXISTS")
        for kind, trial_id in (("start", None), ("agent", 1), ("unknown", None)):
            with self.subTest(kind=kind, trial_id=trial_id), self.assertRaises(ValueError):
                write({"a": b"a"}, "product-kind", kind, trial_id)
        for files, code in (({"../a": b"a"}, "INVALID_EVIDENCE_PATH"), ({"a": b""}, "EMPTY_EVIDENCE")):
            with self.subTest(files=files):
                caught = refused(write, files, "product-bad")
            self.assertEqual(caught.code, code)
        self.assertEqual(self.service.sql(self.profile, "SELECT bundle, kind, trial_id FROM evidence_bundle WHERE "
                                                        "bundle LIKE 'product-%'"), [("product-p", "agent", None)])

    def test_load_reads_an_exact_version_and_refuses_unknown_or_corrupt_bundles(self):
        before = db.head_commit(self.conn)
        evidence.add_bundle(self.conn, "later", [self.directory("later", **{"a.txt": b"a"})])
        self.assertEqual(evidence.load_bundle(self.conn, "later")["files"], {"a.txt": b"a"})
        with db.read_as_of(self.profile, before) as pinned:
            caught = refused(evidence.load_bundle, pinned, "later")
        self.assertEqual(caught.code, "UNKNOWN_BUNDLE")
        for bundle, code in (("absent", "UNKNOWN_BUNDLE"), ("bad name", "INVALID_BUNDLE_NAME")):
            with self.subTest(bundle=bundle):
                caught = refused(evidence.load_bundle, self.conn, bundle)
            self.assertEqual(caught.code, code)
        real = evidence._fetch

        def altered(conn, bundle):
            head, rows = real(conn, bundle)
            return head, [(path, content + b"!", stored) for path, content, stored in rows]

        with patch.object(evidence, "_fetch", altered):
            caught = refused(evidence.load_bundle, self.conn, "later")
        self.assertEqual(caught.code, "LEDGER_CORRUPT")
