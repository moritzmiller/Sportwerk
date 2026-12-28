"""Compatibility launcher; canonical entry point lives under apps/sportwerk_web."""
from pathlib import Path
import runpy

TARGET = Path(__file__).resolve().parents[1] / "apps" / "sportwerk_web" / "scripts" / "run-sportwerk.py"
runpy.run_path(TARGET, run_name="__main__")
