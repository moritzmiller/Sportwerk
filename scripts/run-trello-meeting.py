"""Compatibility launcher for existing host cron jobs."""
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "apps" / "sportwerk_web" / "scripts" / "run-trello-meeting.py"
if "--env-file" not in sys.argv and (ROOT / ".env").is_file():
    sys.argv[1:1] = ["--env-file", str(ROOT / ".env")]
runpy.run_path(TARGET, run_name="__main__")
