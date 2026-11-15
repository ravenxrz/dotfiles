# File contracts

## Agent result files

Every agent writes:

```text
<output>.tmp      # final report, written first
<output>          # atomic rename target
<output>.exit     # process exit code
<output>.done     # completion marker
```

Parents wait for `.done`, then read `.out` and `.exit`. Never use terminal output for acceptance.

## Instruction and OpenSpec boundary files

- `<main_root>/AGENTS.md` is the only instruction source. Worktree `AGENTS.md` must be a symlink to it and is never an agent output.
- `<main_root>/openspec/changes/<change>/tasks.md` is the only task/checkbox file. Worktrees must not contain `openspec/`.
- L1 is the only writer of `tasks.md`; every other role treats it as read-only.

## `plan.json`

```json
{
  "change": "<one change only>",
  "state_dir": ".orchestration",
  "batches": [
    {
      "batch_id": "b1",
      "tasks": ["2.1", "2.2"],
      "repository": {
        "path": "/abs/repo",
        "branch": "<branch>",
        "allowed_paths": ["src/", "test/"],
        "forbidden_paths": [".gitignore", "vendor/", "third_party/"]
      },
      "required_tests": [{"command": "...", "env": {}, "timeout_s": 600}]
    }
  ],
  "parallel": {"allowed": false, "independence_evidence": []}
}
```

## `batch.json`

```json
{
  "batch_id": "b1",
  "change": "<change>",
  "tasks": ["2.1", "2.2"],
  "repository": {"path": "/abs/repo", "branch": "<branch>"},
  "state": "PLANNED",
  "human_gates": [],
  "max_review_rounds": 5,
  "max_worker_generations": 5
}
```

## `WORKER_REPORT.md`

- task ID -> summary -> files -> commands/results -> review -> residual risks
- `WORKER_RESULT: PASS|BLOCKED`

## `BATCH_REPORT.json`

```json
{
  "batch_id": "b1",
  "status": "PASS",
  "tasks": [{"task_id": "2.1", "commit": "<sha-or-none>", "evidence": ["cmd-001"]}],
  "review": {"rounds": 2, "open_actionable": 0},
  "verification": {"required_tests": "pass", "boundary": "ok"},
  "head": "<actual-head>",
  "no_commit": true
}
```

Only `PASS` or `BLOCKED`. `PASS_WITH_FINDINGS` is invalid.
