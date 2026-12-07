"""Installation paths and process-local network settings for the Unity squad."""
import json
import os
from pathlib import Path
import shutil
from urllib.parse import urlsplit

RELAY = "http://sys-proxy-rd-relay.byted.org:8118"


def codex_home():
    return Path(os.getenv("CODEX_HOME") or Path.home()/".codex").expanduser().absolute()


def data_root():
    return codex_home()/"unity-engine-squad"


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
