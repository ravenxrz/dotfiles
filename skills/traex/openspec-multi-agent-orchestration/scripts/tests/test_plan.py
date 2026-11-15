import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import plan  # noqa: E402


SAMPLE = """# Tasks

## 1. First

- [ ] 1.1 a
- [ ] 1.2 b
- [ ] 1.3 c
- [x] 1.4 done

## 2. Second

- [ ] 2.1 a
- [ ] 2.2 b
- [ ] 2.3 c
- [ ] 2.4 d
- [ ] 2.5 e
"""


def tasks(n):
    return [{"task_id": "1.%d" % (i + 1), "top_level_task": 1} for i in range(n)]


class PlanTest(unittest.TestCase):
    def test_partition_five_splits_three_two(self):
        batches = plan.partition(tasks(5))
        self.assertEqual([len(b) for b in batches], [3, 2])

    def test_partition_eight_is_three_five(self):
        batches = plan.partition(tasks(8))
        self.assertEqual([len(b) for b in batches], [3, 5])

    def test_partition_eleven_is_three_three_five(self):
        batches = plan.partition(tasks(11))
        self.assertEqual([len(b) for b in batches], [3, 3, 5])

    def test_partition_four_is_single(self):
        batches = plan.partition(tasks(4))
        self.assertEqual([len(b) for b in batches], [4])

    def test_partition_singleton(self):
        batches = plan.partition(tasks(1))
        self.assertEqual([len(b) for b in batches], [1])

    def test_parse_and_filter(self):
        groups = plan.parse_tasks(SAMPLE)
        self.assertEqual([t["task_id"] for t in groups[1]], ["1.1", "1.2", "1.3"])
        ranges = plan.parse_range("1.2-2.2")
        selected = [
            t["task_id"]
            for group in groups.values()
            for t in group
            if plan.in_range(t["task_id"], ranges)
        ]
        self.assertEqual(selected, ["1.2", "1.3", "2.1", "2.2"])

    def test_build_plan_never_crosses_top_level(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            tasks_file = tmp / "tasks.md"
            tasks_file.write_text(SAMPLE, encoding="utf-8")
            config = {
                "change": "demo",
                "repositories": {"task1": {"path": "/tmp/one"}, "task2": {"path": "/tmp/two"}},
                "required_tests": {"task1": [{"command": "true"}], "task2": [{"command": "true"}]},
            }
            built = plan.build_plan(
                change="demo",
                tasks_file=tasks_file,
                config=config,
                user_range="all",
                include_checked=False,
                dry_run=True,
                state_dir=tmp / ".orchestration",
            )
            for batch in built["batches"]:
                tops = {task_id.split(".", 1)[0] for task_id in batch["task_ids"]}
                self.assertEqual(len(tops), 1)
            self.assertEqual([len(b["task_ids"]) for b in built["batches"]], [3, 3, 2])

    def test_change_mismatch_rejected(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            tasks_file = Path(tmp) / "tasks.md"
            tasks_file.write_text(SAMPLE, encoding="utf-8")
            with self.assertRaises(plan.PlanError):
                plan.build_plan(
                    change="other",
                    tasks_file=tasks_file,
                    config={"change": "demo"},
                    user_range="all",
                    include_checked=False,
                    dry_run=True,
                    state_dir=Path(tmp) / ".orchestration",
                )

    def test_tasks_file_outside_main_root_rejected(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            main = root / "main"
            main.mkdir()
            tasks_file = root / "worktree" / "tasks.md"
            tasks_file.parent.mkdir()
            tasks_file.write_text(SAMPLE, encoding="utf-8")
            with self.assertRaises(plan.PlanError):
                plan.build_plan(
                    change="demo",
                    tasks_file=tasks_file,
                    config={"change": "demo", "openspec": {"main_root": str(main)}},
                    user_range="all",
                    include_checked=False,
                    dry_run=True,
                    state_dir=root / ".orchestration",
                )


if __name__ == "__main__":
    unittest.main()
