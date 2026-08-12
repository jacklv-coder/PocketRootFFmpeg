#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

usage() {
    echo "Usage: $0 /absolute/build-output /absolute/new/delivery-directory" >&2
}

require_command() {
    command -v "$1" >/dev/null 2>&1 || {
        echo "Required command is unavailable: $1" >&2
        exit 2
    }
}

[[ "$#" -eq 2 ]] || { usage; exit 2; }
BUILD_OUTPUT="$1"
DELIVERY_DIR="$2"
[[ "$BUILD_OUTPUT" == /* && -d "$BUILD_OUTPUT" ]] || {
    echo "Build output must be an existing absolute directory." >&2
    exit 2
}
[[ "$DELIVERY_DIR" == /* && "$DELIVERY_DIR" != "/" && ! -e "$DELIVERY_DIR" ]] || {
    echo "Delivery must be a specific new absolute directory." >&2
    exit 2
}
[[ "$(uname -s)" == "Darwin" ]] || {
    echo "XCFramework packaging requires macOS and Xcode." >&2
    exit 2
}
for command in libtool python3 xcrun; do
    require_command "$command"
done

WORK_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/pocketroot-ffmpeg-package.XXXXXX")"
cleanup() {
    rm -rf "$WORK_ROOT"
}
trap cleanup EXIT
STAGING_DIR="$WORK_ROOT/delivery"
mkdir -p "$STAGING_DIR/Compliance" "$STAGING_DIR/Metadata" "$STAGING_DIR/Source"

LIBRARIES=(PocketRootFFmpegBackend avcodec avfilter avformat avutil swresample swscale)
for SDK in iphoneos iphonesimulator; do
    SLICE_DIR="$BUILD_OUTPUT/slices/$SDK"
    [[ -d "$SLICE_DIR/include" ]] || {
        echo "Missing headers for $SDK." >&2
        exit 1
    }
    INPUT_LIBRARIES=()
    for library in "${LIBRARIES[@]}"; do
        archive="$SLICE_DIR/lib/lib$library.a"
        [[ -f "$archive" ]] || {
            echo "Missing reviewed library: $archive" >&2
            exit 1
        }
        INPUT_LIBRARIES+=("$archive")
    done
    libtool -static -D -o "$WORK_ROOT/libPocketRootFFmpeg-$SDK.a" "${INPUT_LIBRARIES[@]}"
done

xcrun xcodebuild -create-xcframework \
    -library "$WORK_ROOT/libPocketRootFFmpeg-iphoneos.a" \
    -headers "$BUILD_OUTPUT/slices/iphoneos/include" \
    -library "$WORK_ROOT/libPocketRootFFmpeg-iphonesimulator.a" \
    -headers "$BUILD_OUTPUT/slices/iphonesimulator/include" \
    -output "$STAGING_DIR/PocketRootFFmpeg.xcframework"
python3 - "$STAGING_DIR/PocketRootFFmpeg.xcframework/Info.plist" <<'PY'
import plistlib
import sys

path = sys.argv[1]
with open(path, "rb") as handle:
    document = plistlib.load(handle)
document["AvailableLibraries"].sort(key=lambda value: value["LibraryIdentifier"])
with open(path, "wb") as handle:
    plistlib.dump(document, handle, fmt=plistlib.FMT_XML, sort_keys=True)
PY

cp -R "$BUILD_OUTPUT/metadata/." "$STAGING_DIR/Metadata/"
cp -R "$BUILD_OUTPUT/source/." "$STAGING_DIR/Source/"
cp "$ROOT_DIR/Compliance/NOTICE.md" "$STAGING_DIR/Compliance/"
cp "$ROOT_DIR/Compliance/RELINKING.md" "$STAGING_DIR/Compliance/"

"$ROOT_DIR/Scripts/audit-ios-binary.py" \
    --iphoneos "$WORK_ROOT/libPocketRootFFmpeg-iphoneos.a" \
    --iphonesimulator "$WORK_ROOT/libPocketRootFFmpeg-iphonesimulator.a" \
    --output "$STAGING_DIR/Compliance/binary-audit.json"
"$ROOT_DIR/Scripts/generate-spdx.py" \
    --source-manifest "$BUILD_OUTPUT/metadata/ffmpeg-source.json" \
    --profile "$BUILD_OUTPUT/metadata/ios-lgpl-profile.json" \
    --source-archive "$BUILD_OUTPUT/source/ffmpeg-source.tar.gz" \
    --backend-source "$BUILD_OUTPUT/source/pocketroot-backend/PocketRootFFmpegBackend.c" \
    --iphoneos-library "$WORK_ROOT/libPocketRootFFmpeg-iphoneos.a" \
    --simulator-library "$WORK_ROOT/libPocketRootFFmpeg-iphonesimulator.a" \
    --output "$STAGING_DIR/Compliance/sbom.spdx.json"
"$ROOT_DIR/Scripts/generate-checksums.py" \
    "$STAGING_DIR" "$STAGING_DIR/Compliance/SHA256SUMS"

mv "$STAGING_DIR" "$DELIVERY_DIR"
echo "Packaged audited PocketRootFFmpeg XCFramework: $DELIVERY_DIR"
