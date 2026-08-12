#!/usr/bin/env python3
"""Validate the explicit physical-iPhone gate for a binary release."""

from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import re
from typing import Optional


ROOT = pathlib.Path(__file__).resolve().parents[1]
TAG_PATTERN = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+")
COMMIT_PATTERN = re.compile(r"[0-9a-f]{40}")
REQUIRED_CHECKS = {
    "thumbnailJPEG",
    "thumbnailPNG",
    "cancellation",
    "timeout",
    "outputLimit",
}


def validate(tag: str, commit: Optional[str], require_passed: bool) -> dict:
    if TAG_PATTERN.fullmatch(tag) is None:
        raise ValueError("release tag must use vMAJOR.MINOR.PATCH")
    path = ROOT / "Release" / "iPhoneIntegration.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("schemaVersion") != 1 or document.get("releaseTag") != tag:
        raise ValueError("iPhone integration evidence is not bound to this release tag")
    if set(document.get("checks", {})) != REQUIRED_CHECKS:
        raise ValueError("iPhone integration evidence has an unexpected check set")
    if any(type(value) is not bool for value in document["checks"].values()):
        raise ValueError("iPhone integration check values must be booleans")
    status = document.get("status")
    if status not in {"pending", "passed"}:
        raise ValueError("iPhone integration status must be pending or passed")
    if not require_passed:
        return document
    if status != "passed" or not all(document["checks"].values()):
        raise ValueError("physical iPhone integration has not passed every release check")
    if commit is None or COMMIT_PATTERN.fullmatch(commit) is None:
        raise ValueError("release commit must be a lowercase 40-character SHA-1")
    tested_commit = document.get("testedCommit")
    if not isinstance(tested_commit, str) or COMMIT_PATTERN.fullmatch(tested_commit) is None:
        raise ValueError("physical iPhone evidence has an invalid tested commit")
    for key in ("deviceModel", "osVersion", "xcodeVersion"):
        if not isinstance(document.get(key), str) or not document[key].strip():
            raise ValueError(f"missing physical iPhone evidence field: {key}")
    if re.fullmatch(r"iPhone[0-9]+,[0-9]+", document["deviceModel"]) is None:
        raise ValueError(
            "deviceModel must be a physical iPhone hardware identifier such as iPhone18,1"
        )
    delivery_digest = document.get("deliveryManifestSHA256")
    if not isinstance(delivery_digest, str) or re.fullmatch(r"[0-9a-f]{64}", delivery_digest) is None:
        raise ValueError("physical iPhone evidence has an invalid delivery manifest checksum")
    tested_at = document.get("testedAt")
    if not isinstance(tested_at, str) or not tested_at.endswith("Z"):
        raise ValueError("testedAt must be an ISO-8601 UTC timestamp")
    datetime.datetime.fromisoformat(tested_at.removesuffix("Z") + "+00:00")
    notes = ROOT / "Release" / f"{tag}.md"
    if not notes.is_file():
        raise ValueError("release notes are missing")
    return document


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", required=True)
    parser.add_argument("--commit")
    parser.add_argument("--require-passed", action="store_true")
    args = parser.parse_args()
    validate(args.tag, args.commit, args.require_passed)
    print(f"Release readiness evidence is valid for {args.tag}.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyError, OSError, TypeError, ValueError, json.JSONDecodeError) as error:
        raise SystemExit(f"Release readiness failed: {error}") from error
