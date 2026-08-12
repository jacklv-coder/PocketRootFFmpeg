#!/usr/bin/env python3

import importlib.util
import json
import pathlib
import tempfile
import unittest
import zipfile
from unittest import mock


ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "Scripts" / name)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


ARCHIVE = load_script("package-release-archive.py")
READINESS = load_script("verify-release-readiness.py")


class ReleaseTests(unittest.TestCase):
    def create_delivery(self, root: pathlib.Path) -> pathlib.Path:
        delivery = root / "delivery"
        (delivery / "Metadata").mkdir(parents=True)
        (delivery / "Metadata" / "ios-lgpl-profile.json").write_text(
            json.dumps({"sourceDateEpoch": 1781663615}), encoding="utf-8"
        )
        (delivery / "value.txt").write_text("PocketRootFFmpeg\n", encoding="utf-8")
        return delivery

    def test_release_archive_is_byte_reproducible(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            delivery = self.create_delivery(root)
            first = root / "first.zip"
            second = root / "second.zip"
            first_digest = ARCHIVE.create_archive(delivery, first, "v0.1.0")
            (delivery / "value.txt").touch()
            second_digest = ARCHIVE.create_archive(delivery, second, "v0.1.0")
            self.assertEqual(first.read_bytes(), second.read_bytes())
            self.assertEqual(first_digest, second_digest)
            with zipfile.ZipFile(first) as archive:
                self.assertIn("PocketRootFFmpeg-0.1.0/value.txt", archive.namelist())

    def test_release_archive_rejects_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            delivery = self.create_delivery(root)
            (delivery / "link").symlink_to(delivery / "value.txt")
            with self.assertRaisesRegex(ValueError, "symbolic link"):
                ARCHIVE.create_archive(delivery, root / "release.zip", "v0.1.0")

    def test_pending_iphone_evidence_is_valid_but_not_releasable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            release = root / "Release"
            release.mkdir()
            evidence = {
                "schemaVersion": 1,
                "releaseTag": "v0.1.0",
                "status": "pending",
                "testedCommit": None,
                "testedAt": None,
                "deviceModel": None,
                "osVersion": None,
                "xcodeVersion": None,
                "deliveryManifestSHA256": None,
                "checks": {name: False for name in READINESS.REQUIRED_CHECKS},
            }
            (release / "iPhoneIntegration.json").write_text(
                json.dumps(evidence), encoding="utf-8"
            )
            with mock.patch.object(READINESS, "ROOT", root):
                self.assertEqual(
                    READINESS.validate("v0.1.0", None, require_passed=False),
                    evidence,
                )
                with self.assertRaisesRegex(ValueError, "has not passed"):
                    READINESS.validate(
                        "v0.1.0",
                        "0" * 40,
                        require_passed=True,
                    )

    def test_complete_iphone_evidence_is_releasable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            release = root / "Release"
            release.mkdir()
            (release / "v0.1.0.md").write_text("Release notes\n", encoding="utf-8")
            evidence = {
                "schemaVersion": 1,
                "releaseTag": "v0.1.0",
                "status": "passed",
                "testedCommit": "1" * 40,
                "testedAt": "2026-08-12T08:00:00Z",
                "deviceModel": "iPhone18,1",
                "osVersion": "26.0",
                "xcodeVersion": "26.5",
                "deliveryManifestSHA256": "3" * 64,
                "checks": {name: True for name in READINESS.REQUIRED_CHECKS},
            }
            (release / "iPhoneIntegration.json").write_text(
                json.dumps(evidence), encoding="utf-8"
            )
            with mock.patch.object(READINESS, "ROOT", root):
                self.assertEqual(
                    READINESS.validate("v0.1.0", "2" * 40, require_passed=True),
                    evidence,
                )

    def test_non_boolean_iphone_check_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            release = root / "Release"
            release.mkdir()
            evidence = json.loads(
                (ROOT / "Release" / "iPhoneIntegration.json").read_text(encoding="utf-8")
            )
            evidence["checks"]["thumbnailPNG"] = "false"
            (release / "iPhoneIntegration.json").write_text(
                json.dumps(evidence), encoding="utf-8"
            )
            with mock.patch.object(READINESS, "ROOT", root):
                with self.assertRaisesRegex(ValueError, "must be booleans"):
                    READINESS.validate("v0.1.0", None, require_passed=False)

    def test_simulator_evidence_is_not_releasable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            release = root / "Release"
            release.mkdir()
            (release / "v0.1.0.md").write_text("Release notes\n", encoding="utf-8")
            evidence = {
                "schemaVersion": 1,
                "releaseTag": "v0.1.0",
                "status": "passed",
                "testedCommit": "1" * 40,
                "testedAt": "2026-08-12T08:00:00Z",
                "deviceModel": "arm64",
                "osVersion": "26.0",
                "xcodeVersion": "26.5",
                "deliveryManifestSHA256": "3" * 64,
                "checks": {name: True for name in READINESS.REQUIRED_CHECKS},
            }
            (release / "iPhoneIntegration.json").write_text(
                json.dumps(evidence), encoding="utf-8"
            )
            with mock.patch.object(READINESS, "ROOT", root):
                with self.assertRaisesRegex(ValueError, "hardware identifier"):
                    READINESS.validate("v0.1.0", "2" * 40, require_passed=True)

    def test_release_workflow_preserves_fail_closed_gates(self):
        release = (ROOT / ".github" / "workflows" / "release.yml").read_text()
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
        for value in (
            "workflow_dispatch:",
            "runs-on: macos-26",
            'test "$GITHUB_REF" = refs/heads/main',
            "refs/remotes/origin/main",
            "git cat-file -t",
            "--require-passed",
            "git merge-base --is-ancestor",
            'test -z "$unexpected_changes"',
            "verify-reproducibility.sh",
            "deliveryManifestSHA256",
            'test "$actual_xcode_version" = "$tested_xcode_version"',
            '[[ "$actual_delivery_sha256" != "$tested_delivery_sha256" ]]',
            'echo "Rebuilt delivery manifest: $actual_delivery_sha256"',
            'cmp "$RUNNER_TEMP/$asset" "$RUNNER_TEMP/repeat-$asset"',
            '! gh release view "$RELEASE_TAG"',
            "--verify-tag",
        ):
            self.assertIn(value, release)
        self.assertIn("if: github.event_name != 'push'", ci)


if __name__ == "__main__":
    unittest.main()
