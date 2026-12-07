"""Compatibility entry for existing commands. Keep argv and the caller's cwd."""
from pathlib import Path
import sys

core = Path(__file__).resolve().parents[2] / "unity-squad-core/scripts"
if not (core / "squad.py").is_file():
    sys.exit("Missing unity-squad-core. Install the complete Unity squads package.")
sys.path.insert(0, str(core))
if __name__ == "__main__":
    from squad import cli
    cli()
else:
    # Preserve Python imports and mock targets for older integrations.
    import importlib.util
    spec = importlib.util.spec_from_file_location(__name__, core / "squad.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[__name__] = module
    spec.loader.exec_module(module)
