from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import herdr_agent_state as state  # noqa: E402


PANES = [
    {
        "pane_id": "w14:p1",
        "agent": "traex",
        "cwd": "/repo/nvim",
        "foreground_cwd": "/repo/nvim",
        "terminal_title_stripped": "优化 nvim 搜索界面与跳转稳定性 | dotfiles",
    },
    {
        "pane_id": "w14:p2",
        "cwd": "/repo/nvim",
        "foreground_cwd": "/repo/nvim",
        "terminal_title_stripped": "调查 herdr 不识别 traex 面板原因 | dotfile",
    },
    {
        "pane_id": "wOld:p1",
        "cwd": "/repo/other",
        "foreground_cwd": "/repo/other",
        "terminal_title_stripped": "unrelated title | other",
    },
]


class TitleMatchTests(unittest.TestCase):
    def test_exact_title(self):
        self.assertEqual(
            state.title_match_score(
                "调查 herdr 不识别 traex 面板原因 | dotfile",
                "调查 herdr 不识别 traex 面板原因",
            ),
            3,
        )

    def test_title_with_workspace_suffix(self):
        self.assertEqual(
            state.title_match_score(
                "优化 nvim 搜索界面与跳转稳定性 | dotfiles",
                "优化 nvim 搜索界面与跳转稳定性",
            ),
            3,
        )

    def test_truncated_title_prefix(self):
        self.assertEqual(
            state.title_match_score(
                "A very long thread title that is trunc… | repo",
                "A very long thread title that is truncated more",
            ),
            2,
        )

    def test_unrelated_title(self):
        self.assertEqual(
            state.title_match_score("another thread | repo", "target thread"),
            0,
        )


class ResolvePaneTests(unittest.TestCase):
    def test_resolves_current_session(self):
        pane_id = state.resolve_pane_id(
            "/usr/bin/herdr",
            {
                "session_id": "session-2",
                "cwd": "/repo/nvim",
                "thread_name": "调查 herdr 不识别 traex 面板原因",
            },
            panes=PANES,
        )
        self.assertEqual(pane_id, "w14:p2")

    def test_resolves_other_session(self):
        pane_id = state.resolve_pane_id(
            "/usr/bin/herdr",
            {
                "session_id": "session-1",
                "cwd": "/repo/nvim",
                "thread_name": "优化 nvim 搜索界面与跳转稳定性",
            },
            panes=PANES,
        )
        self.assertEqual(pane_id, "w14:p1")

    def test_ignores_stale_env_pane_when_session_matches(self):
        with mock.patch.dict(os.environ, {"HERDR_PANE_ID": "wOld:p1"}):
            pane_id = state.resolve_pane_id(
                "/usr/bin/herdr",
                {
                    "session_id": "session-2",
                    "cwd": "/repo/nvim",
                    "thread_name": "调查 herdr 不识别 traex 面板原因",
                },
                panes=PANES,
            )
        self.assertEqual(pane_id, "w14:p2")

    def test_ambiguous_title_returns_none(self):
        panes = [
            {
                "pane_id": "w1:p1",
                "cwd": "/repo/nvim",
                "terminal_title_stripped": "same title | repo",
            },
            {
                "pane_id": "w1:p2",
                "cwd": "/repo/nvim",
                "terminal_title_stripped": "same title | repo",
            },
        ]
        pane_id = state.resolve_pane_id(
            "/usr/bin/herdr",
            {"cwd": "/repo/nvim", "thread_name": "same title"},
            panes=panes,
        )
        self.assertIsNone(pane_id)

    def test_env_fallback_when_session_does_not_match(self):
        with mock.patch.dict(os.environ, {"HERDR_PANE_ID": "wOld:p1"}):
            pane_id = state.resolve_pane_id(
                "/usr/bin/herdr",
                {"cwd": "/repo/other", "thread_name": "no such thread"},
                panes=PANES,
            )
        self.assertEqual(pane_id, "wOld:p1")

    def test_cwd_foreground_fallback(self):
        panes = [
            {
                "pane_id": "w2:p1",
                "cwd": "/repo/only",
                "terminal_title_stripped": "new session",
            }
        ]
        with mock.patch.object(state, "pane_foreground_is_traex", return_value=True):
            pane_id = state.resolve_pane_id(
                "/usr/bin/herdr",
                {"cwd": "/repo/only", "thread_name": "no match"},
                panes=panes,
            )
        self.assertEqual(pane_id, "w2:p1")

    def test_cwd_foreground_fallback_is_ambiguous(self):
        panes = [
            {
                "pane_id": "w2:p1",
                "cwd": "/repo/only",
                "terminal_title_stripped": "new session one",
            },
            {
                "pane_id": "w2:p2",
                "cwd": "/repo/only",
                "terminal_title_stripped": "new session two",
            },
        ]
        with mock.patch.object(state, "pane_foreground_is_traex", return_value=True):
            pane_id = state.resolve_pane_id(
                "/usr/bin/herdr",
                {"cwd": "/repo/only", "thread_name": "no match"},
                panes=panes,
            )
        self.assertIsNone(pane_id)


if __name__ == "__main__":
    unittest.main()
