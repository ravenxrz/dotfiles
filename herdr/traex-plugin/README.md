# Herdr integration for TraeX

This local TraeX plugin reports lifecycle events to the owning Herdr pane.

## Why the pane is resolved per session

TraeX 0.215 normally uses a shared app-server daemon. The daemon keeps the
`HERDR_*` environment from the pane where it was first started, while hooks run
in the daemon. Trusting `HERDR_PANE_ID` therefore reports state to a pane that
may no longer exist, or to another session's pane.

The hook resolves the pane from the hook payload instead:

1. `session_id` -> latest `thread_name` in `~/.trae/cli/session_index.jsonl`.
2. Match `thread_name` against the pane's `terminal_title_stripped` (tolerating
   Herdr's title truncation).
3. Match the payload `cwd` against the pane's `cwd` / `foreground_cwd`.
4. If the title is not available yet, fall back to a unique pane in the same
   cwd whose foreground process is `traex`.
5. Only use the inherited `HERDR_PANE_ID` as a last resort when it still points
   at a live pane.

If no pane can be resolved unambiguously, the hook does nothing rather than
misreporting to another agent's pane.

The dotfiles shell wrapper in `shell/functions.sh` also reports `idle` to the
current pane before the interactive TUI starts and releases the pane after it
exits. That makes a brand-new pane recognizable before TraeX emits its first
hook; the resolver above remains the source of truth for turn-level state and
for sessions launched without the wrapper.

## State mapping

- session start and turn stop: `idle`
- prompt submission and tool activity: `working`
- permission request: `blocked`
- session end: release the pane's agent identity

TraeX does not emit `Stop` when a turn is interrupted. A detached watcher uses
Herdr's raw and spinner-stripped terminal titles to restore `idle` after an
interrupted turn. It never overrides `blocked` and exits after the turn settles.

The hook is a no-op outside Herdr and never blocks a TraeX turn when reporting
fails.

## Debugging

Resolve the pane for a payload without reporting any state:

```sh
printf '%s\n' '{"session_id":"<session-id>","cwd":"/path/to/project","hook_event_name":"UserPromptSubmit"}' \
  | python3 scripts/herdr_agent_state.py --resolve-only
```

Run the unit tests with:

```sh
python3 -B -m unittest discover -s tests -v
```

## Install or refresh

```sh
traecli plugin install --yes /data00/home/zhangxingrui/.config/dotfiles/herdr/traex-plugin
```
