#!/usr/bin/env bash
# Run the existing read-only host inventory through preconfigured SSH aliases.
set -euo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
failed=0

for host in aadhi-vps{1..5}; do
    printf '\n=== %s ===\n' "$host"
    if ! ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=10 "$host" 'bash -s' < "$script_dir/preflight.sh"; then
        printf 'Preflight failed for %s.\n' "$host" >&2
        failed=1
    fi
done

exit "$failed"
