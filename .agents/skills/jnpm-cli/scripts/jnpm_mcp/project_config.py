"""Public project settings and the fixed, per-user workflow credential store."""
import json
import os
import sys
from pathlib import Path
from workflow_tokens import read_token

_root = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
_config = json.loads((_root / "config.json").read_text(encoding="utf-8-sig"))
API_URL = "https://api.jn.bytedance.net/jnpm/"
if _config["JNPM_API_BASE_URL"] != API_URL:
    raise ValueError("Refusing to forward a JNPM token to a different endpoint")
PROJECT_ID = int(_config["JNPM_PROJECT_ID"])
IS_DEBUG = os.environ.get("JNPM_DEBUG", "").lower() in {"1", "true", "yes", "on"}
DEFAULT_USER = os.environ.get("JNPM_DEBUG_USER", "").strip()


def get_jnpm_token():
    return read_token("jnpm")
