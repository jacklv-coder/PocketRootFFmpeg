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


def audit_configuration(profile: dict, config: str, component_config: str) -> None:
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
    enabled_external_libraries = {
        name.lower()
        for name in re.findall(r"^#define CONFIG_(LIB[A-Z0-9_]+) 1$", config, re.MULTILINE)
    }
    if enabled_external_libraries:
        raise ValueError(
            f"Unexpected external libraries enabled: {sorted(enabled_external_libraries)}."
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
    args = parser.parse_args()

    profile = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    config = args.config_h.read_text(encoding="utf-8")
    component_config = args.config_components_h.read_text(encoding="utf-8")

    audit_configuration(profile, config, component_config)

    print("FFmpeg iOS configuration matches the reviewed LGPL profile.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyError, OSError, TypeError, ValueError) as error:
        raise SystemExit(f"Configuration audit failed: {error}") from error
