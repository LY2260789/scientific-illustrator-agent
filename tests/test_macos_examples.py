"""Offline checks that the swarm presentation degrades cleanly off Windows."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples"))
import swarm_alignment  # noqa: E402
import swarm_draw  # noqa: E402


class SwarmMacOSFallbackTests(unittest.TestCase):
    def test_illustrator_window_is_none_off_windows(self):
        with patch.object(swarm_draw.sys, "platform", "darwin"):
            self.assertIsNone(swarm_draw.illustrator_window())

    def test_align_artboard_is_none_off_windows(self):
        with patch.object(swarm_alignment.sys, "platform", "darwin"):
            # No win32gui import and no client call should happen.
            self.assertIsNone(swarm_alignment.align_artboard(object(), None))


if __name__ == "__main__":
    unittest.main()
