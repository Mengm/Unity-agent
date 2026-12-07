"""Installation paths and process-local network settings for the Unity squad."""
import json
import os
from pathlib import Path
import shutil
import time
from uuid import uuid4
from urllib.parse import urlsplit

RELAY = "http://sys-proxy-rd-relay.byted.org:8118"


def atomic(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent/("."+path.name+"."+uuid4().hex+".tmp")
    try:
        tmp.write_bytes(raw)
        for retry in range(7):
            try:
                os.replace(tmp, path)
                break
            except PermissionError as exc:
                if retry == 6 or (getattr(exc, "winerror", None) not in (5, 32, 33) and exc.errno != 13):
                    raise
                time.sleep(.01 * 2**retry)
    finally:
        tmp.unlink(missing_ok=True)


def codex_home():
    return Path(os.getenv("CODEX_HOME") or Path.home()/".codex").expanduser().absolute()


def data_root():
    return codex_home()/"unity-engine-squad"


def acp_skills(config):
    """Use the checkout only when its native agents are linked into this profile."""
    skills = Path(__file__).resolve().parents[2]
    agents = config / "agents"
    if (skills.parent.name == ".agents" and agents.is_dir()
            and agents.resolve() == skills.parents[1] / "antigravity/agents"):
        return skills
    return config / "skills"


def settings():
    cfg = data_root()/"network.json"
    return json.loads(cfg.read_text(encoding="utf-8-sig")) if cfg.is_file() else {"proxy":"company"}


def validate_proxy(mode):
    if mode not in ("company", "inherit", "direct"):
        u = urlsplit(mode)
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or u.path not in ("", "/") or u.query or u.fragment:
            raise ValueError("Use company, inherit, direct or an HTTP(S) proxy URL without credentials.")
        _ = u.port
    return mode


def child_env(mode=None):
    e = os.environ.copy()
    mode = validate_proxy(mode if mode is not None else settings().get("proxy","company"))
    if mode != "inherit":
        for k in list(e):
            if k.lower() in ("http_proxy","https_proxy","all_proxy"):
                del e[k]
        if mode != "direct":
            endpoint = RELAY if mode == "company" else mode
            for k in ("HTTP_PROXY","HTTPS_PROXY","http_proxy","https_proxy"):
                e[k] = endpoint
    bypass = [x.strip() for k in ("NO_PROXY","no_proxy") for x in e.get(k,"").split(",") if x.strip()]
    for k in ("NO_PROXY","no_proxy"):
        e[k] = ",".join(dict.fromkeys(bypass+["localhost","127.0.0.1","::1"]))
    return e


def default_exe():
    if os.name == "nt":
        return Path(os.getenv("LOCALAPPDATA") or Path.home()/"AppData/Local")/"agy/bin/agy.exe"
    return Path.home()/".local/bin/agy"


def executable():
    default = default_exe()
    if default.is_file():
        return str(default)
    alt = shutil.which("agy.exe" if os.name == "nt" else "agy")
    return alt or str(default)
