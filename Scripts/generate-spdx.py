#!/usr/bin/env python3
"""Generate the deterministic SPDX 2.3 delivery SBOM."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import pathlib


def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-manifest", type=pathlib.Path, required=True)
    parser.add_argument("--profile", type=pathlib.Path, required=True)
    parser.add_argument("--source-archive", type=pathlib.Path, required=True)
    parser.add_argument("--backend-source", type=pathlib.Path, required=True)
    parser.add_argument("--iphoneos-library", type=pathlib.Path, required=True)
    parser.add_argument("--simulator-library", type=pathlib.Path, required=True)
    parser.add_argument("--output", type=pathlib.Path, required=True)
    args = parser.parse_args()

    source = json.loads(args.source_manifest.read_text(encoding="utf-8"))["upstream"]
    profile = json.loads(args.profile.read_text(encoding="utf-8"))
    timestamp = datetime.datetime.fromtimestamp(
        profile["sourceDateEpoch"], datetime.timezone.utc
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
    backend_source_sha256 = sha256(args.backend_source)
    namespace_seed = ":".join(
        (
            sha256(args.source_archive),
            backend_source_sha256,
            sha256(args.iphoneos_library),
            sha256(args.simulator_library),
        )
    )
    namespace = hashlib.sha256(namespace_seed.encode()).hexdigest()
    document = {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": f"PocketRootFFmpeg-{source['version']}",
        "documentNamespace": f"https://github.com/jacklv-coder/PocketRootFFmpeg/sbom/{namespace}",
        "creationInfo": {
            "created": timestamp,
            "creators": ["Organization: PocketRoot contributors", "Tool: PocketRootFFmpeg/generate-spdx.py"],
        },
        "packages": [
            {
                "name": "FFmpeg",
                "SPDXID": "SPDXRef-Package-FFmpeg-Source",
                "versionInfo": source["version"],
                "downloadLocation": source["repository"],
                "filesAnalyzed": False,
                "licenseConcluded": "LGPL-2.1-or-later",
                "licenseDeclared": "LGPL-2.1-or-later",
                "copyrightText": "NOASSERTION",
                "checksums": [{"algorithm": "SHA256", "checksumValue": sha256(args.source_archive)}],
                "externalRefs": [{
                    "referenceCategory": "PACKAGE-MANAGER",
                    "referenceType": "purl",
                    "referenceLocator": f"pkg:generic/ffmpeg@{source['version']}",
                }],
            },
            {
                "name": "PocketRootFFmpeg descriptor backend",
                "SPDXID": "SPDXRef-Package-PocketRoot-Backend",
                "versionInfo": "unreleased",
                "downloadLocation": "NOASSERTION",
                "filesAnalyzed": False,
                "licenseConcluded": "MIT",
                "licenseDeclared": "MIT",
                "copyrightText": "NOASSERTION",
                "checksums": [{
                    "algorithm": "SHA256",
                    "checksumValue": backend_source_sha256,
                }],
                "primaryPackagePurpose": "LIBRARY",
            },
            {
                "name": "PocketRootFFmpeg iOS static library",
                "SPDXID": "SPDXRef-Package-PocketRootFFmpeg-iPhoneOS",
                "versionInfo": source["version"],
                "downloadLocation": "NOASSERTION",
                "filesAnalyzed": False,
                "licenseConcluded": "LGPL-2.1-or-later AND MIT",
                "licenseDeclared": "LGPL-2.1-or-later AND MIT",
                "copyrightText": "NOASSERTION",
                "checksums": [{"algorithm": "SHA256", "checksumValue": sha256(args.iphoneos_library)}],
                "primaryPackagePurpose": "LIBRARY",
                "comment": "arm64 iphoneos static library",
            },
            {
                "name": "PocketRootFFmpeg iOS Simulator static library",
                "SPDXID": "SPDXRef-Package-PocketRootFFmpeg-Simulator",
                "versionInfo": source["version"],
                "downloadLocation": "NOASSERTION",
                "filesAnalyzed": False,
                "licenseConcluded": "LGPL-2.1-or-later AND MIT",
                "licenseDeclared": "LGPL-2.1-or-later AND MIT",
                "copyrightText": "NOASSERTION",
                "checksums": [{"algorithm": "SHA256", "checksumValue": sha256(args.simulator_library)}],
                "primaryPackagePurpose": "LIBRARY",
                "comment": "arm64 iphonesimulator static library",
            },
        ],
        "relationships": [
            {"spdxElementId": "SPDXRef-DOCUMENT", "relationshipType": "DESCRIBES", "relatedSpdxElement": "SPDXRef-Package-PocketRootFFmpeg-iPhoneOS"},
            {"spdxElementId": "SPDXRef-DOCUMENT", "relationshipType": "DESCRIBES", "relatedSpdxElement": "SPDXRef-Package-PocketRootFFmpeg-Simulator"},
            {"spdxElementId": "SPDXRef-Package-PocketRootFFmpeg-iPhoneOS", "relationshipType": "GENERATED_FROM", "relatedSpdxElement": "SPDXRef-Package-FFmpeg-Source"},
            {"spdxElementId": "SPDXRef-Package-PocketRootFFmpeg-Simulator", "relationshipType": "GENERATED_FROM", "relatedSpdxElement": "SPDXRef-Package-FFmpeg-Source"},
            {"spdxElementId": "SPDXRef-Package-PocketRootFFmpeg-iPhoneOS", "relationshipType": "GENERATED_FROM", "relatedSpdxElement": "SPDXRef-Package-PocketRoot-Backend"},
            {"spdxElementId": "SPDXRef-Package-PocketRootFFmpeg-Simulator", "relationshipType": "GENERATED_FROM", "relatedSpdxElement": "SPDXRef-Package-PocketRoot-Backend"},
        ],
    }
    args.output.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
