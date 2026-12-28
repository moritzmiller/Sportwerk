"""Run Python regression suites from all Python application workspaces."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "apps/sportwerk_web"))
os.environ["SPORTWERK_ENV"] = "test"
os.environ["SPORTWERK_LOCAL_AUTH"] = "1"

loader = unittest.defaultTestLoader
suite = unittest.TestSuite()
for directory in (ROOT / "apps/sportwerk_web/tests", ROOT / "apps/spieltage/tests"):
    suite.addTests(
        loader.discover(
            str(directory),
            pattern="test_*.py",
            top_level_dir=str(directory),
        )
    )

result = unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(0 if result.wasSuccessful() else 1)
