---
name: openspec-multi-agent-orchestration
description: Run an OpenSpec change through a hierarchical L1/L2/Worker/Reviewer flow in isolated Herdr tabs and panes, with file-backed state, mandatory finding closure, required-test gates, and checkbox updates only after clean PASS.
---

# OpenSpec Multi-Agent Orchestration

## When to use

Use this skill when:

- a repo has one or more OpenSpec changes with `tasks.md`;
- the work should be split into 3-5 subtask batches without crossing a top-level Task;
- L1/L2/Worker/Reviewer roles need isolated Herdr tabs/panes;
- findings must close inside L2 before L1 accepts a batch;
- required tests and evidence must gate checkbox updates.

Do not use it for a single small edit that one agent can finish directly.

## Hard constraints

1. **One L1 = one OpenSpec change.** `plan.json` has exactly one `change`.
2. **One L1 = one Herdr tab.** All of that L1's children stay in the same tab.
3. **Every non-L1 agent gets a new Herdr pane.** L2/Worker/Reviewer/Remediation/Verifier must not run inline or reuse a pane.
4. **Agents interact only through persistent files.** Herdr terminal output is for humans only.
5. **L2 owns the full finding loop.** Reviewer -> remediation -> fresh reviewer -> L2 verification. `PASS_WITH_FINDINGS` is forbidden.
6. **Required tests must actually run.** Missing/unrun required test => `BLOCKED`; checkbox stays unchecked.
7. **Checkbox is an acceptance result.** Only L2 clean `PASS` + L1 evidence check + strict validation may check a task.
8. **Repo ownership is explicit.** Every task names its authoritative repo/worktree, branch, allowed paths, forbidden paths.
9. **Wrong-repo changes must migrate.** Move task-owned diff to the correct repo; remove only task-owned changes from the wrong repo; preserve unrelated dirty files.
10. **No commit/push/merge/rebase/stash/reset by default.** The user reviews and commits.
11. **Only reviewers use memory-isolation flags.** Reviewer/Verifier run with `--disable memories --ephemeral` and `--sandbox read-only`; L1/L2/Worker/Remediation keep memory enabled and do not use `--ephemeral`.
12. **Main workspace OpenSpec and `AGENTS.md` are the single source of truth.** Worktrees must not keep or modify a local `openspec/`; all OpenSpec reads, task parsing, checkbox updates, and `openspec validate` run against the main root via the configured wrapper. `tasks.md` is always the main-root file. The worktree `AGENTS.md` must be a symlink resolving exactly to `<main_root>/AGENTS.md`; agents read instructions from the main copy only. A missing file, local copy, or symlink to another target is a hard failure.

## State layout

```text
<repo>/.orchestration/<change>/
  plan.json
  events.jsonl
  batches/<batch-id>/
    batch.json
    HUMAN_GATE_REQUEST.json
    HUMAN_GATE_DECISION.json
    worker/gen-<N>/status.json
    worker/gen-<N>/WORKER_REPORT.md
    worker/gen-<N>/HANDOFF.md
    reviews/<round>/review-<lens>.json
    evidence/commands/<cmd-id>/
    BATCH_REPORT.json
    TASK_STATUS_REQUEST.json
```

## Quick start

1. Copy `templates/config.yaml` to `.orchestration/config.yaml` and fill in `openspec.main_root`, the change, repositories, and required tests. Ensure every worktree `AGENTS.md` is a symlink resolving exactly to `<main_root>/AGENTS.md`.
2. Generate the plan:
   ```bash
   python3 scripts/plan.py \
     --change <change> \
     --tasks-file <main_root>/openspec/changes/<change>/tasks.md \
     --config .orchestration/config.yaml \
     --state-dir .orchestration/<change> \
     --tasks 2.1-3.5
   ```
3. Validate the plan and its repository/OpenSpec/`AGENTS.md` boundaries:
   ```bash
   python3 scripts/spawn.py check-plan \
     --plan .orchestration/<change>/plan.json \
     --config .orchestration/config.yaml
   ```
4. Start L1 in its own Herdr tab:
   ```bash
   python3 scripts/spawn.py l1 \
     --workspace <workspace> \
     --cwd <repo> \
     --prompt /tmp/l1.md \
     --output /tmp/l1.out \
     --title "<change> · L1" \
     --label "<change> · L1"
   ```
5. L1 dispatches one L2 per batch. L2 creates Worker/Reviewer/Remediation panes in the same tab:
   ```bash
   python3 scripts/spawn.py child \
     --source-pane <l1-pane> \
     --cwd <repo> \
     --prompt /tmp/l2.md \
     --output /tmp/l2.out \
     --title "L2 · b1 · <goal>" \
     --expected-tab <l1-tab>
   ```
6. L2 reports only `PASS` or `BLOCKED`; L1 checks evidence, updates `tasks.md`, and runs OpenSpec strict validation.
7. Run batch verification:
   ```bash
   python3 scripts/verify.py \
     --config .orchestration/config.yaml \
     --batch .orchestration/<change>/batches/b1/batch.json \
     --state-dir .orchestration/<change>
   ```
8. Reap exited panes:
   ```bash
   python3 scripts/spawn.py reap --pane <pane>
   ```

## References

- `references/governance.md` — non-negotiable rules
- `references/roles.md` — L1/L2/Worker/Reviewer responsibilities
- `references/file-contracts.md` — file formats and `.done`/`.exit` protocol
- `references/herdr.md` — tab/pane creation, naming, cleanup
- `references/openspec-boundary.md` — main-root OpenSpec SSOT and worktree rules
- `references/troubleshooting.md` — recovery and common failures
- `templates/` — config, plan, batch, reports
