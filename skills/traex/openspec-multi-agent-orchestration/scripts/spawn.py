#!/usr/bin/env python3
"""Spawn L1/L2/Worker/Reviewer agents in Herdr tabs/panes and reap exited panes."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

import yaml

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent

try:
    from scripts.state import load_json
    from scripts.verify import check_openspec_boundary
except ImportError:
    from state import load_json
    from verify import check_openspec_boundary


def run_json(args, input_text=None) -> Dict[str, Any]:
    proc = subprocess.run(
        args,
        input=input_text,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            "command failed (%s): %s\n%s" % (proc.returncode, " ".join(args), proc.stderr.strip())
        )
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("invalid JSON from %s: %s\n%s" % (" ".join(args), exc, proc.stdout))


def pane_info(pane_id: str) -> Optional[Dict[str, Any]]:
    proc = subprocess.run(
        ["herdr", "pane", "get", pane_id],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    try:
        return json.loads(proc.stdout)["result"]["pane"]
    except (KeyError, json.JSONDecodeError):
        return None


def spawn_l1(args: argparse.Namespace) -> int:
    cmd = [
        str(SCRIPT_DIR / "herdr_tab_spawn.sh"),
        args.workspace,
        args.cwd,
        args.prompt,
        args.output,
        args.sandbox,
        args.title,
        args.label,
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr)
        return proc.returncode
    print(proc.stdout.strip())
    return 0


def spawn_child(args: argparse.Namespace) -> int:
    source = pane_info(args.source_pane)
    if source is None:
        print("source pane not found: %s" % args.source_pane, file=sys.stderr)
        return 2
    source_tab = source.get("tab_id")
    if args.expected_tab and source_tab != args.expected_tab:
        print(
            "source pane tab %s does not match expected tab %s" % (source_tab, args.expected_tab),
            file=sys.stderr,
        )
        return 2

    cmd = [
        str(SCRIPT_DIR / "herdr_spawn.sh"),
        args.source_pane,
        args.cwd,
        args.prompt,
        args.output,
        args.sandbox,
        args.title,
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr)
        return proc.returncode
    pane_id = proc.stdout.strip().splitlines()[-1].strip()
    child = pane_info(pane_id)
    if child is None:
        print("created pane not found: %s" % pane_id, file=sys.stderr)
        return 2
    child_tab = child.get("tab_id")
    if source_tab != child_tab:
        subprocess.run(["herdr", "pane", "close", pane_id], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(
            "refusing cross-tab spawn: source tab %s, child tab %s" % (source_tab, child_tab),
            file=sys.stderr,
        )
        return 2
    print(pane_id)
    return 0


def reap_pane(args: argparse.Namespace) -> int:
    pane = pane_info(args.pane)
    if pane is None:
        return 0
    status = pane.get("agent_status")
    if args.force or status in ("unknown", "done"):
        subprocess.run(["herdr", "pane", "close", args.pane], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("closed %s (status=%s)" % (args.pane, status))
        return 0
    print("kept %s (status=%s)" % (args.pane, status))
    return 1


def check_plan(args: argparse.Namespace) -> int:
    plan = load_json(Path(args.plan))
    change = plan.get("change")
    if not change:
        print("plan has no change", file=sys.stderr)
        return 2
    seen = set()
    for batch in plan.get("batches", []):
        batch_id = batch.get("batch_id")
        if batch_id in seen:
            print("duplicate batch id: %s" % batch_id, file=sys.stderr)
            return 2
        seen.add(batch_id)
        task_ids = batch.get("task_ids") or []
        if not task_ids:
            print("batch %s has no task_ids" % batch_id, file=sys.stderr)
            return 2
        top_levels = {task_id.split(".", 1)[0] for task_id in task_ids}
        if len(top_levels) != 1:
            print("batch %s crosses top-level tasks: %s" % (batch_id, sorted(top_levels)), file=sys.stderr)
            return 2

    if args.config:
        config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8")) or {}
        for batch in plan.get("batches", []):
            repository = batch.get("repository") or {}
            repo_path = repository.get("path") or repository.get("worktree")
            if not repo_path:
                print(
                    "batch %s has no repository path/worktree" % batch.get("batch_id"),
                    file=sys.stderr,
                )
                return 2
            problems = check_openspec_boundary(
                config, {"change": change}, Path(repo_path)
            )
            if problems:
                print(
                    "batch %s boundary check failed:" % batch.get("batch_id"),
                    file=sys.stderr,
                )
                for problem in problems:
                    print("  - %s" % problem, file=sys.stderr)
                return 2

    print("plan ok: change=%s batches=%d" % (change, len(seen)))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    l1 = sub.add_parser("l1")
    l1.add_argument("--workspace", required=True)
    l1.add_argument("--cwd", required=True)
    l1.add_argument("--prompt", required=True)
    l1.add_argument("--output", required=True)
    l1.add_argument("--sandbox", default="workspace-write")
    l1.add_argument("--title", required=True)
    l1.add_argument("--label", required=True)
    l1.set_defaults(func=spawn_l1)

    child = sub.add_parser("child")
    child.add_argument("--source-pane", required=True)
    child.add_argument("--cwd", required=True)
    child.add_argument("--prompt", required=True)
    child.add_argument("--output", required=True)
    child.add_argument("--sandbox", default="workspace-write")
    child.add_argument("--title", required=True)
    child.add_argument("--expected-tab", default=None)
    child.set_defaults(func=spawn_child)

    reap = sub.add_parser("reap")
    reap.add_argument("--pane", required=True)
    reap.add_argument("--force", action="store_true")
    reap.set_defaults(func=reap_pane)

    check = sub.add_parser("check-plan")
    check.add_argument("--plan", required=True)
    check.add_argument("--config", default=None, help="also enforce OpenSpec/AGENTS.md boundary")
    check.set_defaults(func=check_plan)

    return parser


def main(argv: Optional[Iterable[str]] = None) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
