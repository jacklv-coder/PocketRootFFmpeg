#!/usr/bin/env python3
"""Render the reviewed FFmpeg configure arguments for one iOS slice."""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys


ROOT = pathlib.Path(__file__).resolve().parents[1]
PROFILE_PATH = ROOT / "Manifests" / "ios-lgpl-profile.json"
SUPPORTED_SDKS = {"iphoneos": "", "iphonesimulator": "-simulator"}


def load_profile() -> dict:
    with PROFILE_PATH.open(encoding="utf-8") as handle:
        profile = json.load(handle)
    if profile.get("schemaVersion") != 1:
        raise ValueError("Unsupported iOS LGPL profile schema.")
    return profile


def validate_path(value: str, label: str) -> str:
    if not pathlib.PurePath(value).is_absolute() or "\n" in value or "\r" in value:
        raise ValueError(f"{label} must be a single-line absolute path.")
    return value


def configure_arguments(args: argparse.Namespace, profile: dict) -> list[str]:
    if args.sdk not in SUPPORTED_SDKS:
        raise ValueError(f"Unsupported Apple SDK: {args.sdk}")

    architecture = next(
        (item["arch"] for item in profile["architectures"] if item["sdk"] == args.sdk),
        None,
    )
    if architecture != "arm64":
        raise ValueError(f"The reviewed profile does not contain an arm64 {args.sdk} slice.")

    deployment_target = profile["deploymentTarget"]
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)", deployment_target):
        raise ValueError("The deployment target is invalid.")
    target = f"arm64-apple-ios{deployment_target}{SUPPORTED_SDKS[args.sdk]}"
    sdk_path = validate_path(args.sdk_path, "SDK path")
    components = profile["components"]

    rendered = [
        f"--prefix={validate_path(args.prefix, 'Install prefix')}",
        "--target-os=darwin",
        "--arch=arm64",
        "--enable-cross-compile",
        f"--cc={validate_path(args.cc, 'C compiler')}",
        f"--ar={validate_path(args.ar, 'Archiver')}",
        f"--ranlib={validate_path(args.ranlib, 'Archive indexer')}",
        f"--strip={validate_path(args.strip, 'Strip tool')}",
        f"--sysroot={sdk_path}",
        (
            f"--extra-cflags=-target {target} -isysroot {sdk_path} "
            f"-ffile-prefix-map={validate_path(args.source_root, 'Source root')}=/FFmpeg "
            f"-fdebug-prefix-map={validate_path(args.source_root, 'Source root')}=/FFmpeg"
        ),
        f"--extra-ldflags=-target {target} -isysroot {sdk_path}",
        "--enable-static",
        "--disable-shared",
        "--enable-pic",
        "--enable-small",
        "--disable-debug",
        "--disable-programs",
        "--disable-doc",
        "--disable-network",
        "--disable-autodetect",
        "--disable-everything",
        "--disable-avdevice",
        "--enable-zlib",
        "--enable-videotoolbox",
    ]

    categories = (
        ("libraries", ""),
        ("decoders", "decoder"),
        ("encoders", "encoder"),
        ("demuxers", "demuxer"),
        ("muxers", "muxer"),
        ("parsers", "parser"),
        ("bitstreamFilters", "bsf"),
        ("protocols", "protocol"),
        ("filters", "filter"),
        ("hardwareAccelerators", "hwaccel"),
    )
    for key, configure_name in categories:
        values = components[key]
        if not values or any(not re.fullmatch(r"[a-z0-9_]+", value) for value in values):
            raise ValueError(f"Invalid or empty component list: {key}")
        if configure_name:
            rendered.append(f"--enable-{configure_name}={','.join(values)}")
        else:
            rendered.extend(f"--enable-{value}" for value in values)

    forbidden = set(profile["licensePolicy"]["forbiddenConfigureFlags"])
    if forbidden.intersection(rendered):
        raise ValueError("The rendered configuration enables a forbidden license mode.")
    if any("\n" in value or "\r" in value for value in rendered):
        raise ValueError("Rendered arguments must be single-line values.")
    return rendered


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk", required=True)
    parser.add_argument("--sdk-path", required=True)
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--source-root", required=True)
    parser.add_argument("--cc", required=True)
    parser.add_argument("--ar", required=True)
    parser.add_argument("--ranlib", required=True)
    parser.add_argument("--strip", required=True)
    parser.add_argument("--format", choices=("lines", "json"), default="lines")
    args = parser.parse_args()
    try:
        rendered = configure_arguments(args, load_profile())
    except (KeyError, TypeError, ValueError) as error:
        parser.error(str(error))
    if args.format == "json":
        json.dump(rendered, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        print(*rendered, sep="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
