#!/usr/bin/env python3
"""File-backed orchestration state with atomic writes.

Machine-readable JSON goes through google.protobuf.Struct so JSON
serialization/parsing stays on Protobuf in repos that require it.
"""

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from google.protobuf import json_format
from google.protobuf.struct_pb2 import Struct


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _to_struct(data: Dict[str, Any]) -> Struct:
    message = Struct()
    json_format.ParseDict(data, message, ignore_unknown_fields=False)
    return message


def load_json(path: Path) -> Dict[str, Any]:
    text = Path(path).read_text(encoding="utf-8")
    message = Struct()
    json_format.Parse(text, message, ignore_unknown_fields=False)
    return json_format.MessageToDict(message, preserving_proto_field_name=True)


def dumps_json(data: Dict[str, Any]) -> str:
    return json_format.MessageToJson(
        _to_struct(data),
        indent=2,
        sort_keys=True,
        preserving_proto_field_name=True,
    )


def atomic_write_text(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, str(path))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def atomic_write_json(path: Path, data: Dict[str, Any]) -> None:
    atomic_write_text(path, dumps_json(data) + "\n")


def append_event(state_dir: Path, event: Dict[str, Any]) -> None:
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    path = state_dir / "events.jsonl"
    payload = dict(event)
    payload.setdefault("timestamp", utc_now())
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def read_events(state_dir: Path) -> Iterable[Dict[str, Any]]:
    path = Path(state_dir) / "events.jsonl"
    if not path.exists():
        return []
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            events.append(json.loads(line))
    return events


def _cmd_init(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir)
    plan_path = state_dir / "plan.json"
    if plan_path.exists() and not args.force:
        print("plan.json already exists; use --force to overwrite", file=sys.stderr)
        return 1
    plan = {
        "change": args.change,
        "state_dir": str(state_dir),
        "created_at": utc_now(),
        "batches": [],
    }
    atomic_write_json(plan_path, plan)
    append_event(state_dir, {"event": "plan_initialized", "change": args.change})
    print(str(plan_path))
    return 0


def _cmd_show(args: argparse.Namespace) -> int:
    path = Path(args.path)
    print(dumps_json(load_json(path)))
    return 0


def _cmd_event(args: argparse.Namespace) -> int:
    event = json.loads(args.json)
    append_event(Path(args.state_dir), event)
    return 0


def _cmd_set_batch(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir)
    plan_path = state_dir / "plan.json"
    plan = load_json(plan_path)
    batches = plan.get("batches", [])
    found = False
    for batch in batches:
        if batch.get("batch_id") == args.batch_id:
            batch["state"] = args.state
            batch["updated_at"] = utc_now()
            found = True
            break
    if not found:
        print("unknown batch: %s" % args.batch_id, file=sys.stderr)
        return 1
    atomic_write_json(plan_path, plan)
    append_event(
        state_dir,
        {"event": "batch_state_changed", "batch_id": args.batch_id, "state": args.state},
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init")
    init.add_argument("--change", required=True)
    init.add_argument("--state-dir", default=".orchestration")
    init.add_argument("--force", action="store_true")
    init.set_defaults(func=_cmd_init)

    show = sub.add_parser("show")
    show.add_argument("path")
    show.set_defaults(func=_cmd_show)

    event = sub.add_parser("event")
    event.add_argument("--state-dir", default=".orchestration")
    event.add_argument("--json", required=True)
    event.set_defaults(func=_cmd_event)

    set_batch = sub.add_parser("set-batch")
    set_batch.add_argument("--state-dir", default=".orchestration")
    set_batch.add_argument("--batch-id", required=True)
    set_batch.add_argument("--state", required=True)
    set_batch.set_defaults(func=_cmd_set_batch)

    return parser


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
