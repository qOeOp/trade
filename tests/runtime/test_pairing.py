"""Code identity in the service image: the paired replay runtime stands for a checkout's CI and main checks."""

from __future__ import annotations

import contextlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from registration import runner, seams
from runtime import pairing
from tests.helpers import refused


PAIR = "ghcr.io/qoeop/trade-runtime@sha256:" + "9" * 64
OTHER = "ghcr.io/qoeop/trade-runtime@sha256:" + "8" * 64
REVISION = "a" * 40


@contextlib.contextmanager
def in_image(pair: str | None = PAIR):
    """The product image's mark, with `pair` in its pair file (None: no file)."""
    with tempfile.TemporaryDirectory() as directory:
        written = Path(directory) / "replay-runtime"
        if pair is not None:
            written.write_text(pair)
        with mock.patch.dict(os.environ, {pairing.CODE: "image"}), mock.patch.object(pairing, "PAIR", written):
            yield


class PairingTests(unittest.TestCase):
    def test_only_the_product_images_mark_their_code(self):
        with mock.patch.dict(os.environ, {pairing.CODE: "checkout"}):
            self.assertFalse(pairing.in_image())
        with in_image():
            self.assertTrue(pairing.in_image())
        dockerfile = (Path(__file__).resolve().parents[2] / "deploy/Dockerfile").read_text()
        product = dockerfile.split(" AS product\n", 1)[1].split("\nFROM ", 1)[0]  # the stage both images build on
        self.assertIn("TRADE_CODE=image", product)
        self.assertEqual(dockerfile.count("TRADE_CODE="), 1)
        self.assertIn(f"> {pairing.PAIR}", dockerfile)  # the file CI's build writes the pair into

    def test_the_pair_is_an_exact_replay_runtime_digest_reference(self):
        with in_image():
            self.assertEqual(pairing.paired(), PAIR)
        for value in (None, "", "ghcr.io/qoeop/trade-runtime:main", "ghcr.io/qoeop/trade-service@sha256:" + "9" * 64,
                      "ghcr.io/other/trade-runtime@sha256:" + "9" * 64):
            with self.subTest(value=value), in_image(value):
                self.assertEqual(refused(pairing.paired).code, "RUNTIME_UNPAIRED")

    def test_a_replay_in_the_image_runs_on_the_paired_runtime_only(self):
        with in_image():
            self.assertEqual(pairing.require_paired({"image_ref": PAIR, "build_revision": REVISION}), REVISION)
            for identity in ({"image_ref": OTHER, "build_revision": REVISION}, {"image_ref": PAIR},
                             {"image_ref": PAIR, "build_revision": "main"}):
                with self.subTest(identity=identity):
                    self.assertEqual(refused(pairing.require_paired, identity).code, "RUNTIME_NOT_PAIRED")


    def test_an_early_check_refuses_only_in_the_image(self):
        with mock.patch.dict(os.environ, {pairing.CODE: ""}):
            pairing.check({"image_ref": OTHER})
        with in_image():
            pairing.check({"image_ref": PAIR, "build_revision": REVISION})
            self.assertEqual(refused(pairing.check, {"image_ref": OTHER}).code, "RUNTIME_NOT_PAIRED")


class SeamTests(unittest.TestCase):
    IDENTITY = {"image_ref": PAIR, "image_digest": PAIR.split("@")[1], "platform": "linux/amd64",
                "runtime_contract": "1", "build_revision": REVISION}

    def test_the_image_resolves_its_pair_by_default_and_a_named_reference_as_asked(self):
        with in_image(), mock.patch("runtime.image.resolve", side_effect=lambda reference: reference) as resolve:
            self.assertEqual(seams._resolve_runtime(None), PAIR)
            self.assertEqual(seams._resolve_runtime(OTHER), OTHER)
        with mock.patch.dict(os.environ, {pairing.CODE: ""}), \
                mock.patch("runtime.image.resolve", side_effect=lambda reference: reference) as resolve:
            self.assertIsNone(seams._resolve_runtime(None))  # a checkout's default is the main tag (runtime.image)
            resolve.assert_called_once_with(None)

    def test_the_image_checks_the_pair_where_a_checkout_checks_ci_and_main(self):
        for check, name in ((seams._require_ci_build, "require_ci_build"),
                            (seams._require_main_build, "require_main_build")):
            with self.subTest(name), in_image(), mock.patch(f"runtime.image.{name}") as checkout_check:
                self.assertEqual(check(dict(self.IDENTITY), {}), REVISION)
                self.assertEqual(refused(check, {**self.IDENTITY, "image_ref": OTHER}, {}).code, "RUNTIME_NOT_PAIRED")
                checkout_check.assert_not_called()

    def test_the_image_has_no_checkout_to_compare_but_needs_its_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            not_a_checkout = Path(tmp)
            with in_image():
                runner.require_current(not_a_checkout)
            with in_image(None):
                self.assertEqual(refused(runner.require_current, not_a_checkout).code, "RUNTIME_UNPAIRED")
            with mock.patch.dict(os.environ, {pairing.CODE: ""}):
                self.assertEqual(refused(runner.require_current, not_a_checkout).code, "STALE_CHECKOUT")


if __name__ == "__main__":
    unittest.main()
