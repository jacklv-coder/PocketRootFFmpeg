#!/usr/bin/env bash
set -euo pipefail

[[ "$#" -eq 1 && -d "$1/PocketRootFFmpeg.xcframework" ]] || {
    echo "Usage: $0 /absolute/delivery-directory" >&2
    exit 2
}
DELIVERY_DIR="$1"
WORK_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/pocketroot-ffmpeg-link.XXXXXX")"
cleanup() {
    rm -rf "$WORK_ROOT"
}
trap cleanup EXIT

printf '%s\n' \
    '#include <libavutil/avutil.h>' \
    '#include <PocketRootFFmpegBackend.h>' \
    'int main(void) {' \
    '  PRFFmpegCancellation *token = prffmpeg_cancellation_create();' \
    '  prffmpeg_cancellation_cancel(token);' \
    '  prffmpeg_cancellation_destroy(token);' \
    '  return av_version_info() == 0;' \
    '}' \
    > "$WORK_ROOT/main.c"

for SDK in iphoneos iphonesimulator; do
    if [[ "$SDK" == "iphoneos" ]]; then
        TARGET="arm64-apple-ios18.0"
        SLICE="ios-arm64"
    else
        TARGET="arm64-apple-ios18.0-simulator"
        SLICE="ios-arm64-simulator"
    fi
    SDK_PATH="$(xcrun --sdk "$SDK" --show-sdk-path)"
    xcrun --sdk "$SDK" clang \
        -target "$TARGET" \
        -isysroot "$SDK_PATH" \
        "$WORK_ROOT/main.c" \
        -I "$DELIVERY_DIR/PocketRootFFmpeg.xcframework/$SLICE/Headers" \
        "$DELIVERY_DIR/PocketRootFFmpeg.xcframework/$SLICE/"*.a \
        -lz \
        -framework CoreFoundation \
        -framework CoreMedia \
        -framework CoreVideo \
        -framework QuartzCore \
        -framework VideoToolbox \
        -o "$WORK_ROOT/$SDK-smoke"
done

printf '%s\n' \
    '@import PocketRootFFmpegBackend;' \
    'int main(void) { return prffmpeg_cancellation_create() == 0; }' \
    > "$WORK_ROOT/module-consumer.m"
xcrun --sdk iphonesimulator clang \
    -target arm64-apple-ios18.0-simulator \
    -isysroot "$(xcrun --sdk iphonesimulator --show-sdk-path)" \
    -fmodules \
    -fmodule-map-file="$DELIVERY_DIR/PocketRootFFmpeg.xcframework/ios-arm64-simulator/Headers/module.modulemap" \
    "$WORK_ROOT/module-consumer.m" \
    -I "$DELIVERY_DIR/PocketRootFFmpeg.xcframework/ios-arm64-simulator/Headers" \
    "$DELIVERY_DIR/PocketRootFFmpeg.xcframework/ios-arm64-simulator/"*.a \
    -lz \
    -framework CoreFoundation \
    -framework CoreMedia \
    -framework CoreVideo \
    -framework QuartzCore \
    -framework VideoToolbox \
    -o "$WORK_ROOT/module-smoke"

echo "XCFramework device and Simulator link smoke tests passed."
