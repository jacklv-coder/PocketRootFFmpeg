#!/usr/bin/env python3

import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
HOST = ROOT / "Tests" / "iPhoneIntegrationHost"


class IntegrationHostTests(unittest.TestCase):
    def test_host_covers_every_release_check(self):
        source = (HOST / "App" / "main.m").read_text(encoding="utf-8")
        for value in (
            "thumbnailJPEG",
            "thumbnailPNG",
            "cancellation",
            "timeout",
            "outputLimit",
            "PRFFmpegStatusOK",
            "PRFFmpegStatusCancelled",
            "PRFFmpegStatusTimedOut",
            "PRFFmpegStatusOutputLimitExceeded",
        ):
            self.assertIn(value, source)

    def test_host_does_not_accept_simulator_as_release_evidence(self):
        source = (HOST / "App" / "main.m").read_text(encoding="utf-8")
        self.assertIn('^iPhone[0-9]+,[0-9]+$', source)
        self.assertIn('status = self.isPhysicalIPhone ? @"passed" : @"pending"', source)

    def test_prepare_script_binds_the_exact_commit_and_manifest(self):
        script = (ROOT / "Scripts" / "prepare-iphone-integration-host.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn('git -C "$ROOT_DIR" rev-parse HEAD', script)
        self.assertIn("status --porcelain --untracked-files=no", script)
        self.assertIn("POCKETROOT_TESTED_COMMIT", script)
        self.assertIn("POCKETROOT_DELIVERY_MANIFEST_SHA256", script)
        self.assertIn("POCKETROOT_XCODE_VERSION", script)
        self.assertIn("Compliance/SHA256SUMS", script)


if __name__ == "__main__":
    unittest.main()
