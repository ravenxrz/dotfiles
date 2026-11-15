#!/usr/bin/env python3
"""Plan 3-5 subtask batches from an OpenSpec tasks.md.

Rules:
- one plan = one change;
- batches never cross a top-level Task;
- default target 3, max 5;
- a Task with exactly 5 unchecked subtasks becomes 3 + 2;
- a tail of 1 merges backward when possible;
- independent batches may be parallel only when the config records evidence.
"""

import argparse
import json
import re
import sys
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import yaml

try:
    from scripts.state import atomic_write_json, utc_now
except ImportError:  # direct execution
    from state import atomic_write_json, utc_now


TOP_LEVEL_RE = re.compile(r"^##\s+(\d+)\.\s+(.*)$")
SUBTASK_RE = re.compile(r"^-\s+\[([ xX])\]\s+(\d+)\.(\d+)\s+(.*)$")


class PlanError(Exception):
    pass


def parse_tasks(text: str, include_checked: bool = False) -> "OrderedDict[int, List[Dict[str, Any]]]":
    groups: "OrderedDict[int, List[Dict[str, Any]]]" = OrderedDict()
    current: Optional[int] = None
    for raw in text.splitlines():
        line = raw.rstrip()
        top = TOP_LEVEL_RE.match(line)
        if top:
            current = int(top.group(1))
            groups.setdefault(current, [])
            continue
        sub = SUBTASK_RE.match(line)
        if sub and current is not None:
            checked = sub.group(1).lower() == "x"
            if checked and not include_checked:
                continue
            groups[current].append(
                {
                    "task_id": "%s.%s" % (sub.group(2), sub.group(3)),
                    "top_level_task": current,
                    "checked": checked,
                    "text": sub.group(4).strip(),
                }
            )
    return groups


def _task_key(task_id: str) -> Tuple[int, int]:
    major, minor = task_id.split(".", 1)
    return int(major), int(minor)


def parse_range(value: Optional[str]) -> Optional[List[Tuple[int, int]]]:
    if value is None or value.strip().lower() in ("", "all"):
        return None
    ranges: List[Tuple[int, int]] = []
    for item in value.split(","):
        item = item.strip()
        if not item:
            continue
        if "-" in item:
            left, right = [part.strip() for part in item.split("-", 1)]
            ranges.append((_task_key(left), _task_key(right)))
        else:
            key = _task_key(item)
            ranges.append((key, key))
    return ranges


def in_range(task_id: str, ranges: Optional[Sequence[Tuple[Tuple[int, int], Tuple[int, int]]]]) -> bool:
    if ranges is None:
        return True
    key = _task_key(task_id)
    return any(start <= key <= end for start, end in ranges)


def partition(
    tasks: Sequence[Dict[str, Any]],
    target: int = 3,
    maximum: int = 5,
    five_mode: str = "split_3_2",
) -> List[List[Dict[str, Any]]]:
    if target < 1 or maximum < target:
        raise PlanError("invalid batch policy: target=%s max=%s" % (target, maximum))
    items = list(tasks)
    if not items:
        return []
    if len(items) <= maximum:
        if len(items) == 5 and five_mode == "split_3_2":
            return [items[:3], items[3:]]
        return [items]

    batches: List[List[Dict[str, Any]]] = []
    remaining = items
    while len(remaining) > maximum:
        batches.append(remaining[:target])
        remaining = remaining[target:]
    if len(remaining) == 1 and batches and len(batches[-1]) < maximum:
        batches[-1].extend(remaining)
    elif remaining:
        batches.append(remaining)
    return batches


def resolve_mapping(mapping: Dict[str, Any], top_level: int, batch_id: str) -> Any:
    for key in ("b%s" % batch_id, "task%s" % top_level, "default"):
        if key in mapping:
            return mapping[key]
    return None


