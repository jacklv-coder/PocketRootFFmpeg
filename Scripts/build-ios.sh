#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

usage() {
    echo "Usage: $0 /absolute/new/output-directory" >&2
}

require_command() {
    command -v "$1" >/dev/null 2>&1 || {
        echo "Required command is unavailable: $1" >&2
        exit 2
    }
}

[[ "$#" -eq 1 ]] || { usage; exit 2; }
OUTPUT_DIR="$1"
[[ "$OUTPUT_DIR" == /* && "$OUTPUT_DIR" != "/" ]] || {
    echo "Output must be a specific absolute path." >&2
    exit 2
}
[[ ! -e "$OUTPUT_DIR" ]] || {
    echo "Output already exists: $OUTPUT_DIR" >&2
    exit 2
}
[[ "$(uname -s)" == "Darwin" ]] || {
    echo "The deterministic iOS build requires macOS and Xcode." >&2
    exit 2
}

for command in git gpg gzip make python3 xcrun; do
    require_command "$command"
done

PROFILE_VALUES_TEXT="$(python3 - "$ROOT_DIR/Manifests/ios-lgpl-profile.json" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    profile = json.load(handle)
print(profile["toolchainPolicy"]["minimumXcodeMajorVersion"])
print(profile["sourceDateEpoch"])
print(profile["deploymentTarget"])
PY
)"
PROFILE_VALUES=()
while IFS= read -r value; do
    PROFILE_VALUES+=("$value")
done <<< "$PROFILE_VALUES_TEXT"
[[ "${#PROFILE_VALUES[@]}" -eq 3 ]] || {
    echo "The iOS LGPL profile is incomplete." >&2
    exit 2
}
MINIMUM_XCODE_MAJOR="${PROFILE_VALUES[0]}"
PROFILE_SOURCE_DATE_EPOCH="${PROFILE_VALUES[1]}"
DEPLOYMENT_TARGET="${PROFILE_VALUES[2]}"
[[ "$MINIMUM_XCODE_MAJOR" =~ ^[1-9][0-9]*$ ]] || {
    echo "The profile minimum Xcode major version is invalid." >&2
    exit 2
}
[[ "$PROFILE_SOURCE_DATE_EPOCH" =~ ^[1-9][0-9]*$ ]] || {
    echo "The profile source date epoch is invalid." >&2
    exit 2
}
[[ "$DEPLOYMENT_TARGET" =~ ^[0-9]+\.[0-9]+$ ]] || {
    echo "The profile deployment target is invalid." >&2
    exit 2
}

XCODE_MAJOR="$(xcrun xcodebuild -version | awk 'NR == 1 { split($2, parts, "."); print parts[1] }')"
[[ "$XCODE_MAJOR" =~ ^[0-9]+$ && "$XCODE_MAJOR" -ge "$MINIMUM_XCODE_MAJOR" ]] || {
    echo "Xcode $MINIMUM_XCODE_MAJOR or newer is required." >&2
    exit 2
}

TEMP_ROOT="${TMPDIR:-/tmp}"
# TMPDIR normally ends in "/" on macOS. Remove every trailing separator
# (except the root itself) so Clang's canonical paths match prefix maps.
while [[ "$TEMP_ROOT" != "/" && "$TEMP_ROOT" == */ ]]; do
    TEMP_ROOT="${TEMP_ROOT%/}"
done
WORK_ROOT="$(mktemp -d "$TEMP_ROOT/pocketroot-ffmpeg-build.XXXXXX")"
cleanup() {
    rm -rf "$WORK_ROOT"
}
trap cleanup EXIT

SOURCE_DIR="$WORK_ROOT/source"
SOURCE_ARCHIVE="$WORK_ROOT/ffmpeg-source.tar"
STAGING_DIR="$WORK_ROOT/output"
BUILD_JOBS="${POCKETROOT_FFMPEG_BUILD_JOBS:-$(sysctl -n hw.ncpu)}"
[[ "$BUILD_JOBS" =~ ^[1-9][0-9]*$ ]] || {
    echo "POCKETROOT_FFMPEG_BUILD_JOBS must be a positive integer." >&2
    exit 2
}

export LC_ALL=C
export TZ=UTC
export ZERO_AR_DATE=1
export SOURCE_DATE_EPOCH="$PROFILE_SOURCE_DATE_EPOCH"

