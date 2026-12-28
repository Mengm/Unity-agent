"""Bridge for existing auto-goal records. Verification Harness owns shared verification logic."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
CORE = HERE.parents[1] / "verification-harness" / "scripts"
if not (CORE / "runner.py").is_file():
    raise ImportError(f"Verification Harness unavailable at {CORE}")
sys.path.insert(0, str(CORE))

import runner
import learning
from evaluator import evaluate, inspect_task
from runner import execute, gate_view, register, status, status_with_plan
from selector import atomic_write

runner.HOST_FILES = (HERE / "task.py", Path(__file__).resolve())
