# Troubleshooting

## Agent pane exits without `.done`

- Treat as `LOST`.
- Read whatever `.out`/`.exit` exists.
- Close the pane.
- Recover from the latest `HANDOFF.md` or restart the batch.

## Required test cannot run

- Save the exact command, exit code, and error output.
- Mark the batch `BLOCKED`.
- Do not check the task.
- Do not write "environment limitation" as a residual risk instead of `BLOCKED`.

## Worker context exhausted

- Worker writes `HANDOFF.md`, records `ROTATION_EVENT`, starts gen-N+1 in a new pane, then exits.
- New Worker re-runs baseline tests; does not trust handoff blindly.
- Max 5 generations per batch; then `ROTATION_EXHAUSTED`.

## Review does not converge

- Max 5 review-fix rounds per task.
- Round 5 still open => `REVIEW_ROUNDS_EXHAUSTED`.
- L2 decides: new Worker, split task, or user decision. No round 6.

## Wrong repo

- Stop changes in the wrong repo.
- Move task-owned diff to the authoritative repo.
- Remove only task-owned changes from the wrong repo.
- Preserve unrelated dirty files.
- Re-run required tests in the correct repo.

## Worktree `AGENTS.md` is a copy or points elsewhere

- Stop dispatch; this is a governance failure, not a warning.
- Do not edit the worktree copy and do not merge it.
- Replace the worktree file with a symlink resolving exactly to `<main_root>/AGENTS.md` (for example `ln -sfn <main_root>/AGENTS.md <worktree>/AGENTS.md`).
- Re-run `verify.py`; a missing, local, or wrong-target `AGENTS.md` is `BLOCKED`.
- Agents must read the main copy, never the worktree path as an independent source.

## b2 report says no commit but HEAD changed

- Treat the report as stale.
- Verify actual HEAD, commit contents, and test evidence.
- Record a process deviation.
- Do not claim "no commit" without `git rev-parse HEAD` evidence.
