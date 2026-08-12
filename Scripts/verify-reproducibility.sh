#!/usr/bin/env bash
set -euo pipefail

[[ "$#" -eq 2 && -d "$1" && -d "$2" ]] || {
    echo "Usage: $0 /first/delivery /second/delivery" >&2
    exit 2
}

for delivery in "$1" "$2"; do
    [[ -f "$delivery/Compliance/SHA256SUMS" ]] || {
        echo "Missing checksum evidence: $delivery" >&2
        exit 2
    }
done

diff -u "$1/Compliance/SHA256SUMS" "$2/Compliance/SHA256SUMS"
echo "Delivery contents are reproducible."
