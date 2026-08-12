#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOST_DIR="$ROOT_DIR/Tests/iPhoneIntegrationHost"

usage() {
    echo "Usage: $0 /absolute/audited/delivery-directory" >&2
}

for command in ditto git shasum xcodebuild; do
    command -v "$command" >/dev/null 2>&1 || {
        echo "Required command is unavailable: $command" >&2
        exit 2
    }
done

[[ "$#" -eq 1 ]] || { usage; exit 2; }
DELIVERY_DIR="$1"
[[ -z "$(git -C "$ROOT_DIR" status --porcelain --untracked-files=no)" ]] || {
    echo "Candidate worktree must have no tracked changes before preparing evidence." >&2
    exit 2
}
[[ "$DELIVERY_DIR" == /* && -d "$DELIVERY_DIR" ]] || {
    echo "Delivery must be an existing absolute directory." >&2
    exit 2
}
XCFRAMEWORK="$DELIVERY_DIR/PocketRootFFmpeg.xcframework"
[[ -d "$XCFRAMEWORK" ]] || {
    echo "Delivery is missing PocketRootFFmpeg.xcframework." >&2
    exit 2
}
[[ -f "$DELIVERY_DIR/Compliance/SHA256SUMS" ]] || {
    echo "Delivery is missing audited compliance checksums." >&2
    exit 2
}
(
    cd "$DELIVERY_DIR"
    shasum -a 256 --check --status Compliance/SHA256SUMS
) || {
    echo "Delivery contents do not match the audited checksum manifest." >&2
    exit 1
}

VENDOR_DIR="$HOST_DIR/Vendor"
VENDORED_XCFRAMEWORK="$VENDOR_DIR/PocketRootFFmpeg.xcframework"
[[ ! -e "$VENDORED_XCFRAMEWORK" ]] || {
    echo "Vendored XCFramework already exists; remove it before preparing a different candidate." >&2
    exit 2
}

mkdir -p "$VENDOR_DIR"
ditto "$XCFRAMEWORK" "$VENDORED_XCFRAMEWORK"

TESTED_COMMIT="$(git -C "$ROOT_DIR" rev-parse HEAD)"
XCODE_VERSION="$(xcodebuild -version | awk 'NR == 1 { print $2 }')"
DELIVERY_SHA256="$(
    shasum -a 256 "$DELIVERY_DIR/Compliance/SHA256SUMS" | awk '{print $1}'
)"
{
    printf 'POCKETROOT_TESTED_COMMIT = %s\n' "$TESTED_COMMIT"
    printf 'POCKETROOT_DELIVERY_MANIFEST_SHA256 = %s\n' "$DELIVERY_SHA256"
    printf 'POCKETROOT_XCODE_VERSION = %s\n' "$XCODE_VERSION"
    printf 'DEVELOPMENT_TEAM = %s\n' "${POCKETROOT_DEVELOPMENT_TEAM:-}"
} > "$HOST_DIR/Local.xcconfig"

echo "Prepared iPhone integration host for commit $TESTED_COMMIT."
echo "Open: $HOST_DIR/PocketRootFFmpegIntegrationHost.xcodeproj"
