#!/usr/bin/env python3
"""Create a byte-reproducible ZIP from an audited delivery directory."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import pathlib
import re
import stat
import zipfile


TAG_PATTERN = re.compile(r"v([0-9]+\.[0-9]+\.[0-9]+)")


def archive_timestamp(delivery: pathlib.Path) -> tuple[int, int, int, int, int, int]:
    profile_path = delivery / "Metadata" / "ios-lgpl-profile.json"
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    epoch = profile["sourceDateEpoch"]
    if not isinstance(epoch, int) or epoch <= 0:
        raise ValueError("sourceDateEpoch must be a positive integer")
    value = datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc)
    if value.year < 1980:
        raise ValueError("sourceDateEpoch predates the ZIP timestamp range")
    return (value.year, value.month, value.day, value.hour, value.minute, value.second)


def zip_info(name: str, timestamp: tuple[int, int, int, int, int, int], mode: int) -> zipfile.ZipInfo:
    value = zipfile.ZipInfo(name, timestamp)
    value.create_system = 3
    value.compress_type = zipfile.ZIP_DEFLATED
    value.external_attr = (mode & 0xFFFF) << 16
    value.extra = b""
    value.comment = b""
    return value


def create_archive(delivery: pathlib.Path, output: pathlib.Path, tag: str) -> str:
    match = TAG_PATTERN.fullmatch(tag)
    if match is None:
        raise ValueError("release tag must use vMAJOR.MINOR.PATCH")
    if delivery.is_symlink():
        raise ValueError("delivery must not be a symbolic link")
    delivery = delivery.resolve(strict=True)
    if not delivery.is_dir():
        raise ValueError("delivery must be a directory")
    if not output.is_absolute():
        raise ValueError("output must be a specific new absolute path")
    output = output.resolve()
    if output == pathlib.Path("/") or output.exists():
        raise ValueError("output must be a specific new absolute path")

    timestamp = archive_timestamp(delivery)
    prefix = f"PocketRootFFmpeg-{match.group(1)}"
    paths = sorted(delivery.rglob("*"), key=lambda path: path.relative_to(delivery).as_posix())
    for path in paths:
        if path.is_symlink():
            raise ValueError(f"delivery contains a symbolic link: {path.relative_to(delivery)}")
        if not path.is_dir() and not path.is_file():
            raise ValueError(f"delivery contains an unsupported file: {path.relative_to(delivery)}")

    with zipfile.ZipFile(output, mode="x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.writestr(zip_info(f"{prefix}/", timestamp, stat.S_IFDIR | 0o755), b"")
        for path in paths:
            relative = path.relative_to(delivery).as_posix()
            name = f"{prefix}/{relative}"
            if path.is_dir():
                archive.writestr(zip_info(f"{name}/", timestamp, stat.S_IFDIR | 0o755), b"")
            else:
                info = zip_info(name, timestamp, stat.S_IFREG | 0o644)
                with path.open("rb") as source, archive.open(info, mode="w") as destination:
                    for chunk in iter(lambda: source.read(1024 * 1024), b""):
                        destination.write(chunk)

    digest_value = hashlib.sha256()
    with output.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest_value.update(chunk)
    digest = digest_value.hexdigest()
    return digest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("delivery", type=pathlib.Path)
    parser.add_argument("output", type=pathlib.Path)
    parser.add_argument("--tag", required=True)
    args = parser.parse_args()
    digest = create_archive(args.delivery, args.output, args.tag)
    print(f"{digest}  {args.output.name}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, TypeError, ValueError, zipfile.BadZipFile) as error:
        raise SystemExit(f"Release archive failed: {error}") from error