# Only DEVELOPER_DIR may select the Xcode installation. Do not allow ambient
# compiler, linker, include, package-discovery, or deployment settings to alter
# the reviewed configure profile.
SANITIZED_BUILD_VARIABLES=(
    AR
    AS
    CC
    CFLAGS
    CPATH
    CPP
    CPPFLAGS
    CROSS_PREFIX
    CXX
    CXXFLAGS
    C_INCLUDE_PATH
    CPLUS_INCLUDE_PATH
    DYLD_LIBRARY_PATH
    GNUMAKEFLAGS
    IPHONEOS_DEPLOYMENT_TARGET
    LD
    LDFLAGS
    LD_LIBRARY_PATH
    LIBRARY_PATH
    MACOSX_DEPLOYMENT_TARGET
    MAKEFLAGS
    MFLAGS
    NM
    OBJCFLAGS
    OBJCXXFLAGS
    PKG_CONFIG
    PKG_CONFIG_LIBDIR
    PKG_CONFIG_PATH
    PKG_CONFIG_SYSROOT_DIR
    SDKROOT
    STRIP
)
for variable in "${SANITIZED_BUILD_VARIABLES[@]}"; do
    unset "$variable"
done

"$ROOT_DIR/Scripts/fetch-source.sh" "$SOURCE_DIR" "$SOURCE_ARCHIVE"
git -C "$SOURCE_DIR" apply --check \
    "$ROOT_DIR/Patches/ffmpeg-limit-packet-allocation.patch"
git -C "$SOURCE_DIR" apply \
    "$ROOT_DIR/Patches/ffmpeg-limit-packet-allocation.patch"
mkdir -p "$STAGING_DIR/slices" "$STAGING_DIR/metadata" "$STAGING_DIR/source"

for SDK in iphoneos iphonesimulator; do
    SDK_PATH="$(xcrun --sdk "$SDK" --show-sdk-path)"
    CC_PATH="$(xcrun --sdk "$SDK" --find clang)"
    AR_PATH="$(xcrun --sdk "$SDK" --find ar)"
    RANLIB_PATH="$(xcrun --sdk "$SDK" --find ranlib)"
    STRIP_PATH="$(xcrun --sdk "$SDK" --find strip)"
    BUILD_DIR="$WORK_ROOT/build/$SDK"
    INSTALL_DIR="$STAGING_DIR/slices/$SDK"
    INSTALL_PREFIX="/PocketRootFFmpeg/slices/$SDK"
    INSTALL_ROOT="$WORK_ROOT/install-root/$SDK"
    mkdir -p "$BUILD_DIR"

    ARGUMENTS_FILE="$WORK_ROOT/$SDK-configure-arguments.txt"
    "$ROOT_DIR/Scripts/render-ios-config.py" \
        --sdk "$SDK" \
        --sdk-path "$SDK_PATH" \
        --prefix "$INSTALL_PREFIX" \
        --cc "$CC_PATH" \
        --ar "$AR_PATH" \
        --ranlib "$RANLIB_PATH" \
        --strip "$STRIP_PATH" \
        > "$ARGUMENTS_FILE"
    CONFIGURE_ARGUMENTS=()
    while IFS= read -r argument; do
        CONFIGURE_ARGUMENTS+=("$argument")
    done < "$ARGUMENTS_FILE"
    [[ "${#CONFIGURE_ARGUMENTS[@]}" -gt 0 ]] || {
        echo "No configure arguments were rendered for $SDK." >&2
        exit 1
    }

    (
        cd "$BUILD_DIR"
        # FFmpeg builds generated sources from BUILD_DIR as well as checked-out
        # sources from SOURCE_DIR. Map the entire random work root so neither
        # location can leak into object files and make independent builds differ.
        export CFLAGS="-ffile-prefix-map=$WORK_ROOT=/PocketRootFFmpegBuild -fdebug-prefix-map=$WORK_ROOT=/PocketRootFFmpegBuild"
        "$SOURCE_DIR/configure" "${CONFIGURE_ARGUMENTS[@]}"
        "$ROOT_DIR/Scripts/audit-ios-config.py" \
            config.h config_components.h "$SOURCE_DIR/configure"
        # FFmpeg exposes FFMPEG_CONFIGURATION from config.h at runtime. Replace
        # installation-specific Xcode paths before compiling so equivalent
        # Xcode installations produce identical libraries and disclosures.
        "$ROOT_DIR/Scripts/canonicalize-build-paths.py" \
            config.h config.h \
            --replace "$SDK_PATH" /SDKROOT \
            --replace "$CC_PATH" /TOOLCHAIN/clang \
            --replace "$AR_PATH" /TOOLCHAIN/ar \
            --replace "$RANLIB_PATH" /TOOLCHAIN/ranlib \
            --replace "$STRIP_PATH" /TOOLCHAIN/strip
        make -j"$BUILD_JOBS"
        make install DESTDIR="$INSTALL_ROOT"
    )

    mv "$INSTALL_ROOT$INSTALL_PREFIX" "$INSTALL_DIR"
    rm -rf "$INSTALL_DIR/lib/pkgconfig"
    BACKEND_OBJECT="$BUILD_DIR/PocketRootFFmpegBackend.o"
    TARGET_SUFFIX=""
    if [[ "$SDK" == "iphonesimulator" ]]; then
        TARGET_SUFFIX="-simulator"
    fi
    "$CC_PATH" \
        -target "arm64-apple-ios${DEPLOYMENT_TARGET}${TARGET_SUFFIX}" \
        -isysroot "$SDK_PATH" \
        -std=c11 -Os -fPIC -fvisibility=hidden -Wall -Wextra -Werror \
        -ffile-prefix-map="$ROOT_DIR=/PocketRootFFmpeg" \
        -fdebug-prefix-map="$ROOT_DIR=/PocketRootFFmpeg" \
        -I "$INSTALL_DIR/include" \
        -I "$ROOT_DIR/Sources/CPocketRootFFmpegBackend/include" \
        -c "$ROOT_DIR/Sources/CPocketRootFFmpegBackend/PocketRootFFmpegBackend.c" \
        -o "$BACKEND_OBJECT"
    "$AR_PATH" rcs \
        "$INSTALL_DIR/lib/libPocketRootFFmpegBackend.a" "$BACKEND_OBJECT"
    cp "$ROOT_DIR/Sources/CPocketRootFFmpegBackend/include/PocketRootFFmpegBackend.h" \
        "$ROOT_DIR/Sources/CPocketRootFFmpegBackend/include/module.modulemap" \
        "$INSTALL_DIR/include/"
    "$ROOT_DIR/Scripts/canonicalize-build-paths.py" \
        "$ARGUMENTS_FILE" \
        "$STAGING_DIR/metadata/$SDK-configure-arguments.txt" \
        --replace "$SDK_PATH" /SDKROOT \
        --replace "$CC_PATH" /TOOLCHAIN/clang \
        --replace "$AR_PATH" /TOOLCHAIN/ar \
        --replace "$RANLIB_PATH" /TOOLCHAIN/ranlib \
        --replace "$STRIP_PATH" /TOOLCHAIN/strip
    "$ROOT_DIR/Scripts/render-ios-config.py" \
        --sdk "$SDK" \
        --sdk-path /SDKROOT \
        --prefix "$INSTALL_PREFIX" \
        --cc /TOOLCHAIN/clang \
        --ar /TOOLCHAIN/ar \
        --ranlib /TOOLCHAIN/ranlib \
        --strip /TOOLCHAIN/strip \
        > "$STAGING_DIR/metadata/$SDK-configure-arguments.normalized.txt"
    cp "$BUILD_DIR/config.h" "$STAGING_DIR/metadata/$SDK-config.h"
    cp "$BUILD_DIR/config_components.h" \
        "$STAGING_DIR/metadata/$SDK-config_components.h"
