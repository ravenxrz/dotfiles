# Governance

These rules override "finish quickly" and "reuse existing work".

## I15 — Repo ownership before dispatch

L1 fixes each task's authoritative repo, branch/worktree, allowed paths, and forbidden paths in `plan.json`; L2 repeats it in `batch.json`. A Worker may not change the target repo. Similar directory names are not evidence of ownership.

## I16 — Findings close inside L2

Reviewer findings flow only inside L2/Worker. L2 must complete remediation + fresh rereview. L1 never receives an open finding.

## I17 — No `PASS_WITH_FINDINGS`

L2 reports only:

- `PASS`: zero untreated actionable findings, fresh rereview clean, required tests run;
- `BLOCKED`: an explicit blocker with evidence.

## I18 — Required test not run = BLOCKED

"No execution", "environment probably unsupported", and "probably DBStore-only" are not passes. Save the real command, exit code, and failure output. If a required test cannot run, the batch is `BLOCKED` and the task stays unchecked.

## I19 — Checkbox is an acceptance result

Only after L2 clean `PASS` + L1 evidence check + main-root strict validation may L1 check a task. Wrong repo, open finding, missing required test, or incomplete evidence => keep or restore unchecked.

## I20 — Wrong repo must migrate and clean up

L2 moves the task-owned diff to the correct repo and removes only task-owned changes from the wrong repo. Never overwrite unrelated dirty files in either repo.

## I21 — Independent batches may run in parallel

Default is serial. Parallel L2s are allowed only when L1 records independence evidence in `plan.json`: different worktree/repo, no shared files, no interface dependency, no shared build/test resource. Same worktree stays serial.

## I22 — Agents interact only through persistent files

Progress, review, acceptance, handoff, and failure evidence go to files. Herdr terminal output is for human observation only; never use `herdr pane read` content for PASS/BLOCKED.

## I23 — Reclaim panes after exit

When an agent process exits, its parent must close the Herdr pane. Normal exit: read `.done`/`.out`/`.exit`, then `herdr pane close`. Abnormal exit without `.done`: mark `LOST`, keep evidence, close the pane, and recover.

## I24 — Non-L1 agents need a new pane

All L2, Worker, Reviewer, Remediation, and Verifier agents must run in a newly created Herdr pane. No inline subagents, no pane reuse, no serial role switching in one pane.

## I25 — One L1, one OpenSpec change

`plan.json` has exactly one `change`. L1 must not dispatch tasks from other changes or mix multiple changes into one batch plan. Multiple changes use multiple L1s or an L0.

## I26 — One L1, one Herdr tab

Each L1 and all of its children live in one dedicated Herdr tab. Different L1s use different tabs. The tab is the change isolation boundary.

## I27 — Main workspace OpenSpec and `AGENTS.md` are the single source of truth

- The main workspace's `openspec/` is authoritative.
- A worktree must not keep a local `openspec/` directory and must not modify the main workspace's `openspec/`.
- All OpenSpec reads, task parsing, checkbox updates, and `openspec validate` run against the main root, through the configured wrapper (for example `tools/openspec-main.sh`).
- `tasks.md` used for planning is the main-root file, never a worktree copy.
- `AGENTS.md` is also main-root authoritative. A worktree `AGENTS.md` must be a symlink resolving exactly to `<main_root>/AGENTS.md`. A missing file, a local copy, or a symlink to any other target is a hard failure.
- All agents read instructions from `<main_root>/AGENTS.md`; they must not create, copy, edit, or replace a worktree-local `AGENTS.md`.
- Before merge, record the main `openspec` tree; after merge, `git diff <before> -- openspec` must be empty. Resolve conflicts with the main version (`git merge -X ours` or `git checkout --ours`).