def build_plan(
    change: str,
    tasks_file: Path,
    config: Dict[str, Any],
    user_range: Optional[str],
    include_checked: bool,
    dry_run: bool,
    state_dir: Path,
) -> Dict[str, Any]:
    configured_change = config.get("change")
    if configured_change and configured_change != change:
        raise PlanError(
            "config change %r does not match requested change %r" % (configured_change, change)
        )
    openspec = config.get("openspec") or {}
    main_root = openspec.get("main_root")
    if main_root:
        try:
            Path(tasks_file).resolve().relative_to(Path(main_root).resolve())
        except ValueError:
            raise PlanError(
                "tasks_file is outside openspec.main_root: %s" % tasks_file
            )
    text = tasks_file.read_text(encoding="utf-8")
    groups = parse_tasks(text, include_checked=include_checked)
    ranges = parse_range(user_range)

    policy = config.get("batch_policy") or {}
    target = int(policy.get("target_size", 3))
    maximum = int(policy.get("max_size", 5))
    five_mode = str(policy.get("five_mode", "split_3_2"))

    repositories = config.get("repositories") or {}
    required_tests = config.get("required_tests") or {}

    batches: List[Dict[str, Any]] = []
    batch_number = 0
    for top_level, tasks in groups.items():
        selected = [task for task in tasks if in_range(task["task_id"], ranges)]
        if not selected:
            continue
        for chunk in partition(selected, target=target, maximum=maximum, five_mode=five_mode):
            batch_number += 1
            batch_id = "b%d" % batch_number
            repository = resolve_mapping(repositories, top_level, batch_id) or {}
            tests = resolve_mapping(required_tests, top_level, batch_id) or []
            batches.append(
                {
                    "batch_id": batch_id,
                    "top_level_task": str(top_level),
                    "task_ids": [task["task_id"] for task in chunk],
                    "tasks": chunk,
                    "state": "PENDING",
                    "repository": repository,
                    "required_tests": tests,
                }
            )

    if not batches:
        raise PlanError("no unchecked subtasks matched range %r" % (user_range or "all"))

    plan = {
        "change": change,
        "state_dir": str(state_dir),
        "tasks_file": str(tasks_file),
        "user_range": user_range or "all",
        "generated_at": utc_now(),
        "batch_policy": {
            "target_size": target,
            "max_size": maximum,
            "five_mode": five_mode,
            "cross_top_level_task": False,
        },
        "parallel": config.get("parallel") or {"allowed": False, "evidence": []},
        "batches": batches,
    }

    if not dry_run:
        state_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(state_dir / "plan.json", plan)
        for batch in batches:
            batch_dir = state_dir / "batches" / batch["batch_id"]
            batch_dir.mkdir(parents=True, exist_ok=True)
            atomic_write_json(batch_dir / "batch.json", batch)

    return plan


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--change", required=True)
    parser.add_argument("--tasks-file", default=None, help="defaults to openspec.tasks_file")
    parser.add_argument("--config", required=True)
    parser.add_argument("--state-dir", default=".orchestration")
    parser.add_argument("--tasks", default="all", help="e.g. 2.1-3.5 or 2.1,2.2 or all")
    parser.add_argument("--include-checked", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: Optional[Iterable[str]] = None) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8")) or {}
    tasks_file = args.tasks_file
    if not tasks_file:
        openspec = config.get("openspec") or {}
        template = openspec.get("tasks_file")
        if not template:
            print("plan: --tasks-file not given and openspec.tasks_file is missing", file=sys.stderr)
            return 2
        tasks_file = str(template).replace("{change}", args.change)
    try:
        plan = build_plan(
            change=args.change,
            tasks_file=Path(tasks_file),
            config=config,
            user_range=args.tasks,
            include_checked=args.include_checked,
            dry_run=args.dry_run,
            state_dir=Path(args.state_dir),
        )
    except PlanError as exc:
        print("plan: %s" % exc, file=sys.stderr)
        return 2
    print(json.dumps(plan, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
