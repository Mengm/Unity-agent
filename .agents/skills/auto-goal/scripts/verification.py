"""Bridge for existing auto-goal records. Verification Harness owns all T3 logic."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
CORE = HERE.parents[1] / "verification-harness" / "scripts"
if not (CORE / "runner.py").is_file():
    raise ImportError(f"Verification Harness unavailable at {CORE}")
sys.path.insert(0, str(CORE))

import runner
from runner import register, execute, status
from evaluator import inspect_task, evaluate

runner.HOST_FILES = (HERE / "task.py", Path(__file__).resolve())
