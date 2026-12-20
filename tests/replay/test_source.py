"""replay source reads only the paired runtime or an image the ledger recorded, inside that image."""

import contextlib
import unittest
from unittest.mock import patch

from replay import analysis, source
from runtime import image, pairing
from tests.helpers import refused

RECORDED = "ghcr.io/qoeop/trade-runtime@sha256:" + "b" * 64
PAIRED = "ghcr.io/qoeop/trade-runtime@sha256:" + "c" * 64


class Ledger:
    def __init__(self, held):
        self.held = held

    def rows(self, statement, values):
        return [(1,)] if values[0] in self.held.get(statement.split()[3], ()) else []


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.ledger = Ledger({"trial": {RECORDED}, "research_registration": set()})
        connect = patch.object(source.db, "connect", lambda profile, role: contextlib.nullcontext(self.ledger))
        connect.start()
        self.addCleanup(connect.stop)
        for target, name, value in ((pairing, "in_image", lambda: True), (pairing, "paired", lambda: PAIRED)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_only_the_paired_or_a_recorded_image_is_read(self):
        source.allowed(None, PAIRED)
        source.allowed(None, RECORDED)
        self.ledger.held = {"trial": set(), "research_registration": {RECORDED}}
        source.allowed(None, RECORDED)
        self.assertEqual(refused(source.allowed, None, "docker.io/other@sha256:" + "b" * 64).code, "IMAGE_NOT_RECORDED")
        self.assertEqual(refused(source.allowed, None, "ghcr.io/qoeop/trade-runtime:main").code, "IMAGE_NOT_RECORDED")
        with patch.object(image, "resolve", lambda *a, **k: self.fail("resolved")):
            self.assertEqual(refused(source.source, None, "ghcr.io/qoeop/trade-runtime@sha256:" + "d" * 64,
                                     "engine/run.py").code, "IMAGE_NOT_RECORDED")

    def test_a_path_outside_the_image_or_a_bad_window_is_refused_before_any_container(self):
        with patch.object(analysis, "run", lambda *a: self.fail("ran")):
            for path, offset, limit in (("/etc/passwd", 1, 10), ("engine/../../etc", 1, 10), ("a,b", 1, 10),
                                        ("engine/run.py", 0, 10), ("engine/run.py", 1, 5000)):
                self.assertEqual(refused(source.source, None, PAIRED, path, offset, limit).code, "USAGE_ERROR", path)


if __name__ == "__main__":
    unittest.main()
