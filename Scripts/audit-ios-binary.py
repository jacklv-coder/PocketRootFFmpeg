#!/usr/bin/env python3
"""Audit packaged FFmpeg archives and emit machine-readable evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import subprocess


FORBIDDEN_SYMBOLS = re.compile(
    (
        r"(?:^|_)(?:"
        r"ffmpeg_main|x264|x265|vpx|lame|aacEnc(?:oder)?[A-Z]|aacDec(?:oder)?[A-Z]|"
        r"SSL|OPENSSL|EVP|X509|BIO|GNUTLS|gnutls"
        r")(?:_|$)?"
    ),
)
REQUIRED_BACKEND_SYMBOLS = {
    "_prffmpeg_cancellation_cancel",
    "_prffmpeg_cancellation_create",
    "_prffmpeg_cancellation_destroy",
    "_prffmpeg_extract_thumbnail",
}


def sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(*arguments: str) -> str:
    return subprocess.run(arguments, check=True, capture_output=True, text=True).stdout.strip()


def audit_archive(path: pathlib.Path, platform: str) -> dict:
    if not path.is_file():
        raise ValueError(f"Missing packaged archive: {path}")
    architectures = run("xcrun", "lipo", "-archs", str(path)).split()
    if architectures != ["arm64"]:
        raise ValueError(f"Unexpected architectures for {platform}: {architectures}")
    symbol_lines = [line.split() for line in run("xcrun", "nm", "-g", str(path)).splitlines()]
    symbols = [parts[-1] for parts in symbol_lines if parts]
    forbidden = sorted({symbol for symbol in symbols if FORBIDDEN_SYMBOLS.search(symbol)})
    if forbidden:
        raise ValueError(f"Forbidden symbols in {platform}: {forbidden}")
    defined_symbol_lines = [
        line.split()
        for line in run("xcrun", "nm", "-gU", str(path)).splitlines()
    ]
    defined_symbols = {parts[-1] for parts in defined_symbol_lines if parts}
    missing_backend_symbols = sorted(REQUIRED_BACKEND_SYMBOLS - defined_symbols)
    if missing_backend_symbols:
        raise ValueError(
            f"Missing PocketRoot backend symbols in {platform}: {missing_backend_symbols}"
        )
    return {
        "platform": platform,
        "path": path.name,
        "sha256": sha256(path),
        "architectures": architectures,
        "globalDefinedSymbolCount": len(symbols),
        "forbiddenSymbolMatches": forbidden,
        "requiredBackendSymbols": sorted(REQUIRED_BACKEND_SYMBOLS),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--iphoneos", type=pathlib.Path, required=True)
    parser.add_argument("--iphonesimulator", type=pathlib.Path, required=True)
    parser.add_argument("--output", type=pathlib.Path, required=True)
    args = parser.parse_args()
    report = {
        "schemaVersion": 1,
        "result": "passed",
        "archives": [
            audit_archive(args.iphoneos, "iphoneos"),
            audit_archive(args.iphonesimulator, "iphonesimulator"),
        ],
    }
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        raise SystemExit(f"Binary audit failed: {error}") from error
