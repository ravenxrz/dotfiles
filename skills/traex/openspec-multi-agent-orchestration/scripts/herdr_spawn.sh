#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)

source_pane=$1
cwd=$2
prompt=$3
output=$4
sandbox=${5:-workspace-write}
title=${6:-}

mkdir -p "$(dirname "$output")"
json=$(herdr pane split --pane "$source_pane" --cwd "$cwd" --no-focus --direction down)
pane=$(printf '%s' "$json" | python3 -c 'import json,sys; print(json.load(sys.stdin)["result"]["pane"]["pane_id"])')
if [ "$pane" = "$source_pane" ]; then
  echo "herdr-spawn: refusing to reuse source pane $source_pane" >&2
  exit 1
fi
if [ -z "$title" ]; then
  echo "herdr-spawn: WARN missing pane title; non-L1 agents must use '<role> · <task> · <goal>'" >&2
fi
if [ -n "$title" ]; then
  herdr pane rename "$pane" "$title" >/dev/null
fi
herdr pane run "$pane" "$SCRIPT_DIR/run_agent.sh" "$cwd" "$prompt" "$output" "$sandbox"
printf '%s\n' "$pane"
