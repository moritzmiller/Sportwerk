"""Compatibility entry point for the Flask readiness check."""
from pathlib import Path
import runpy

TARGET = Path(__file__).resolve().parents[1] / "apps" / "sportwerk_web" / "scripts" / "check-sportwerk.py"
runpy.run_path(TARGET, run_name="__main__")
