import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import state  # noqa: E402


class StateTest(unittest.TestCase):
    def test_round_trip_nested(self):
        data = {
            "change": "demo",
            "batches": [
                {"batch_id": "b1", "task_ids": ["2.1", "2.2"], "state": "PENDING"},
            ],
            "parallel": {"allowed": False, "evidence": []},
        }
        text = state.dumps_json(data)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan.json"
            path.write_text(text, encoding="utf-8")
            loaded = state.load_json(path)
        self.assertEqual(loaded["change"], "demo")
        self.assertEqual(loaded["batches"][0]["task_ids"], ["2.1", "2.2"])
        self.assertFalse(loaded["parallel"]["allowed"])

    def test_atomic_write_and_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            path = tmp / "nested" / "plan.json"
            state.atomic_write_json(path, {"change": "demo"})
            self.assertEqual(state.load_json(path)["change"], "demo")
            state.append_event(tmp, {"event": "started"})
            state.append_event(tmp, {"event": "finished"})
            events = state.read_events(tmp)
            self.assertEqual([e["event"] for e in events], ["started", "finished"])


if __name__ == "__main__":
    unittest.main()
