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
        self.assertIn('run("xcrun", "nm", "-gU", str(path))', source)
        self.assertLess(
            source.index('run("xcrun", "nm", "-g", str(path))'),
            source.index('run("xcrun", "nm", "-gU", str(path))'),
        )

    def test_binary_audit_requires_descriptor_backend_symbols(self):
        self.assertEqual(
            BINARY_AUDIT.REQUIRED_BACKEND_SYMBOLS,
            {
                "_prffmpeg_cancellation_cancel",
                "_prffmpeg_cancellation_create",
                "_prffmpeg_cancellation_destroy",
                "_prffmpeg_extract_thumbnail",
            },
        )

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
        self.assertIn("Source/pocketroot-backend/", notice)

    def test_backend_source_is_included_and_sbom_models_both_licenses(self):
        build = (ROOT / "Scripts/build-ios.sh").read_text()
        package = (ROOT / "Scripts/package-xcframework.sh").read_text()
        spdx = (ROOT / "Scripts/generate-spdx.py").read_text()
        self.assertIn('"$STAGING_DIR/source/pocketroot-backend/"', build)
        self.assertIn("PocketRootFFmpegBackend.c", build)
        self.assertIn('--backend-source "$BUILD_OUTPUT/source/pocketroot-backend/', package)
        self.assertIn('"licenseDeclared": "MIT"', spdx)
        self.assertIn('"licenseDeclared": "LGPL-2.1-or-later AND MIT"', spdx)

    def test_backend_source_changes_spdx_namespace(self):
        source = (ROOT / "Scripts/generate-spdx.py").read_text()
        self.assertIn("backend_source_sha256 = sha256(args.backend_source)", source)
        self.assertIn("backend_source_sha256,", source)

    def test_backend_skips_unbounded_stream_info_probe(self):
        source = (
            ROOT / "Sources/CPocketRootFFmpegBackend/PocketRootFFmpegBackend.c"
        ).read_text()
        self.assertNotIn("avformat_find_stream_info", source)
        self.assertIn("format->format_probesize = maximum_format_probe_bytes", source)
        self.assertIn("format->max_streams = maximum_media_streams", source)
        self.assertIn("format->max_index_size = maximum_index_bytes_per_stream", source)

    def test_backend_caps_packet_allocations_before_demuxing(self):
        source = (
            ROOT / "Sources/CPocketRootFFmpegBackend/PocketRootFFmpegBackend.c"
        ).read_text()
        build = (ROOT / "Scripts/build-ios.sh").read_text()
        patch = (
            ROOT / "Patches/ffmpeg-limit-packet-allocation.patch"
        ).read_text()
        apply_limit = source.index("io->max_packet_size = maximum_encoded_packet_bytes")
        open_input = source.index("avformat_open_input")
        self.assertLess(apply_limit, open_input)
        self.assertIn('git -C "$SOURCE_DIR" apply --check', build)
        self.assertIn("s->max_packet_size - orig_size", patch)
        self.assertIn("total_size > s1->pb->max_packet_size", patch)


if __name__ == "__main__":
    unittest.main()
