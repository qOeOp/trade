"""A sealed Paper run's records read back from a remote machine (paper.remote): what the host serves,
and that a comparison here gets every byte the host's Paper database holds, or a refusal."""

import base64
import hashlib
import unittest
from contextlib import nullcontext
from unittest import mock

from paper import remote
from shared.errors import Refusal

SOURCE = b"class Strategy: pass\n"
ROW = {"paper_id": 7, "source_sha256": hashlib.sha256(SOURCE).hexdigest(), "symbols": ["BTCUSDT"],
       "image_ref": remote.REPOSITORY + "@sha256:" + "a" * 64}
FILES = {"events/000.jsonl.gz": b"x" * (remote.CHUNK * 2 + 5), "events/001.jsonl.gz": b"",
         "events/002.jsonl.gz": b"z" * remote.CHUNK, "reports/order_events.jsonl.gz": b"orders"}


class Host:
    """The host's Paper controller answering the two routes from one sealed run's records."""

    def __init__(self, seal=None, files=None, source=SOURCE):
        self.seal, self.files, self.source, self.asked = {"reasons": []} if seal is None else seal, files or FILES, \
            source, []
        self.read: list[tuple] = []

    def read_files(self, conn, paper_id, *wanted):
        self.read.append(wanted)
        return {path: content for path, content in self.files.items()
                if any(path == name or name.endswith("/") and path.startswith(name) for name in wanted)}

    def part(self, conn, paper_id, path, offset, size):
        self.read.append((path,))
        return self.files[path][offset:offset + size], len(self.files[path])

    def send(self, method, path, body):
        self.asked.append(path)
        parts = path.removeprefix("/api/paper/runs/7/records").strip("/").split("/")
        with mock.patch.object(remote.db, "connect", return_value=nullcontext()), \
                mock.patch.object(remote.records, "read_paper_run", return_value=ROW), \
                mock.patch.object(remote.records, "seal_of", return_value=None if self.seal is False else self.seal), \
                mock.patch.object(remote.records, "read_source",
                                  return_value={"source": self.source, "entry_class": "Strategy"}), \
                mock.patch.object(remote.records, "paper_files", side_effect=self.read_files), \
                mock.patch.object(remote.records, "paper_file_part", side_effect=self.part), \
                mock.patch.object(remote.records, "paper_paths",
                                  side_effect=lambda conn, paper_id, *wanted: sorted(
                                      path for path in self.files
                                      if any(path.startswith(name) or path == name for name in wanted))):
            try:
                if parts == [""]:
                    return 200, remote.listing(object(), 7)
                return 200, remote.chunk(object(), 7, int(parts[0]), int(parts[1]))
            except Refusal as exc:
                return 409, {"code": exc.code, "message": exc.message}


