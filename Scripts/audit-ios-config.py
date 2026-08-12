#!/usr/bin/env python3
"""Fail closed unless an FFmpeg configure result matches the reviewed profile."""

from __future__ import annotations

import argparse
import json
import pathlib
import re


ROOT = pathlib.Path(__file__).resolve().parents[1]
PROFILE_PATH = ROOT / "Manifests" / "ios-lgpl-profile.json"
CATEGORY_SUFFIXES = {
    "decoders": "DECODER",
    "encoders": "ENCODER",
    "demuxers": "DEMUXER",
    "muxers": "MUXER",
    "parsers": "PARSER",
    "bitstreamFilters": "BSF",
    "protocols": "PROTOCOL",
    "filters": "FILTER",
    "hardwareAccelerators": "HWACCEL",
}
FFMPEG_LIBRARY_NAMES = {
    "avcodec",
    "avdevice",
    "avfilter",
    "avformat",
    "avutil",
    "postproc",
    "swresample",
    "swscale",
}
EXTERNAL_LIBRARY_LIST_NAMES = (
    "EXTERNAL_AUTODETECT_LIBRARY_LIST",
    "EXTERNAL_LIBRARY_GPL_LIST",
    "EXTERNAL_LIBRARY_NONFREE_LIST",
    "EXTERNAL_LIBRARY_VERSION3_LIST",
    "EXTERNAL_LIBRARY_GPLV3_LIST",
    "EXTERNAL_LIBRARY_LIST",
    "HWACCEL_AUTODETECT_LIBRARY_LIST",
    "HWACCEL_LIBRARY_NONFREE_LIST",
    "HWACCEL_LIBRARY_LIST",
)


def enabled_values(text: str, suffix: str) -> set[str]:
    pattern = rf"^#define CONFIG_([A-Z0-9_]+_{suffix}) 1$"
    return {
        match.group(1)[: -(len(suffix) + 1)].lower()
        for match in re.finditer(pattern, text, re.MULTILINE)
    }


def require_define(text: str, name: str, expected: int) -> None:
    actual = re.search(rf"^#define {re.escape(name)} ([01])$", text, re.MULTILINE)
    if actual is None or int(actual.group(1)) != expected:
        raise ValueError(f"Expected {name}={expected}.")


def external_library_names(configure_source: str) -> set[str]:
    names = set()
    for list_name in EXTERNAL_LIBRARY_LIST_NAMES:
        match = re.search(
            rf'^\s*{re.escape(list_name)}="\n(.*?)\n"',
            configure_source,
            re.MULTILINE | re.DOTALL,
        )
        if match is None:
            raise ValueError(f"Pinned configure is missing {list_name}.")
        names.update(
            token
            for token in match.group(1).split()
            if not token.startswith("$")
        )
    return names


def audit_configuration(
    profile: dict,
    config: str,
    component_config: str,
    configure_source: str,
) -> None:
    for name in ("CONFIG_GPL", "CONFIG_GPLV3", "CONFIG_NONFREE", "CONFIG_VERSION3"):
        require_define(config, name, 0)
    for name in (
        "CONFIG_NETWORK",
        "CONFIG_AVDEVICE",
        "CONFIG_FFMPEG",
        "CONFIG_FFPLAY",
        "CONFIG_FFPROBE",
        "CONFIG_DOC",
        "CONFIG_AUTODETECT",
        "CONFIG_SHARED",
    ):
        require_define(config, name, 0)
    for name in (
        "CONFIG_ZLIB",
        "CONFIG_VIDEOTOOLBOX",
        "CONFIG_STATIC",
        "CONFIG_SMALL",
        "CONFIG_PIC",
    ):
        require_define(config, name, 1)
    known_external_libraries = external_library_names(configure_source)
    enabled_external_libraries = {
        library
        for library in known_external_libraries
        if re.search(
            rf"^#define CONFIG_{re.escape(library.upper())} 1$",
            config,
            re.MULTILINE,
        )
    }
    expected_external_libraries = set(profile["expectedEnabledExternalComponents"])
    if enabled_external_libraries != expected_external_libraries:
        missing = sorted(expected_external_libraries - enabled_external_libraries)
        unexpected = sorted(enabled_external_libraries - expected_external_libraries)
        raise ValueError(
            "Enabled external libraries differ from the reviewed profile; "
            f"missing={missing}, unexpected={unexpected}."
        )
    expected_libraries = set(profile["components"]["libraries"])
    enabled_libraries = {
        library
        for library in FFMPEG_LIBRARY_NAMES
        if re.search(
            rf"^#define CONFIG_{re.escape(library.upper())} 1$",
            config,
            re.MULTILINE,
        )
    }
    if enabled_libraries != expected_libraries:
        missing = sorted(expected_libraries - enabled_libraries)
        unexpected = sorted(enabled_libraries - expected_libraries)
        raise ValueError(
            "Enabled FFmpeg libraries differ from the reviewed profile; "
            f"missing={missing}, unexpected={unexpected}."
        )

    for category, suffix in CATEGORY_SUFFIXES.items():
        expected = set(profile["expectedResolvedComponents"][category])
        actual = enabled_values(component_config, suffix)
        if actual != expected:
            missing = sorted(expected - actual)
            unexpected = sorted(actual - expected)
            raise ValueError(
                f"Resolved {category} differ from the reviewed profile; "
                f"missing={missing}, unexpected={unexpected}."
            )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("config_h", type=pathlib.Path)
    parser.add_argument("config_components_h", type=pathlib.Path)
    parser.add_argument("configure_source", type=pathlib.Path)
    args = parser.parse_args()

    profile = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    config = args.config_h.read_text(encoding="utf-8")
    component_config = args.config_components_h.read_text(encoding="utf-8")
    configure_source = args.configure_source.read_text(encoding="utf-8")

    audit_configuration(profile, config, component_config, configure_source)

    print("FFmpeg iOS configuration matches the reviewed LGPL profile.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyError, OSError, TypeError, ValueError) as error:
        raise SystemExit(f"Configuration audit failed: {error}") from error
