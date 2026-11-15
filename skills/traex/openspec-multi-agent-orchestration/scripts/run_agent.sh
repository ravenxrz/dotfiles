#!/usr/bin/env bash
set -euo pipefail

cwd=$1
prompt=$2
output=$3
sandbox=${4:-workspace-write}

mkdir -p "$(dirname "$output")"
tmp="${output}.tmp"
rm -f "$tmp" "${output}.done" "${output}.exit"

cd "$cwd"
set +e
if [ "$sandbox" = "read-only" ]; then
  # Reviewer/Verifier only: fresh context, no memory.
  traex --disable memories exec --ephemeral --sandbox read-only \
    -C "$cwd" --json -o "$tmp" - < "$prompt"
else
  # L1/L2/Worker/Remediation: keep memory.
  traex exec --sandbox "$sandbox" \
    -C "$cwd" --json -o "$tmp" - < "$prompt"
fi
status=$?
set -e

if [ -f "$tmp" ]; then
  mv "$tmp" "$output"
fi
printf '%s\n' "$status" > "${output}.exit"
touch "${output}.done"
exit "$status"
