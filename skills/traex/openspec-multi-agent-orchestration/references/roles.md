# Roles

| Role | Count | Responsibilities | Must not |
|---|---|---|---|
| L1 Change Controller | 1 per change | Parse tasks, fix repo ownership, build batches, dispatch L2, verify clean PASS/BLOCKED, update checkboxes, run change-level validation | Edit code, accept open findings, accept `PASS_WITH_FINDINGS`, push/merge without user approval |
| L2 Batch Controller | 1 per batch | Verify repo ownership, dispatch Worker, own the review/remediation/rereview loop, independently verify, report PASS/BLOCKED | Edit code, write OpenSpec directly, pass raw findings to L1, treat missing required test as residual risk |
| Worker | 1 active per L2 | Implement, test, derive reviewers, fix, run regression, self-check context, write handoff, spawn successor if needed | Cross task boundary, touch `openspec/`/`AGENTS.md`/`third_party/`, push, contact L1 or user |
| Reviewer C | 1 when needed | Correctness, contracts, state machine, lifecycle/ownership, concurrency, error paths; veto power | Edit code, send external notifications, review test-only code |
| Reviewer S | 1 when needed | Redundant state/branches/params, duplicate logic, interface convergence, over-design; mandatory simplification check | Disguise behavior change as simplification |
| Reviewer P | 1 when needed | Copies, allocations, hot paths, async scheduling, IO amplification, lock contention; must give reachability/frequency/cost bound | Report "might be slower" without evidence |
| L2 Verifier | optional | Read-only independent verification for high-risk batches; L2 keeps the decision | Edit code, replace L2's final judgment |

## Visibility

- All roles read instructions from `<main_root>/AGENTS.md`; a worktree `AGENTS.md` is only a symlink to that file, never an independent copy.
- Worker only knows L2; it must not know or contact L1/user.
- Reviewer only knows the Worker/batch packet.
- L2 is the only interface between Worker and L1.
- L1 is the only writer of `tasks.md`.

## Review loop

```text
Worker -> Reviewer -> Remediation Worker -> fresh Reviewer -> L2 verification
```

Maximum 5 rounds per task. Round 5 without convergence => `REVIEW_ROUNDS_EXHAUSTED`; L2 decides (new Worker, split task, user decision). No round 6.
