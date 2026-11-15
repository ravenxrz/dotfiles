#!/usr/bin/env python3
"""Run required tests and evidence checks for one batch.

The batch is PASS only when every required command actually ran and exited 0,
all configured checks pass, and any existing review reports have no open
actionable findings. Missing/unrun required tests => BLOCKED.
"""

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import yaml

try:
    from scripts.state import atomic_write_json, load_json, utc_now
except ImportError:
    from state import atomic_write_json, load_json, utc_now


def command_id(index: int, name: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in name).strip("-")
    return "%03d-%s" % (index, safe or "check")


def run_command(
    command: str,
    cwd: Path,
    env: Optional[Dict[str, str]],
    timeout_s: int,
) -> Dict[str, Any]:
    full_env = os.environ.copy()
    if env:
        full_env.update({str(k): str(v) for k, v in env.items()})
    started = utc_now()
    try:
        proc = subprocess.run(
            command,
            cwd=str(cwd),
            env=full_env,
            shell=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            timeout=timeout_s,
        )
        exit_code = proc.returncode
        stdout = proc.stdout
        stderr = proc.stderr
        timed_out = False
    except subprocess.TimeoutExpired as exc:
        exit_code = 124
        stdout = exc.stdout or ""
        stderr = (exc.stderr or "") + "\nTIMEOUT after %ss" % timeout_s
        timed_out = True
    finished = utc_now()
    return {
        "command": command,
        "cwd": str(cwd),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "started_at": started,
        "finished_at": finished,
        "stdout": stdout,
        "stderr": stderr,
    }


def check_reviews(batch_dir: Path) -> List[str]:
    problems: List[str] = []
    reviews_dir = batch_dir / "reviews"
    if not reviews_dir.exists():
        return problems
    for path in sorted(reviews_dir.rglob("review-*.json")):
        try:
            report = load_json(path)
        except Exception as exc:
            problems.append("%s: cannot parse review JSON: %s" % (path, exc))
            continue
        verdict = str(report.get("verdict", "")).lower()
        if verdict and verdict not in ("pass", "converged", "ok"):
            problems.append("%s: verdict=%s" % (path, verdict))
        for finding in report.get("findings") or []:
            severity = str(finding.get("severity", "")).lower()
            status = str(finding.get("status", "")).lower()
            if severity in ("critical", "important", "blocker") and status not in (
                "fixed",
                "closed",
                "resolved",
                "disproved",
            ):
                problems.append(
                    "%s: open %s finding at %s:%s"
                    % (path, severity, finding.get("file", "?"), finding.get("line", "?"))
                )
    return problems


def check_agents_md(
    repo_path: Path,
    main_root: Optional[Path],
    policy_enabled: bool,
) -> List[str]:
    """AGENTS.md is main-root authoritative; a worktree copy is a hard failure."""
    problems: List[str] = []
    if not policy_enabled:
        return problems

    agents = repo_path / "AGENTS.md"
    if main_root is None:
        # Legacy mode without a configured main root: a present copy must at
        # least be a symlink, but its target cannot be validated.
        if agents.exists() and not agents.is_symlink():
            problems.append("worktree AGENTS.md is not a symlink: %s" % agents)
        return problems

    main_agents = main_root / "AGENTS.md"
    if repo_path.resolve() == main_root.resolve():
        if not main_agents.exists():
            problems.append("main AGENTS.md does not exist: %s" % main_agents)
        return problems

    if not main_agents.exists():
        problems.append("main AGENTS.md does not exist: %s" % main_agents)
    if not agents.exists() and not agents.is_symlink():
        problems.append(
            "worktree AGENTS.md is missing; it must symlink to %s" % main_agents
        )
        return problems
    if not agents.is_symlink():
        problems.append(
            "worktree AGENTS.md is a local file, not a symlink to %s" % main_agents
        )
        return problems

    target = agents.resolve()
    expected = main_agents.resolve()
    if target != expected:
        problems.append(
            "worktree AGENTS.md points to %s, expected %s" % (target, expected)
        )
    return problems


def check_openspec_boundary(
    config: Dict[str, Any], batch: Dict[str, Any], repo_path: Path
) -> List[str]:
    problems: List[str] = []
    openspec = config.get("openspec") or {}
    main_root = openspec.get("main_root")
    main_root_path = Path(main_root) if main_root else None
    worktree_policy = openspec.get("worktree_policy") or {}

    if worktree_policy.get("no_local_openspec", True):
        local_openspec = repo_path / "openspec"
        if local_openspec.exists():
            problems.append("worktree has local openspec/: %s" % local_openspec)

    tasks_file = openspec.get("tasks_file")
    if tasks_file:
        change = str(batch.get("change") or config.get("change") or "")
        tasks_path = Path(str(tasks_file).replace("{change}", change))
        if main_root_path:
            try:
                tasks_path.resolve().relative_to(main_root_path.resolve())
            except ValueError:
                problems.append("tasks_file is outside main_root: %s" % tasks_path)
        if not tasks_path.exists():
            problems.append("tasks_file does not exist: %s" % tasks_path)

    problems.extend(
        check_agents_md(
            repo_path,
            main_root_path,
            bool(worktree_policy.get("agents_md_symlink_to_main", True)),
        )
    )
    return problems