done

xcrun xcodebuild -version > "$STAGING_DIR/metadata/xcode-version.txt"
for SDK in iphoneos iphonesimulator; do
    printf '%s: %s\n' "$SDK" "$(xcrun --sdk "$SDK" --show-sdk-build-version)"
done > "$STAGING_DIR/metadata/sdk-build-versions.txt"
cp "$ROOT_DIR/Manifests/ffmpeg-source.json" "$STAGING_DIR/metadata/"
cp "$ROOT_DIR/Manifests/ios-lgpl-profile.json" "$STAGING_DIR/metadata/"
gzip -n -9 < "$SOURCE_ARCHIVE" > "$STAGING_DIR/source/ffmpeg-source.tar.gz"
cp "$SOURCE_DIR/LICENSE.md" "$STAGING_DIR/source/FFmpeg-LICENSE.md"
cp "$SOURCE_DIR/COPYING.LGPLv2.1" "$STAGING_DIR/source/"
cp "$SOURCE_DIR/COPYING.LGPLv3" "$STAGING_DIR/source/"
cp "$ROOT_DIR/Patches/ffmpeg-limit-packet-allocation.patch" \
    "$STAGING_DIR/source/changes.diff"
mkdir -p "$STAGING_DIR/source/pocketroot-backend/include"
cp "$ROOT_DIR/LICENSE" "$STAGING_DIR/source/pocketroot-backend/LICENSE"
cp "$ROOT_DIR/Sources/CPocketRootFFmpegBackend/PocketRootFFmpegBackend.c" \
    "$STAGING_DIR/source/pocketroot-backend/"
cp "$ROOT_DIR/Sources/CPocketRootFFmpegBackend/include/PocketRootFFmpegBackend.h" \
    "$STAGING_DIR/source/pocketroot-backend/include/"
cp "$ROOT_DIR/Sources/CPocketRootFFmpegBackend/include/module.modulemap" \
    "$STAGING_DIR/source/pocketroot-backend/include/"

mv "$STAGING_DIR" "$OUTPUT_DIR"
echo "Built reviewed FFmpeg iOS slices: $OUTPUT_DIR"