class RemoteRecordsTests(unittest.TestCase):
    def test_every_record_arrives_whole_in_parts(self):
        host = Host()
        found = remote.fetch(host.send, "box", "SHA256:x", 7)
        self.assertEqual(found.files, FILES)
        self.assertEqual(found.source, {"source_sha256": ROW["source_sha256"], "source": SOURCE,
                                        "entry_class": "Strategy"})
        self.assertEqual(found.wanted("events/"), {k: v for k, v in FILES.items() if k.startswith("events/")})
        # the big journal in three parts, the empty one and the others in one each
        self.assertEqual(len(host.asked), 1 + 1 + 3 + 1 + 1 + 1)  # one of exactly CHUNK is one part
        # a part reads its own record only (paper_paths for the rest), never every file again
        self.assertEqual(host.read[0], remote.READ)
        self.assertEqual(host.read[1:], [(path,) for path in sorted(FILES) for _ in
                                         range(max(1, -(-len(FILES[path]) // remote.CHUNK)))])

    def test_an_unsealed_run_is_not_read_back(self):
        with self.assertRaises(Refusal) as refused:
            remote.fetch(Host(seal=False).send, "box", "SHA256:x", 7)
        self.assertEqual(refused.exception.code, "PAPER_REMOTE_UNREAD")
        self.assertIn("PAPER_RUN_ACTIVE", refused.exception.message)

    def test_a_record_that_changes_or_is_cut_is_refused(self):
        host = Host()
        honest = host.send

        def changed(method, path, body):
            status, answer = honest(method, path, body)
            if path.endswith("/1/1"):
                answer = {**answer, "data": base64.b64encode(b"y" * remote.CHUNK).decode()}
            return status, answer

        def moved(method, path, body):
            status, answer = honest(method, path, body)
            return status, {**answer, "offset": 0} if path.endswith("/1/2") else answer

        def renamed(method, path, body):
            status, answer = honest(method, path, body)
            return status, {**answer, "path": "events/other"} if path.endswith("/2/0") else answer

        def unreadable(method, path, body):
            status, answer = honest(method, path, body)
            return status, {**answer, "data": "not base64!"} if path.endswith("/3/0") else answer

        def failing(method, path, body):
            return (502, {"ok": False, "error": {"code": "EXEC_RESPONSE_UNKNOWN"}}) if path.endswith("/1/0") \
                else honest(method, path, body)

        for send in (changed, moved, renamed, unreadable, failing):
            with self.subTest(send=send.__name__), self.assertRaises(Refusal) as refused:
                remote.fetch(send, "box", "SHA256:x", 7)
            self.assertEqual(refused.exception.code, "PAPER_REMOTE_UNREAD")

    def test_a_listing_outside_what_a_comparison_reads_or_another_source_is_refused(self):
        host = Host()
        honest = host.send

        def edited(change):
            def send(method, path, body):
                status, answer = honest(method, path, body)
                return status, change(answer) if path.endswith("/records") else answer
            return send

        changes = [
            lambda a: {**a, "files": [*a["files"], {"path": "capture/recovery.json", "size": 1, "sha256": "0" * 64}]},
            lambda a: {**a, "files": a["files"][1:]},
            lambda a: {**a, "files": [a["files"][0], a["files"][1], a["files"][1]]},
            lambda a: {**a, "paper_run": {**a["paper_run"], "paper_id": 8}},
            lambda a: {**a, "files": [{**a["files"][0], "size": -1}, *a["files"][1:]]},
            lambda a: {**a, "files": [{**a["files"][0], "sha256": "X"}, *a["files"][1:]]},
            lambda a: {**a, "files": [*a["files"], {"path": "reports/order_events.jsonl.gz.bak", "size": 1,
                                                    "sha256": "0" * 64}]},
            lambda a: {**a, "files": [*a["files"], {"path": "events/huge", "size": remote.MAX_TOTAL, "sha256": "0" * 64}]},
            lambda a: {**a, "paper_run": {**a["paper_run"], "image_ref": "evil.example/runtime@sha256:" + "a" * 64}},
            lambda a: {**a, "paper_run": {**a["paper_run"], "image_ref": remote.REPOSITORY + ":main"}},
            lambda a: {**a, "paper_run": {**a["paper_run"], "symbols": ["BTC/USDT"]}},
        ]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(Refusal) as refused:
                remote.fetch(edited(change), "box", "SHA256:x", 7)
            self.assertEqual(refused.exception.code, "PAPER_REMOTE_UNREAD")
        with self.assertRaises(Refusal) as refused:
            remote.fetch(Host(source=b"another source").send, "box", "SHA256:x", 7)
        self.assertEqual(refused.exception.code, "PAPER_REMOTE_UNREAD")

    def test_the_host_serves_no_part_past_a_records_end(self):
        host = Host()
        for path in ("/api/paper/runs/7/records/9/0", "/api/paper/runs/7/records/2/1", "/api/paper/runs/7/records/1/3"):
            with self.subTest(path=path):
                self.assertEqual(host.send("GET", path, None)[0], 409)


if __name__ == "__main__":
    unittest.main()