def verify_batch(config: Dict[str, Any], batch: Dict[str, Any], state_dir: Path) -> Dict[str, Any]:
    batch_id = batch.get("batch_id")
    if not batch_id:
        raise ValueError("batch has no batch_id")
    batch_dir = state_dir / "batches" / batch_id
    evidence_dir = batch_dir / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)

    repo = batch.get("repository") or {}
    repo_path = repo.get("path") or repo.get("worktree")
    if not repo_path:
        raise ValueError("batch %s has no repository path/worktree" % batch_id)
    repo_path = Path(repo_path)
    if not repo_path.exists():
        raise ValueError("repository path does not exist: %s" % repo_path)

    required = batch.get("required_tests") or []
    if not required:
        raise ValueError("batch %s has no required_tests" % batch_id)

    results = []
    for index, test in enumerate(required, start=1):
        name = test.get("name") or test.get("command") or "test"
        command = test.get("command")
        if not command:
            results.append(
                {
                    "name": name,
                    "status": "BLOCKED",
                    "reason": "missing command",
                }
            )
            continue
        result = run_command(
            command=command,
            cwd=Path(test.get("cwd") or repo_path),
            env=test.get("env") or {},
            timeout_s=int(test.get("timeout_s", 600)),
        )
        cid = command_id(index, name)
        cmd_dir = evidence_dir / "commands" / cid
        cmd_dir.mkdir(parents=True, exist_ok=True)
        (cmd_dir / "stdout.log").write_text(result["stdout"], encoding="utf-8")
        (cmd_dir / "stderr.log").write_text(result["stderr"], encoding="utf-8")
        summary = {
            "id": cid,
            "name": name,
            "command": result["command"],
            "cwd": result["cwd"],
            "exit_code": result["exit_code"],
            "timed_out": result["timed_out"],
            "started_at": result["started_at"],
            "finished_at": result["finished_at"],
            "status": "PASS" if result["exit_code"] == 0 else "FAIL",
        }
        atomic_write_json(cmd_dir / "command.json", summary)
        results.append(summary)

    checks = []
    configured_checks = list(config.get("checks") or [])
    openspec = config.get("openspec") or {}
    change = str(batch.get("change") or config.get("change") or "")
    if openspec.get("command") and openspec.get("main_root") and change:
        validate_args = openspec.get("validate_args") or ["validate", "{change}", "--strict"]
        rendered = " ".join(str(arg).replace("{change}", change) for arg in validate_args)
        configured_checks.append(
            {
                "name": "openspec-validate",
                "command": "%s %s" % (openspec["command"], rendered),
                "cwd": openspec["main_root"],
                "timeout_s": 300,
            }
        )
    for index, check in enumerate(configured_checks, start=1):
        name = check.get("name") or check.get("command") or "check"
        command = check.get("command")
        if not command:
            checks.append({"name": name, "status": "BLOCKED", "reason": "missing command"})
            continue
        result = run_command(
            command=command,
            cwd=Path(check.get("cwd") or repo_path),
            env=check.get("env") or {},
            timeout_s=int(check.get("timeout_s", 600)),
        )
        cid = command_id(index, "check-" + name)
        cmd_dir = evidence_dir / "commands" / cid
        cmd_dir.mkdir(parents=True, exist_ok=True)
        (cmd_dir / "stdout.log").write_text(result["stdout"], encoding="utf-8")
        (cmd_dir / "stderr.log").write_text(result["stderr"], encoding="utf-8")
        summary = {
            "id": cid,
            "name": name,
            "command": result["command"],
            "cwd": result["cwd"],
            "exit_code": result["exit_code"],
            "timed_out": result["timed_out"],
            "started_at": result["started_at"],
            "finished_at": result["finished_at"],
            "status": "PASS" if result["exit_code"] == 0 else "FAIL",
        }
        atomic_write_json(cmd_dir / "command.json", summary)
        checks.append(summary)

    review_problems = check_reviews(batch_dir)
    openspec_problems = check_openspec_boundary(config, batch, repo_path)
    test_failures = [item for item in results if item.get("status") != "PASS"]
    check_failures = [item for item in checks if item.get("status") != "PASS"]
    status = (
        "PASS"
        if not test_failures and not check_failures and not review_problems and not openspec_problems
        else "BLOCKED"
    )
    report = {
        "batch_id": batch_id,
        "change": batch.get("change"),
        "status": status,
        "generated_at": utc_now(),
        "required_tests": results,
        "checks": checks,
        "review_problems": review_problems,
        "openspec_problems": openspec_problems,
        "repository": str(repo_path),
    }
    atomic_write_json(batch_dir / "VERIFY_REPORT.json", report)
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--batch", required=True, help="batch.json path")
    parser.add_argument("--state-dir", default=".orchestration")
    return parser


def main(argv: Optional[Iterable[str]] = None) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8")) or {}
    batch = load_json(Path(args.batch))
    try:
        report = verify_batch(config, batch, Path(args.state_dir))
    except Exception as exc:
        print("verify: BLOCKED: %s" % exc, file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["status"] == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
