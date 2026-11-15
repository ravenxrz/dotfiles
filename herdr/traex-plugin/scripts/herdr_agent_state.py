#!/usr/bin/env python3
"""Report TraeX hook events to the Herdr pane that owns this session.

TraeX 0.215 uses a shared app-server daemon.  The daemon keeps the
``HERDR_*`` environment from the pane where it was first started, while the
hooks run in the daemon.  Trusting ``HERDR_PANE_ID`` therefore reports state
to a pane that may no longer exist (or may belong to another session).

This script resolves the pane from the hook payload instead:

* ``session_id`` -> latest ``thread_name`` in TraeX's session index;
* pane title match against ``terminal_title_stripped``;
* cwd match against the pane's ``cwd`` / ``foreground_cwd``;
* a cwd + foreground-process fallback for early lifecycle events.

The inherited ``HERDR_PANE_ID`` is only used as a last resort when it still
points at a live pane.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


SOURCE = "traex:hooks"
AGENT = "traex"
SESSION_INDEX = Path.home() / ".trae" / "cli" / "session_index.jsonl"
MIN_TITLE_PREFIX = 8

WORKING_EVENTS = {
    "userpromptsubmit",
    "pretooluse",
    "posttooluse",
    "posttoolusefailure",
}


def normalized(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return "".join(character for character in value.lower() if character.isalnum())


def read_payload() -> dict[str, Any]:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, OSError):
        return {}
    return payload if isinstance(payload, dict) else {}


def event_state(payload: dict[str, Any]) -> tuple[str, str | None]:
    event = normalized(payload.get("hook_event_name") or payload.get("event_type"))

    if event == "sessionstart" or event == "stop":
        return "idle", None
    if event in WORKING_EVENTS:
        return "working", None
    if event == "permissionrequest":
        tool_name = payload.get("tool_name")
        message = f"TraeX requests permission for {tool_name}" if tool_name else "TraeX requests permission"
        return "blocked", message
    if event == "notification":
        notification_type = normalized(payload.get("notification_type"))
        if notification_type == "permissionprompt":
            return "blocked", str(payload.get("message") or "TraeX requests permission")
        if notification_type == "idleprompt":
            return "idle", None
    if event == "sessionend":
        return "release", None
    return "", None


def herdr_binary() -> str | None:
    if os.environ.get("HERDR_ENV") != "1":
        return None
    herdr = os.environ.get("HERDR_BIN_PATH")
    if herdr:
        return herdr
    return shutil.which("herdr")


def run_json(command: list[str], timeout: float) -> dict[str, Any] | None:
    try:
        result = subprocess.run(
            command,
            check=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    try:
        response = json.loads(result.stdout)
    except (json.JSONDecodeError, TypeError):
        return None
    return response if isinstance(response, dict) else None


def run_quietly(command: list[str]) -> None:
    try:
        subprocess.run(
            command,
            check=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=1,
        )
    except (OSError, subprocess.SubprocessError):
        # Herdr is optional; a reporting failure must never break a TraeX turn.
        pass


def list_panes(herdr: str) -> list[dict[str, Any]]:
    response = run_json([herdr, "pane", "list"], timeout=2.0)
    if not response:
        return []
    panes = response.get("result", {}).get("panes")
    if not isinstance(panes, list):
        return []
    return [pane for pane in panes if isinstance(pane, dict)]


def pane_exists(herdr: str, pane_id: str) -> bool:
    response = run_json([herdr, "pane", "get", pane_id], timeout=1.0)
    if not response:
        return False
    return bool(response.get("result", {}).get("pane"))


def pane_title(pane: dict[str, Any]) -> str:
    title = pane.get("terminal_title_stripped")
    if isinstance(title, str) and title.strip():
        return title.strip()

    label = pane.get("label")
    if isinstance(label, str):
        label = label.strip()
        prefix = "traex › "
        if label.startswith(prefix):
            label = label[len(prefix):].strip()
        return label
    return ""


def title_part(title: str) -> str:
    if " | " in title:
        return title.split(" | ", 1)[0].strip()
    return title.strip()


def title_match_score(title: str, thread_name: str) -> int:
    """Return 3 for an exact title match, 2 for a truncation match, else 0."""

    if not title or not thread_name:
        return 0

    title = title.strip()
    thread_name = thread_name.strip()
    if not title or not thread_name:
        return 0

    part = title_part(title)
    if title == thread_name or part == thread_name:
        return 3

    # Herdr truncates long terminal titles.  Accept the visible title part as
    # a prefix of the full thread name, but keep a minimum length so short
    # titles do not collide.
    visible = part.rstrip("…").rstrip(".").strip()
    if len(visible) >= MIN_TITLE_PREFIX and thread_name.startswith(visible):
        return 2

    # The thread name is a prefix of the title part (title has extra text).
    if len(thread_name) >= MIN_TITLE_PREFIX and part.startswith(thread_name):
        return 2

    return 0


def normalized_cwd(value: Any) -> str:
    if not isinstance(value, str) or not value:
        return ""
    try:
        return os.path.realpath(os.path.expanduser(value))
    except OSError:
        return value


def pane_cwd_score(pane: dict[str, Any], cwd: str) -> int:
    if not cwd:
        return 0
    for key, score in (("cwd", 2), ("foreground_cwd", 1)):
        value = pane.get(key)
        if isinstance(value, str) and normalized_cwd(value) == cwd:
            return score
    return 0


def session_thread_name(session_id: str) -> str | None:
    if not session_id:
        return None

    name: str | None = None
    try:
        with SESSION_INDEX.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(entry, dict) or entry.get("id") != session_id:
                    continue
                candidate = entry.get("thread_name")
                if isinstance(candidate, str) and candidate.strip():
                    name = candidate.strip()
    except OSError:
        return None
    return name


def pane_foreground_is_traex(herdr: str, pane_id: str) -> bool:
    response = run_json(
        [herdr, "pane", "process-info", "--pane", pane_id],
        timeout=1.5,
    )
    if not response:
        return False

    process_info = response.get("result", {}).get("process_info", {})
    processes = process_info.get("foreground_processes")
    if not isinstance(processes, list):
        return False

    for process in processes:
        if not isinstance(process, dict):
            continue
        name = process.get("name")
        if isinstance(name, str) and os.path.basename(name) == "traex":
            return True
        argv = process.get("argv")
        if isinstance(argv, list) and argv:
            first = argv[0]
            if isinstance(first, str) and os.path.basename(first) == "traex":
                return True
    return False


def resolve_pane_id(
    herdr: str,
    payload: dict[str, Any],
    panes: list[dict[str, Any]] | None = None,
) -> str | None:
    """Resolve the live Herdr pane that owns the hook's TraeX session."""

    if panes is None:
        panes = list_panes(herdr)

    session_id = payload.get("session_id")
    session_id = session_id if isinstance(session_id, str) else ""

    thread_name = payload.get("thread_name") or payload.get("session_name")
    if isinstance(thread_name, str):
        thread_name = thread_name.strip()
    if not thread_name:
        thread_name = session_thread_name(session_id)

    cwd = normalized_cwd(payload.get("cwd"))

    best_score = 0
    best: list[dict[str, Any]] = []
    if thread_name:
        for pane in panes:
            agent = pane.get("agent")
            if agent and agent != AGENT:
                continue

            score = title_match_score(pane_title(pane), thread_name)
            if score == 0:
                continue

            score = score * 10 + pane_cwd_score(pane, cwd)
            if agent == AGENT:
                score += 1

            if score > best_score:
                best_score = score
                best = [pane]
            elif score == best_score:
                best.append(pane)

        if len(best) == 1:
            pane_id = best[0].get("pane_id")
            if isinstance(pane_id, str) and pane_id:
                return pane_id

        if len(best) > 1 and cwd:
            cwd_matches = [pane for pane in best if pane_cwd_score(pane, cwd) > 0]
            if len(cwd_matches) == 1:
                pane_id = cwd_matches[0].get("pane_id")
                if isinstance(pane_id, str) and pane_id:
                    return pane_id

    # Early lifecycle events may fire before TraeX sets the terminal title.
    # If exactly one traex process in the session's cwd is visible, use it.
    if cwd:
        cwd_candidates = [
            pane
            for pane in panes
            if pane_cwd_score(pane, cwd) > 0
            and (not pane.get("agent") or pane.get("agent") == AGENT)
        ]
        if len(cwd_candidates) == 1:
            pane_id = cwd_candidates[0].get("pane_id")
            if isinstance(pane_id, str) and pane_id and pane_foreground_is_traex(herdr, pane_id):
                return pane_id
        elif len(cwd_candidates) > 1:
            traex_candidates = [
                pane
                for pane in cwd_candidates
                if isinstance(pane.get("pane_id"), str)
                and pane_foreground_is_traex(herdr, pane["pane_id"])
            ]
            if len(traex_candidates) == 1:
                pane_id = traex_candidates[0].get("pane_id")
                if isinstance(pane_id, str) and pane_id:
                    return pane_id

    # Last resort: the inherited pane ID, but only when it still exists.
    env_pane = os.environ.get("HERDR_PANE_ID")
    if env_pane:
        if any(pane.get("pane_id") == env_pane for pane in panes):
            return env_pane
        if not panes and pane_exists(herdr, env_pane):
            return env_pane

    return None


