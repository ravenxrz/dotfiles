# Herdr tab and pane rules

## Tab per L1

Create one tab per L1/change:

```bash
herdr tab create --workspace <workspace> --cwd <cwd> --label "<change> · L1" --no-focus
```

The result contains `result.tab.tab_id` and `result.root_pane.pane_id`.

## Pane per non-L1 agent

Split the L1 pane (or another pane in the same tab):

```bash
herdr pane split --pane <source_pane> --cwd <cwd> --no-focus --direction down
```

## Agent execution flags

- L1/L2/Worker/Remediation: keep memory; do **not** use `--disable memories` or `--ephemeral`.

  ```bash
  traex exec --sandbox workspace-write -C "$CWD" --json -o "$OUT" - < "$PROMPT"
  ```

- Reviewer/Verifier: use memory isolation and read-only sandbox.

  ```bash
  traex --disable memories exec --ephemeral --sandbox read-only \
    -C "$CWD" --json -o "$OUT" - < "$PROMPT"
  ```

The runner may infer reviewer mode from `--sandbox read-only`; never apply the isolation flags to L1/L2/Worker.

The new pane stays in the same tab. Never reuse a pane for another agent.

## Naming

```text
<change> · L1
L2 · <batch> · <goal>
Worker · <batch> · <goal>
Reviewer · <batch> · <lens>
Remediation · <batch> · <goal>
Fresh Reviewer · <batch> · <round>
```

## Lifecycle

- Agent exits normally: read `.done`/`.out`/`.exit`, then `herdr pane close <pane>`.
- Agent exits abnormally without `.done`: mark `LOST`, keep evidence, close pane, recover.
- Never close a working pane.
- Never leave an orphan pane.
- L1 closes the tab after the change completes or is terminated.
