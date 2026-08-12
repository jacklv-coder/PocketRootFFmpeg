#!/usr/bin/env python3

from __future__ import annotations

import importlib.util
import json
import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
PROFILE = json.loads((ROOT / "Manifests" / "ios-lgpl-profile.json").read_text())


def load_script(name: str):
    path = ROOT / "Scripts" / name
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


RENDERER = load_script("render-ios-config.py")
AUDITOR = load_script("audit-ios-config.py")
CANONICALIZER = load_script("canonicalize-build-paths.py")


class IOSBuildProfileTests(unittest.TestCase):
    CONFIGURE_SOURCE = "".join(
        f'{name}="\n{values}\n"\n'
        for name, values in (
            ("EXTERNAL_AUTODETECT_LIBRARY_LIST", "    iconv lzma zlib"),
            ("EXTERNAL_LIBRARY_GPL_LIST", "    libx264"),
            ("EXTERNAL_LIBRARY_NONFREE_LIST", "    libfdk_aac"),
            ("EXTERNAL_LIBRARY_VERSION3_LIST", "    gmp"),
            ("EXTERNAL_LIBRARY_GPLV3_LIST", "    libsmbclient"),
            ("EXTERNAL_LIBRARY_LIST", "    $EXTERNAL_LIBRARY_GPL_LIST openssl"),
            ("HWACCEL_AUTODETECT_LIBRARY_LIST", "    videotoolbox vulkan"),
            ("HWACCEL_LIBRARY_NONFREE_LIST", "    libnpp"),
            ("HWACCEL_LIBRARY_LIST", "    $HWACCEL_LIBRARY_NONFREE_LIST opencl"),
        )
    )

    def render(self, sdk: str) -> list[str]:
        class Arguments:
            pass

        args = Arguments()
        args.sdk = sdk
        args.sdk_path = "/Xcode/SDK"
        args.prefix = "/output"
        args.cc = "/Xcode/clang"
        args.ar = "/Xcode/ar"
        args.ranlib = "/Xcode/ranlib"
        args.strip = "/Xcode/strip"
        return RENDERER.configure_arguments(args, PROFILE)

    def test_device_and_simulator_targets_are_explicit(self):
        device = self.render("iphoneos")
        simulator = self.render("iphonesimulator")
        self.assertTrue(any(argument.startswith("--extra-cflags=-target arm64-apple-ios18.0 -isysroot /Xcode/SDK") for argument in device))
        self.assertTrue(
            any(argument.startswith("--extra-cflags=-target arm64-apple-ios18.0-simulator -isysroot /Xcode/SDK") for argument in simulator),
        )

    def test_build_prefix_is_stable_and_not_a_temporary_output_path(self):
        source = (ROOT / "Scripts/build-ios.sh").read_text()
        self.assertIn('INSTALL_PREFIX="/PocketRootFFmpeg/slices/$SDK"', source)
        self.assertIn('make install DESTDIR="$INSTALL_ROOT"', source)
        self.assertNotIn('--prefix "$INSTALL_DIR"', source)
        self.assertIn('while [[ "$TEMP_ROOT" != "/" && "$TEMP_ROOT" == */ ]]', source)
        self.assertIn('TEMP_ROOT="${TEMP_ROOT%/}"', source)
        self.assertIn(
            'WORK_ROOT="$(mktemp -d "$TEMP_ROOT/pocketroot-ffmpeg-build.XXXXXX")"', source
        )
        self.assertIn(
            'export CFLAGS="-ffile-prefix-map=$WORK_ROOT=/PocketRootFFmpegBuild '
            '-fdebug-prefix-map=$WORK_ROOT=/PocketRootFFmpegBuild"',
            source,
        )
        self.assertNotIn("-ffile-prefix-map=$SOURCE_DIR", source)

    def test_xcode_paths_are_canonicalized_for_cross_machine_deliveries(self):
        xcode_root = "/Applications/Xcode_26.6.app/Contents/Developer"
        text = (
            f"--cc={xcode_root}/Toolchains/XcodeDefault.xctoolchain/usr/bin/clang\n"
            f"--sysroot={xcode_root}/Platforms/iPhoneOS.platform/Developer/SDKs/iPhoneOS.sdk\n"
        )
        canonical = CANONICALIZER.canonicalize_text(
            text,
            [
                (
                    f"{xcode_root}/Toolchains/XcodeDefault.xctoolchain/usr/bin/clang",
                    "/TOOLCHAIN/clang",
                ),
                (
                    f"{xcode_root}/Platforms/iPhoneOS.platform/Developer/SDKs/iPhoneOS.sdk",
                    "/SDKROOT",
                ),
            ],
        )
        self.assertEqual(canonical, "--cc=/TOOLCHAIN/clang\n--sysroot=/SDKROOT\n")
        self.assertNotIn("/Applications/", canonical)

    def test_canonicalizer_rejects_a_missing_expected_path(self):
        with self.assertRaisesRegex(ValueError, "expected build path is absent"):
            CANONICALIZER.canonicalize_text(
                "--cc=/TOOLCHAIN/clang\n",
                [("/Xcode/clang", "/TOOLCHAIN/clang")],
            )

    def test_rendered_profile_is_static_local_only_and_lgpl_safe(self):
        arguments = self.render("iphoneos")
        for required in (
            "--enable-static",
            "--disable-shared",
            "--disable-network",
            "--disable-programs",
            "--disable-autodetect",
            "--disable-everything",
            "--disable-avdevice",
            "--enable-videotoolbox",
            "--enable-zlib",
        ):
            self.assertIn(required, arguments)
        self.assertTrue(set(PROFILE["licensePolicy"]["forbiddenConfigureFlags"]).isdisjoint(arguments))
        self.assertEqual(PROFILE["sourceDateEpoch"], 1781663615)
        self.assertGreaterEqual(PROFILE["toolchainPolicy"]["minimumXcodeMajorVersion"], 16)

    def test_renderer_uses_every_reviewed_component_list(self):
        arguments = self.render("iphoneos")
        mapping = {
            "decoders": "decoder",
            "encoders": "encoder",
            "demuxers": "demuxer",
            "muxers": "muxer",
            "parsers": "parser",
            "bitstreamFilters": "bsf",
            "protocols": "protocol",
            "filters": "filter",
            "hardwareAccelerators": "hwaccel",
        }
        for key, configure_name in mapping.items():
            self.assertIn(
                f"--enable-{configure_name}={','.join(PROFILE['components'][key])}",
                arguments,
            )
        for library in PROFILE["components"]["libraries"]:
            self.assertIn(f"--enable-{library}", arguments)

    def audited_configuration(self) -> tuple[str, str]:
        zero_defines = (
            "GPL",
            "GPLV3",
            "NONFREE",
            "VERSION3",
            "NETWORK",
            "AVDEVICE",
            "FFMPEG",
            "FFPLAY",
            "FFPROBE",
            "DOC",
            "AUTODETECT",
            "SHARED",
        )
        one_defines = ("ZLIB", "VIDEOTOOLBOX", "STATIC", "SMALL", "PIC")
        config_lines = [f"#define CONFIG_{name} 0" for name in zero_defines]
        config_lines.extend(f"#define CONFIG_{name} 1" for name in one_defines)
        config_lines.extend(
            f"#define CONFIG_{library.upper()} 1"
            for library in PROFILE["components"]["libraries"]
        )
        expected = PROFILE["expectedResolvedComponents"]
        component_lines = []
        for category, suffix in AUDITOR.CATEGORY_SUFFIXES.items():
            for component in expected[category]:
                component_lines.append(f"#define CONFIG_{component.upper()}_{suffix} 1")
        return "\n".join(config_lines), "\n".join(component_lines)

    def test_auditor_accepts_only_the_reviewed_resolved_configuration(self):
        config, components = self.audited_configuration()
        AUDITOR.audit_configuration(PROFILE, config, components, self.CONFIGURE_SOURCE)

    def test_auditor_rejects_an_unreviewed_enabled_component(self):
        config, components = self.audited_configuration()
        with self.assertRaisesRegex(ValueError, "unexpected=.*http"):
            AUDITOR.audit_configuration(
                PROFILE,
                config,
                components + "\n#define CONFIG_HTTP_PROTOCOL 1",
                self.CONFIGURE_SOURCE,
            )

    def test_auditor_rejects_an_external_library(self):
        config, components = self.audited_configuration()
        with self.assertRaisesRegex(ValueError, "unexpected=.*libx264"):
            AUDITOR.audit_configuration(
                PROFILE,
                config + "\n#define CONFIG_LIBX264 1",
                components,
                self.CONFIGURE_SOURCE,
            )

    def test_auditor_rejects_external_libraries_without_lib_prefix(self):
        config, components = self.audited_configuration()
        with self.assertRaisesRegex(ValueError, "unexpected=.*lzma.*openssl"):
            AUDITOR.audit_configuration(
                PROFILE,
                config + "\n#define CONFIG_LZMA 1\n#define CONFIG_OPENSSL 1",
                components,
                self.CONFIGURE_SOURCE,
            )

    def test_auditor_rejects_an_unreviewed_internal_library(self):
        config, components = self.audited_configuration()
        with self.assertRaisesRegex(ValueError, "unexpected=.*postproc"):
            AUDITOR.audit_configuration(
                PROFILE,
                config + "\n#define CONFIG_POSTPROC 1",
                components,
                self.CONFIGURE_SOURCE,
            )

    def test_path_arguments_fail_closed(self):
        with self.assertRaises(ValueError):
            RENDERER.validate_path("relative/path", "SDK path")
        with self.assertRaises(ValueError):
            RENDERER.validate_path("/safe\n--enable-gpl", "SDK path")

        class Arguments:
            sdk = "iphoneos"
            sdk_path = "/safe\n--enable-gpl"
            prefix = "/output"
            cc = "/Xcode/clang"
            ar = "/Xcode/ar"
            ranlib = "/Xcode/ranlib"
            strip = "/Xcode/strip"

        with self.assertRaisesRegex(ValueError, "SDK path"):
            RENDERER.configure_arguments(Arguments(), PROFILE)


if __name__ == "__main__":
    unittest.main()
