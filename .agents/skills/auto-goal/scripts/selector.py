"""Compatibility for the original auto-goal selector.py CLI."""
from pathlib import Path
import runpy
import sys

if __name__ == "__main__":
    scripts = Path(__file__).resolve().parents[2] / "verification-harness" / "scripts"
    sys.path.insert(0, str(scripts))
    runpy.run_path(str(scripts / "selector.py"), run_name="__main__")
