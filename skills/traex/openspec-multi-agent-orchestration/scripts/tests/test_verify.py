import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import verify  # noqa: E402


class VerifyTest(unittest.TestCase):
    def _batch(self, command="true"):
        return {
            "batch_id": "b1",
            "change": "demo",
            "repository": {"path": self.repo},
            "required_tests": [{"name": "demo", "command": command, "timeout_s": 10}],
        }

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.state_dir = self.root / ".orchestration"

    def tearDown(self):
        self.tmp.cleanup()

    def test_pass(self):
        report = verify.verify_batch({}, self._batch("true"), self.state_dir)
        self.assertEqual(report["status"], "PASS")

    def test_failure_is_blocked(self):
        report = verify.verify_batch({}, self._batch("false"), self.state_dir)
        self.assertEqual(report["status"], "BLOCKED")

    def test_missing_required_tests_is_blocked(self):
        batch = self._batch()
        batch["required_tests"] = []
        with self.assertRaises(ValueError):
            verify.verify_batch({}, batch, self.state_dir)

    def test_open_critical_review_is_blocked(self):
        batch_dir = self.state_dir / "batches" / "b1" / "reviews" / "1"
        batch_dir.mkdir(parents=True)
        (batch_dir / "review-c.json").write_text(
            '{"verdict":"fail","findings":[{"severity":"critical","status":"open","file":"x","line":1}]}',
            encoding="utf-8",
        )
        report = verify.verify_batch({}, self._batch("true"), self.state_dir)
        self.assertEqual(report["status"], "BLOCKED")
        self.assertTrue(report["review_problems"])

    def test_local_openspec_in_worktree_is_blocked(self):
        (self.repo / "openspec").mkdir()
        config = {"openspec": {"worktree_policy": {"no_local_openspec": True}}}
        report = verify.verify_batch(config, self._batch("true"), self.state_dir)
        self.assertEqual(report["status"], "BLOCKED")
        self.assertTrue(any("local openspec" in p for p in report["openspec_problems"]))

    def test_agents_md_not_symlink_is_blocked(self):
        (self.repo / "AGENTS.md").write_text("not a symlink", encoding="utf-8")
        config = {"openspec": {"worktree_policy": {"agents_md_symlink_to_main": True}}}
        report = verify.verify_batch(config, self._batch("true"), self.state_dir)
        self.assertEqual(report["status"], "BLOCKED")
        self.assertTrue(any("AGENTS.md" in p for p in report["openspec_problems"]))

    def _main_with_agents(self):
        main = self.root / "main"
        main.mkdir()
        main_agents = main / "AGENTS.md"
        main_agents.write_text("main instructions", encoding="utf-8")
        return main, main_agents

    def _agents_config(self, main):
        return {
            "openspec": {
                "main_root": str(main),
                "worktree_policy": {"agents_md_symlink_to_main": True},
            }
        }

    def test_agents_md_symlink_to_main_passes(self):
        main, main_agents = self._main_with_agents()
        (self.repo / "AGENTS.md").symlink_to(main_agents)
        report = verify.verify_batch(
            self._agents_config(main), self._batch("true"), self.state_dir
        )
        self.assertEqual(report["status"], "PASS")

    def test_agents_md_missing_in_worktree_is_blocked(self):
        main, _ = self._main_with_agents()
        report = verify.verify_batch(
            self._agents_config(main), self._batch("true"), self.state_dir
        )
        self.assertEqual(report["status"], "BLOCKED")
        self.assertTrue(any("missing" in p for p in report["openspec_problems"]))

    def test_agents_md_symlink_to_wrong_target_is_blocked(self):
        main, _ = self._main_with_agents()
        wrong = self.root / "other-AGENTS.md"
        wrong.write_text("wrong", encoding="utf-8")
        (self.repo / "AGENTS.md").symlink_to(wrong)
        report = verify.verify_batch(
            self._agents_config(main), self._batch("true"), self.state_dir
        )
        self.assertEqual(report["status"], "BLOCKED")
        self.assertTrue(
            any("points to" in p and "expected" in p for p in report["openspec_problems"])
        )

    def test_agents_md_local_copy_in_worktree_is_blocked(self):
        main, _ = self._main_with_agents()
        (self.repo / "AGENTS.md").write_text("local copy", encoding="utf-8")
        report = verify.verify_batch(
            self._agents_config(main), self._batch("true"), self.state_dir
        )
        self.assertEqual(report["status"], "BLOCKED")
        self.assertTrue(any("local file" in p for p in report["openspec_problems"]))

    def test_tasks_file_outside_main_root_is_blocked(self):
        main = self.root / "main"
        main.mkdir()
        config = {
            "openspec": {
                "main_root": str(main),
                "tasks_file": str(self.repo / "tasks.md"),
            }
        }
        report = verify.verify_batch(config, self._batch("true"), self.state_dir)
        self.assertEqual(report["status"], "BLOCKED")
        self.assertTrue(any("outside main_root" in p for p in report["openspec_problems"]))


if __name__ == "__main__":
    unittest.main()
