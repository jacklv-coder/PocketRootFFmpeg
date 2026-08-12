#!/usr/bin/env python3

import importlib.util
import json
import pathlib
import tempfile
import unittest
from unittest import mock


ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "Scripts" / name)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


CHECKSUMS = load_script("generate-checksums.py")
SPDX = load_script("generate-spdx.py")
BINARY_AUDIT = load_script("audit-ios-binary.py")


class ComplianceTests(unittest.TestCase):
    def test_sha256_is_stable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "value"
            path.write_bytes(b"PocketRoot")
            self.assertEqual(
                SPDX.sha256(path),
                "555b0ef7d83a768075ff0cd803f52ed178fbb20c82913620a9dd04312a1b450b",
            )

    def test_profile_declares_only_reviewed_external_components(self):
        profile = json.loads((ROOT / "Manifests/ios-lgpl-profile.json").read_text())
        self.assertEqual(profile["expectedEnabledExternalComponents"], ["videotoolbox", "zlib"])

    def test_binary_audit_matches_real_external_codec_symbol_prefixes(self):
        for symbol in (
            "_vpx_codec_dec_init_ver",
            "_x264_encoder_open",
            "_lame_init",
            "_aacEncOpen",
            "_SSL_new",
            "_EVP_DigestInit",
            "_gnutls_init",
        ):
            self.assertIsNotNone(BINARY_AUDIT.FORBIDDEN_SYMBOLS.search(symbol))
        self.assertIsNone(BINARY_AUDIT.FORBIDDEN_SYMBOLS.search("_avcodec_open2"))

    def test_binary_audit_includes_undefined_symbols(self):
        source = (ROOT / "Scripts/audit-ios-binary.py").read_text()
        self.assertIn('run("xcrun", "nm", "-g", str(path))', source)
        self.assertNotIn('run("xcrun", "nm", "-gU", str(path))', source)

    def test_checksum_manifest_excludes_itself_and_sorts_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "z").write_bytes(b"z")
            (root / "a").write_bytes(b"a")
            output = root / "SHA256SUMS"
            with mock.patch("sys.argv", ["generate-checksums.py", str(root), str(output)]):
                self.assertEqual(CHECKSUMS.main(), 0)
            paths = [line.split("  ", 1)[1] for line in output.read_text().splitlines()]
            self.assertEqual(paths, ["a", "z"])

    def test_compliance_templates_name_static_relinking_boundary(self):
        relinking = (ROOT / "Compliance/RELINKING.md").read_text()
        notice = (ROOT / "Compliance/NOTICE.md").read_text()
        self.assertIn("statically linked", relinking)
        self.assertIn("application object code", relinking)
        self.assertIn("LGPL", notice)
        self.assertIn("Source/ffmpeg-source.tar.gz", notice)


if __name__ == "__main__":
    unittest.main()
