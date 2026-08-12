#!/usr/bin/env bash
set -euo pipefail

[[ -n "${POCKETROOT_GPGV_KEYRING:-}" ]] || {
    echo "POCKETROOT_GPGV_KEYRING is required." >&2
    exit 2
}

arguments=()
for argument in "$@"; do
    case "$argument" in
        --keyid-format=*|--verify) ;;
        *) arguments+=("$argument") ;;
    esac
done

exec gpgv --keyring "$POCKETROOT_GPGV_KEYRING" "${arguments[@]}"
