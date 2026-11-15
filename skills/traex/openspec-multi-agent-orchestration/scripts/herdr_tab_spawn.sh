#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)

workspace=$1
cwd=$2
prompt=$3
output=$4
sandbox=${5:-workspace-write}
pane_title=${6:-}
tab_label=${7:-}

mkdir -p "$(dirname "$output")"
json=$(herdr tab create --workspace "$workspace" --cwd "$cwd" --label "$tab_label" --no-focus)
tab=$(printf '%s' "$json" | python3 -c 'import json,sys; print(json.load(sys.stdin)["result"]["tab"]["tab_id"])')
pane=$(printf '%s' "$json" | python3 -c 'import json,sys; print(json.load(sys.stdin)["result"]["root_pane"]["pane_id"])')

if [ -n "$pane_title" ]; then
  herdr pane rename "$pane" "$pane_title" >/dev/null
fi

herdr pane run "$pane" "$SCRIPT_DIR/run_agent.sh" "$cwd" "$prompt" "$output" "$sandbox"
printf '%s %s\n' "$tab" "$pane"
