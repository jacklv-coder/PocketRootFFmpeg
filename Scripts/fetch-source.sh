#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MANIFEST_PATH="$ROOT_DIR/Manifests/ffmpeg-source.json"

usage() {
    echo "Usage: $0 /absolute/new/source-directory [absolute/new/source-archive.tar]" >&2
}

sha256_file() {
    if command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | awk '{print $1}'
    else
        sha256sum "$1" | awk '{print $1}'
    fi
}

require_command() {
    command -v "$1" >/dev/null 2>&1 || {
        echo "Required command is unavailable: $1" >&2
        exit 2
    }
}

[[ "$#" -ge 1 && "$#" -le 2 ]] || { usage; exit 2; }
DESTINATION="$1"
[[ "$DESTINATION" == /* && "$DESTINATION" != "/" ]] || {
    echo "Destination must be a specific absolute path." >&2
    exit 2
}
[[ ! -e "$DESTINATION" ]] || {
    echo "Destination already exists: $DESTINATION" >&2
    exit 2
}
ARCHIVE_DESTINATION="${2:-}"
if [[ -n "$ARCHIVE_DESTINATION" ]]; then
    [[ "$ARCHIVE_DESTINATION" == /* && "$ARCHIVE_DESTINATION" != "/" ]] || {
        echo "Source archive must be a specific absolute path." >&2
        exit 2
    }
    [[ ! -e "$ARCHIVE_DESTINATION" ]] || {
        echo "Source archive already exists: $ARCHIVE_DESTINATION" >&2
        exit 2
    }
    [[ -d "$(dirname "$ARCHIVE_DESTINATION")" ]] || {
        echo "Source archive parent directory does not exist." >&2
        exit 2
    }
fi

require_command awk
require_command git
require_command gpg
require_command gpgv
require_command python3
require_command tar

PIN_VALUES=()
while IFS= read -r value; do
    PIN_VALUES+=("$value")
done < <(python3 - "$MANIFEST_PATH" <<'PY'
import json
import re
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    manifest = json.load(handle)

upstream = manifest["upstream"]
signature = manifest["signature"]
values = [
    upstream["repository"],
    upstream["fallbackRepository"],
    upstream["version"],
    upstream["tag"],
    upstream["tagObjectSHA1"],
    upstream["commitSHA1"],
    upstream["treeSHA1"],
    upstream["tagPayloadSHA256"],
    upstream["sourceArchiveSHA256"],
    signature["fingerprint"],
    signature["keyFile"],
    signature["keyFileSHA256"],
]

if upstream["repository"] != "https://git.ffmpeg.org/ffmpeg.git":
    raise SystemExit("FFmpeg source repository must be the canonical HTTPS remote.")
if upstream["fallbackRepository"] != "https://github.com/FFmpeg/FFmpeg.git":
    raise SystemExit("FFmpeg fallback must be the reviewed official GitHub mirror.")
if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", upstream["version"]):
    raise SystemExit("FFmpeg version is invalid.")
if not re.fullmatch(r"n[0-9]+(?:\.[0-9]+)+", upstream["tag"]):
    raise SystemExit("FFmpeg tag is invalid.")
for name in ("tagObjectSHA1", "commitSHA1", "treeSHA1"):
    if not re.fullmatch(r"[0-9a-f]{40}", upstream[name]):
        raise SystemExit(f"{name} must be a lowercase SHA-1.")
for name in ("tagPayloadSHA256", "sourceArchiveSHA256"):
    if not re.fullmatch(r"[0-9a-f]{64}", upstream[name]):
        raise SystemExit(f"{name} must be a lowercase SHA-256.")
if not re.fullmatch(r"[0-9A-F]{40}", signature["fingerprint"]):
    raise SystemExit("Signing fingerprint must be an uppercase fingerprint.")
if signature["keyFile"] != "Keys/ffmpeg-tag-signing-key-DD1EC9E8.asc":
    raise SystemExit("Signing key path is not the reviewed repository path.")
if not re.fullmatch(r"[0-9a-f]{64}", signature["keyFileSHA256"]):
    raise SystemExit("Signing key checksum must be a lowercase SHA-256.")
if any("\n" in value or "\r" in value for value in values):
    raise SystemExit("Manifest pin values must be single-line strings.")

print(*values, sep="\n")
PY
)
[[ "${#PIN_VALUES[@]}" -eq 12 ]] || {
    echo "FFmpeg source manifest did not provide the complete pin." >&2
    exit 1
}

REPOSITORY="${PIN_VALUES[0]}"
FALLBACK_REPOSITORY="${PIN_VALUES[1]}"
VERSION="${PIN_VALUES[2]}"
TAG="${PIN_VALUES[3]}"
TAG_OBJECT="${PIN_VALUES[4]}"
COMMIT="${PIN_VALUES[5]}"
TREE="${PIN_VALUES[6]}"
TAG_PAYLOAD_SHA256="${PIN_VALUES[7]}"
SOURCE_ARCHIVE_SHA256="${PIN_VALUES[8]}"
SIGNING_FINGERPRINT="${PIN_VALUES[9]}"
KEY_PATH="$ROOT_DIR/${PIN_VALUES[10]}"
KEY_SHA256="${PIN_VALUES[11]}"

[[ "$(sha256_file "$KEY_PATH")" == "$KEY_SHA256" ]] || {
    echo "Vendored FFmpeg signing key checksum does not match the manifest." >&2
    exit 1
}

WORK_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/pocketroot-ffmpeg-source.XXXXXX")"
cleanup() {
    rm -rf "$WORK_ROOT"
}
trap cleanup EXIT

SOURCE_REPOSITORY="$WORK_ROOT/repository"
GNUPGHOME="$WORK_ROOT/gnupg"
GPGV_KEYRING="$WORK_ROOT/ffmpeg-signing-key.gpg"
ARCHIVE="$WORK_ROOT/ffmpeg-$VERSION.tar"
mkdir -m 700 "$GNUPGHOME"

git -C "$WORK_ROOT" init -q repository
git -C "$SOURCE_REPOSITORY" remote add origin "$REPOSITORY"
FETCH_SUCCEEDED=false
for attempt in 1 2 3; do
    for candidate in "$REPOSITORY" "$FALLBACK_REPOSITORY"; do
        git -C "$SOURCE_REPOSITORY" remote set-url origin "$candidate"
        if GIT_TERMINAL_PROMPT=0 git \
            -c http.version=HTTP/1.1 \
            -c http.lowSpeedLimit=1024 \
            -c http.lowSpeedTime=60 \
            -C "$SOURCE_REPOSITORY" fetch --depth=1 origin \
            "refs/tags/$TAG:refs/tags/$TAG"; then
            FETCH_SUCCEEDED=true
            break 2
        fi
        echo "FFmpeg source fetch failed from $candidate (round $attempt/3)." >&2
    done

    if [[ "$attempt" -lt 3 ]]; then
        echo "All reviewed FFmpeg remotes failed; retrying." >&2
        sleep "$((attempt * 2))"
    fi
done
[[ "$FETCH_SUCCEEDED" == true ]] || {
    echo "FFmpeg source fetch failed after 3 attempts." >&2
    exit 1
}

[[ "$(git -C "$SOURCE_REPOSITORY" rev-parse "$TAG")" == "$TAG_OBJECT" ]] || {
    echo "FFmpeg tag object does not match the reviewed pin." >&2
    exit 1
}
[[ "$(git -C "$SOURCE_REPOSITORY" rev-parse "$TAG^{}")" == "$COMMIT" ]] || {
    echo "FFmpeg tag commit does not match the reviewed pin." >&2
    exit 1
}
[[ "$(git -C "$SOURCE_REPOSITORY" rev-parse "$TAG^{}^{tree}")" == "$TREE" ]] || {
    echo "FFmpeg source tree does not match the reviewed pin." >&2
    exit 1
}

git -C "$SOURCE_REPOSITORY" cat-file tag "$TAG" > "$WORK_ROOT/tag-payload"
[[ "$(sha256_file "$WORK_ROOT/tag-payload")" == "$TAG_PAYLOAD_SHA256" ]] || {
    echo "FFmpeg signed tag payload checksum does not match the reviewed pin." >&2
    exit 1
}

ACTUAL_FINGERPRINT="$(
    GNUPGHOME="$GNUPGHOME" gpg --batch --no-autostart --with-colons \
        --show-keys "$KEY_PATH" | awk -F: '$1 == "fpr" { print $10; exit }'
)"
[[ "$ACTUAL_FINGERPRINT" == "$SIGNING_FINGERPRINT" ]] || {
    echo "FFmpeg signing key fingerprint does not match the reviewed pin." >&2
    exit 1
}
GNUPGHOME="$GNUPGHOME" gpg --batch --no-autostart --yes --dearmor \
    --output "$GPGV_KEYRING" "$KEY_PATH"
POCKETROOT_GPGV_KEYRING="$GPGV_KEYRING" git \
    -c gpg.program="$ROOT_DIR/Scripts/git-gpgv-wrapper.sh" \
    -C "$SOURCE_REPOSITORY" verify-tag "$TAG"

git -C "$SOURCE_REPOSITORY" archive \
    --format=tar \
    --prefix="ffmpeg-$VERSION/" \
    "$COMMIT" > "$ARCHIVE"
[[ "$(sha256_file "$ARCHIVE")" == "$SOURCE_ARCHIVE_SHA256" ]] || {
    echo "Deterministic FFmpeg source archive checksum does not match." >&2
    exit 1
}

mkdir "$DESTINATION"
tar -xf "$ARCHIVE" -C "$DESTINATION" --strip-components=1
[[ -f "$DESTINATION/LICENSE.md" && -f "$DESTINATION/COPYING.LGPLv2.1" ]] || {
    echo "Verified source extraction is missing upstream license files." >&2
    exit 1
}
if [[ -n "$ARCHIVE_DESTINATION" ]]; then
    cp "$ARCHIVE" "$ARCHIVE_DESTINATION"
fi

echo "Verified FFmpeg $VERSION source: $DESTINATION"
