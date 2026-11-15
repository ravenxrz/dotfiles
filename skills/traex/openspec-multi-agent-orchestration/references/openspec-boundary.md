# OpenSpec and AGENTS.md boundary: main workspace is the single source of truth

## Rules

1. The main workspace's `openspec/` is authoritative.
2. A worktree must not keep a local `openspec/` directory. If it has one, remove it before work and use the main root.
3. A worktree must not modify the main workspace's `openspec/`. Workers only change code paths.
4. All OpenSpec reads, task parsing, checkbox updates, and validation use the main root:
   - `openspec.command` (for example `tools/openspec-main.sh`)
   - `openspec.main_root`
   - `openspec.tasks_file` points at `<main_root>/openspec/changes/<change>/tasks.md`
5. L1 is the only writer of `tasks.md`; L2/Worker/Reviewer never edit it.
6. `AGENTS.md` is also main-root authoritative:
   - every agent reads instructions from `<main_root>/AGENTS.md`;
   - the worktree `AGENTS.md` must be a symlink resolving exactly to `<main_root>/AGENTS.md`;
   - a missing worktree `AGENTS.md`, a local copy, or a symlink to another target is a hard failure;
   - do not edit or replace the worktree `AGENTS.md`.
7. Before merge:
   - record the main `openspec` tree hash;
   - merge with the main version winning (`git merge -X ours` or `git checkout --ours`);
   - after merge, `git diff <before> -- openspec` must be empty.
8. `verify.py` must fail with `BLOCKED` when:
   - the worktree has a local `openspec/` and `worktree_policy.no_local_openspec` is true;
   - `tasks_file` is outside `main_root`;
   - the worktree `AGENTS.md` is missing, is a local file, or does not resolve to `<main_root>/AGENTS.md` when `worktree_policy.agents_md_symlink_to_main` is true;
   - the configured OpenSpec validation fails.

## Config

```yaml
openspec:
  main_root: /abs/main-workspace
  command: tools/openspec-main.sh
  validate_args: ["validate", "{change}", "--strict"]
  tasks_file: /abs/main-workspace/openspec/changes/{change}/tasks.md
  worktree_policy:
    no_local_openspec: true
    # Worktree AGENTS.md must resolve exactly to <main_root>/AGENTS.md.
    agents_md_symlink_to_main: true
  merge_policy:
    strategy: "ours"
    verify_openspec_unchanged: true
```

## Why

OpenSpec resolves the nearest `openspec/` directory and has no `--root` flag. A worktree-local copy can silently shadow the main root, causing stale tasks or lost checkbox updates. The same shadowing risk applies to `AGENTS.md`: a copied or stale worktree file can give agents different governance rules. The main root must stay the only readable instruction and writable OpenSpec authority.
