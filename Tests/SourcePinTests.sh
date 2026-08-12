#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

sha256_file() {
    if command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | awk '{print $1}'
    else
        sha256sum "$1" | awk '{print $1}'
    fi
}

python3 -m json.tool "$ROOT_DIR/Manifests/ffmpeg-source.json" >/dev/null
python3 -m json.tool "$ROOT_DIR/Manifests/ios-lgpl-profile.json" >/dev/null
python3 "$ROOT_DIR/Tests/IOSBuildProfileTests.py"
python3 "$ROOT_DIR/Tests/ComplianceTests.py"
python3 "$ROOT_DIR/Tests/IntegrationHostTests.py"
python3 "$ROOT_DIR/Tests/ReleaseTests.py"
python3 "$ROOT_DIR/Scripts/verify-release-readiness.py" --tag v0.1.0
bash -n "$ROOT_DIR/Scripts/build-ios.sh"
bash -n "$ROOT_DIR/Scripts/fetch-source.sh"
bash -n "$ROOT_DIR/Scripts/git-gpgv-wrapper.sh"
bash -n "$ROOT_DIR/Scripts/package-xcframework.sh"
bash -n "$ROOT_DIR/Scripts/prepare-iphone-integration-host.sh"
bash -n "$ROOT_DIR/Scripts/verify-reproducibility.sh"
bash -n "$ROOT_DIR/Tests/verify-xcframework-link.sh"
grep -Fq -- '--no-autostart' "$ROOT_DIR/Scripts/fetch-source.sh"
grep -Fq 'git-gpgv-wrapper.sh' "$ROOT_DIR/Scripts/fetch-source.sh"
grep -Fq 'for attempt in 1 2 3' "$ROOT_DIR/Scripts/fetch-source.sh"
grep -Fq 'for candidate in "$REPOSITORY" "$FALLBACK_REPOSITORY"' \
    "$ROOT_DIR/Scripts/fetch-source.sh"
grep -Fq 'http.version=HTTP/1.1' "$ROOT_DIR/Scripts/fetch-source.sh"
grep -Fq 'FFmpeg source fetch failed after 3 attempts.' "$ROOT_DIR/Scripts/fetch-source.sh"
for variable in CFLAGS CPPFLAGS LDFLAGS MAKEFLAGS PKG_CONFIG_PATH SDKROOT; do
    grep -Eq "^[[:space:]]*$variable([[:space:]]|$)" \
        "$ROOT_DIR/Scripts/build-ios.sh"
done

python3 - "$ROOT_DIR/Manifests/ffmpeg-source.json" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    manifest = json.load(handle)
assert manifest["upstream"]["repository"] == "https://git.ffmpeg.org/ffmpeg.git"
assert manifest["upstream"]["fallbackRepository"] == "https://github.com/FFmpeg/FFmpeg.git"
assert manifest["upstream"]["tagObjectSHA1"] == "1c2c67c0b9f7f66ab32c19dcf7f227bcd290aa4c"
assert manifest["upstream"]["commitSHA1"] == "38b88335f99e76ed89ff3c93f877fdefce736c13"
assert manifest["upstream"]["treeSHA1"] == "1a0883de7a83dc0b87d0fd89c145a7b4553f1563"
assert manifest["signature"]["fingerprint"] == "DD1EC9E8DE085C629B3E1846B18E8928B3948D64"
PY
key_hash="$(sha256_file "$ROOT_DIR/Keys/ffmpeg-tag-signing-key-DD1EC9E8.asc")"
[[ "$key_hash" == "d45547894de8fc2116ed4a5a6f5ebb65912348a035429cb7532f6a4b69766a74" ]]

set +e
invalid_output="$("$ROOT_DIR/Scripts/fetch-source.sh" relative/path 2>&1)"
invalid_status=$?
set -e
[[ "$invalid_status" -eq 2 && "$invalid_output" == *"specific absolute path"* ]]

echo "Source pin contract tests passed."
