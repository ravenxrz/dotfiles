# Scripts (v1)

Implemented:

```text
plan.py      # parse tasks.md, enforce 3-5/no-cross-Task, write plan.json/batch.json
state.py     # read/write plan/batch/event state; Protobuf Struct JSON + atomic writes
spawn.py     # L1 tab, child panes in the same tab, plan check, pane reap
verify.py    # required tests, extra checks, review convergence, PASS/BLOCKED
run_agent.sh # traex runner: reviewer=read-only/no-memory; others=memory enabled
herdr_spawn.sh      # new pane in the same tab
herdr_tab_spawn.sh  # new tab + L1 root pane
tests/       # unit tests for plan/state/verify
```

## plan.py

```bash
python3 scripts/plan.py \
  --change <change> \
  --tasks-file <main_root>/openspec/changes/<change>/tasks.md \
  --config .orchestration/config.yaml \
  --state-dir .orchestration \
  --tasks 2.1-3.5
```

Add `--dry-run` to print the plan without writing.

## spawn.py

```bash
# L1 in a dedicated tab
python3 scripts/spawn.py l1 \
  --workspace wC \
  --cwd /path/to/repo \
  --prompt /tmp/l1.md \
  --output /tmp/l1.out \
  --title "<change> · L1" \
  --label "<change> · L1"

# Child in the same tab
python3 scripts/spawn.py child \
  --source-pane wC:pXX \
  --cwd /path/to/repo \
  --prompt /tmp/l2.md \
  --output /tmp/l2.out \
  --title "L2 · b1 · <goal>" \
  --expected-tab wC:tYY

# Close an exited pane
python3 scripts/spawn.py reap --pane wC:pXX

# Validate one-change/no-cross-Task plus repository, OpenSpec, and AGENTS.md boundaries
python3 scripts/spawn.py check-plan \
  --plan .orchestration/<change>/plan.json \
  --config .orchestration/config.yaml
```

## verify.py

```bash
python3 scripts/verify.py \
  --config .orchestration/config.yaml \
  --batch .orchestration/<change>/batches/b1/batch.json \
  --state-dir .orchestration/<change>
```

Exit code 0 = PASS; 2 = BLOCKED.

## Rules

- `spawn.py` refuses pane reuse and cross-tab child panes.
- `verify.py` returns BLOCKED when a required test is missing, times out, or exits non-zero.
- Only reviewers/verifiers use `--disable memories --ephemeral`; other roles keep memory.
- No script commits, pushes, merges, rebases, stashes, or resets.
