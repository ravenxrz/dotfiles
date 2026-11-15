import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import spawn  # noqa: E402


class CheckPlanBoundaryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.main = self.root / "main"
        self.main.mkdir()
        (self.main / "AGENTS.md").write_text("main instructions", encoding="utf-8")
        self.worktree = self.root / "worktree"
        self.worktree.mkdir()
        self.plan_path = self.root / "plan.json"
        self.config_path = self.root / "config.yaml"

    def tearDown(self):
        self.tmp.cleanup()

    def _write_plan(self):
        plan = {
            "change": "demo",
            "batches": [
                {
                    "batch_id": "b1",
                    "task_ids": ["2.1", "2.2"],
                    "repository": {"path": str(self.worktree)},
                }
            ],
        }
        self.plan_path.write_text(json.dumps(plan), encoding="utf-8")

    def _write_config(self):
        self.config_path.write_text(
            "\n".join(
                [
                    "openspec:",
                    "  main_root: %s" % self.main,
                    "  worktree_policy:",
                    "    no_local_openspec: true",
                    "    agents_md_symlink_to_main: true",
                    "",
                ]
            ),
            encoding="utf-8",
        )

    def _args(self):
        return SimpleNamespace(plan=str(self.plan_path), config=str(self.config_path))

    def test_symlink_to_main_passes(self):
        self._write_plan()
        self._write_config()
        (self.worktree / "AGENTS.md").symlink_to(self.main / "AGENTS.md")
        self.assertEqual(spawn.check_plan(self._args()), 0)

    def test_local_agents_md_blocks(self):
        self._write_plan()
        self._write_config()
        (self.worktree / "AGENTS.md").write_text("local copy", encoding="utf-8")
        self.assertEqual(spawn.check_plan(self._args()), 2)

    def test_local_openspec_blocks(self):
        self._write_plan()
        self._write_config()
        (self.worktree / "AGENTS.md").symlink_to(self.main / "AGENTS.md")
        (self.worktree / "openspec").mkdir()
        self.assertEqual(spawn.check_plan(self._args()), 2)


if __name__ == "__main__":
    unittest.main()
