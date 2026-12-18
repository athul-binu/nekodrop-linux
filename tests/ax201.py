#!/usr/bin/python3
# SPDX-License-Identifier: GPL-2.0-only
"""No radio or service. Exercise the GUI supervisor with local test doubles."""
import importlib.util
import io
from pathlib import Path
import queue
import unittest
from unittest.mock import Mock, patch

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("trial", root / "scripts/ax201-trial.py")
trial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trial)


class Launcher(unittest.TestCase):
    def run_trial(self, responses, stable=True):
        events = queue.Queue()
        for line in [f"serving {trial.BUS}", *responses, "closed"]:
            events.put(("helper", line))
        proc = Mock()
        proc.poll.return_value = 0
        proc.wait.return_value = 0
        output = io.StringIO()
        with (patch.object(trial, "events", events),
              patch.object(trial, "check", return_value="original"),
              patch.object(trial, "service", return_value=proc),
              patch.object(trial, "snapshot", return_value="original" if stable else "changed"),
              patch.object(trial.sp, "Popen", return_value=proc) as launch,
              patch.object(trial, "restore") as restore,
              patch.object(trial, "NET", Path("/nonexistent")),
              patch("sys.stdout", output)):
            result = trial.desktop()
            if result:
                self.assertIn('"event": "error"', output.getvalue())
                launch.assert_not_called()
                restore.assert_not_called()
            else:
                launch.assert_called_once_with([root / "dist/nekodrop-ax201", "desktop", "--ax201-trial"])
                restore.assert_called_once()
            return result

    def test_healthy(self):
        self.assertEqual(self.run_trial(["gateway 2.4"] * 3), 0)

    def test_auth_or_early_exit(self):
        self.assertEqual(self.run_trial([]), 1)

    def test_rejects_lost_router(self):
        self.assertEqual(self.run_trial(["gateway missed"] * 14), 1)

    def test_requires_consecutive_replies(self):
        self.assertEqual(self.run_trial(["gateway 1", "gateway missed", "gateway 1", "gateway 1"]), 1)

    def test_rejects_roam(self):
        self.assertEqual(self.run_trial(["gateway 1"] * 3, stable=False), 1)


if __name__ == "__main__":
    unittest.main()