def report_state(
    herdr: str,
    pane_id: str,
    state: str,
    *,
    message: str | None = None,
    session_id: str | None = None,
) -> None:
    command = [
        herdr,
        "pane",
        "report-agent",
        pane_id,
        "--source",
        SOURCE,
        "--agent",
        AGENT,
        "--state",
        state,
        "--seq",
        str(time.time_ns()),
    ]
    if message:
        command.extend(("--message", message))
    if session_id:
        command.extend(("--agent-session-id", session_id))
    run_quietly(command)


def spawn_title_watcher(pane_id: str) -> None:
    try:
        subprocess.Popen(
            [sys.executable, os.path.abspath(__file__), "--watch-title", pane_id],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
        )
    except OSError:
        pass


def watch_title(pane_id: str) -> None:
    herdr = herdr_binary()
    if not herdr or not pane_id:
        return

    saw_spinner = False
    idle_since: float | None = None
    unknown_since: float | None = None
    started_at = time.monotonic()
    failures = 0

    while time.monotonic() - started_at < 86_400:
        response = run_json([herdr, "pane", "get", pane_id], timeout=1.0)
        if response is None:
            failures += 1
            if failures >= 20:
                return
            time.sleep(0.25)
            continue

        error = response.get("error")
        if isinstance(error, dict) and error.get("code") == "pane_not_found":
            return

        pane = response.get("result", {}).get("pane")
        if not isinstance(pane, dict):
            failures += 1
            if failures >= 20:
                return
            time.sleep(0.25)
            continue
        failures = 0

        agent_status = pane.get("agent_status")
        if agent_status in {"idle", "done"}:
            return
        if agent_status == "unknown":
            # The report may still be in flight; do not give up on the first
            # poll, but do not keep a watcher alive forever either.
            if unknown_since is None:
                unknown_since = time.monotonic()
            elif time.monotonic() - unknown_since >= 5:
                return
        else:
            unknown_since = None

        title = pane.get("terminal_title")
        stripped_title = pane.get("terminal_title_stripped")
        has_spinner = (
            isinstance(title, str)
            and isinstance(stripped_title, str)
            and title != stripped_title
            and title.endswith(stripped_title)
        )

        if has_spinner:
            saw_spinner = True
            idle_since = None
        elif saw_spinner and agent_status == "working":
            if idle_since is None:
                idle_since = time.monotonic()
            elif time.monotonic() - idle_since >= 0.75:
                report_state(herdr, pane_id, "idle")
                return
        else:
            idle_since = None

        # A title spinner normally appears immediately after prompt submission.
        if not saw_spinner and time.monotonic() - started_at >= 30:
            return
        time.sleep(0.25)


def report(payload: dict[str, Any]) -> None:
    herdr = herdr_binary()
    if not herdr:
        return

    state, message = event_state(payload)
    if not state:
        return

    pane_id = resolve_pane_id(herdr, payload)
    if not pane_id:
        return

    if state == "release":
        run_quietly([
            herdr,
            "pane",
            "release-agent",
            pane_id,
            "--source",
            SOURCE,
            "--agent",
            AGENT,
            "--seq",
            str(time.time_ns()),
        ])
        return

    session_id = payload.get("session_id")
    report_state(
        herdr,
        pane_id,
        state,
        message=message,
        session_id=session_id if isinstance(session_id, str) else None,
    )
    if normalized(payload.get("hook_event_name") or payload.get("event_type")) == "userpromptsubmit":
        spawn_title_watcher(pane_id)


def main() -> int:
    if sys.argv[1:2] == ["--watch-title"]:
        pane_id = sys.argv[2] if len(sys.argv) > 2 else ""
        watch_title(pane_id)
        return 0

    payload = read_payload()
    if sys.argv[1:2] == ["--resolve-only"]:
        herdr = herdr_binary()
        pane_id = resolve_pane_id(herdr, payload) if herdr else None
        print(pane_id or "")
        return 0

    report(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
