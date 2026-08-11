#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/pocketroot-ffmpeg-verify.XXXXXX")"
cleanup() {
    rm -rf "$WORK_ROOT"
}
trap cleanup EXIT

"$ROOT_DIR/Scripts/fetch-source.sh" "$WORK_ROOT/source"
echo "FFmpeg source pin verification passed."
