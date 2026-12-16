"""Windows setup for the two user logins used by the Unity investigation skills."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


DOC_SCOPE = "docx:document:readonly"
PACKAGES = {
    # Do not let bytedcli's postinstall replace repository-owned skill junctions.
    "bytedcli": ("@bytedance-dev/bytedcli", "--registry=https://bnpm.byted.org", "--ignore-scripts"),
    "lark-cli": ("@larksuite/cli", "--registry=https://registry.npmjs.org"),
}


def run(command, *, probe=False):
    env = dict(os.environ, BYTEDCLI_NO_AUTO_UPGRADE="1", LARKSUITE_CLI_NO_UPDATE_NOTIFIER="1",
               LARKSUITE_CLI_NO_SKILLS_NOTIFIER="1")
    # The CLI handles browser prompts and QR codes directly. Never dump auth status JSON.
    result = subprocess.run(command, env=env, capture_output=probe, timeout=45 if probe else None)
    if not probe:
        if result.returncode:
            raise RuntimeError(f"{Path(command[0]).stem} exited with code {result.returncode}")
        return
    try:
        data = json.loads(result.stdout or result.stderr)
    except ValueError:
        raise RuntimeError("Cannot read CLI status. Check the CLI version and network.") from None
    if not isinstance(data, dict):
        raise RuntimeError("Unexpected CLI status format")
    return result.returncode, data


def bytecloud(exe):
    cmd = [exe, "--no-auto-upgrade", "--site", "cn"]
    code, status = run([*cmd, "--json", "auth", "status"], probe=True)
    data = status.get("data") or {}
    if code or status.get("status") != "success":
        raise RuntimeError("ByteCloud status request failed. Check the network and CLI version.")
    if data.get("authenticated") is True:
        return None
    if (data.get("bytecloud_auth") or {}).get("status") == "need_login" and data.get("authenticated") is False:
        return [*cmd, "auth", "login"]
    raise RuntimeError("Cannot verify ByteCloud CN. Check network and bytedcli --no-auto-upgrade auth status.")


def feishu(exe):
    code, status = run([exe, "auth", "status", "--json", "--verify"], probe=True)
    error = status.get("error") or {}
    if error.get("type") == "config" and error.get("subtype") == "not_configured":
        return [exe, "config", "init", "--new", "--brand", "feishu"]
    user = (status.get("identities") or {}).get("user") or {}
    login = [exe, "auth", "login", "--scope", DOC_SCOPE]
    if error.get("subtype") == "need_user_authorization":
        return login
    if code or error:
        raise RuntimeError("Cannot verify Feishu. Check network and lark-cli auth status --json --verify.")
    if user.get("status") in ("missing", "expired") or user.get("tokenStatus") == "expired":
        return login
    if status.get("identity") == "bot" and user.get("status") == "ready":
        raise RuntimeError("Feishu selected the bot. Check lark-cli config default-as before verifying the user.")
    if (status.get("verified") is not True or status.get("identity") != "user"
            or user.get("status") != "ready" or user.get("tokenStatus") != "valid"):
        raise RuntimeError("Feishu user verification failed. Check lark-cli auth status --json --verify.")
    scopes = user.get("scope") or []
    if isinstance(scopes, str):
        scopes = scopes.split()
    return None if {DOC_SCOPE, "docx:document"}.intersection(scopes) else login


def setup(name, mode):
    exe = shutil.which(name)
    if mode == "--dry-run":
        access = "ByteCloud CN" if name == "bytedcli" else f"Feishu user ({DOC_SCOPE})"
        print(f"{name}: {exe or 'would install ' + PACKAGES[name][0]} | --apply verifies {access} and signs in if needed")
        return
    if not exe:
        if mode != "--install":
            raise RuntimeError("Not on PATH. Run setup.bat --apply.")
        npm = shutil.which("npm")
        if not npm:
            raise RuntimeError("Install Node.js with npm and reopen the terminal.")
        print(f"Installing {name} with npm...", flush=True)
        run([npm, "install", "-g", *PACKAGES[name]])
        exe = shutil.which(name)
        if not exe:
            raise RuntimeError("Installed but not on PATH. Add the directory from npm prefix -g and restart the terminal and Orca.")
    print(f"{name}: {exe}", flush=True)
    probe = bytecloud if name == "bytedcli" else feishu
    attempted = set()
    while action := probe(exe):
        label = " ".join(action[1:])
        if mode != "--install" or label in attempted:
            raise RuntimeError(f"Still required: {name} {label}. Run setup.bat --apply.")
        attempted.add(label)
        print(f"Confirm in the browser or scan the QR code: {name} {label}", flush=True)
        run(action)
    print("Verified ByteCloud CN login." if name == "bytedcli" else "Verified Feishu user and document read scope.")


def main(mode):
    failed = False
    for name in PACKAGES:
        try:
            setup(name, mode)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            print(f"{name}: {exc}", file=sys.stderr)
            failed = True
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group(required=True)
    for flag in ("--dry-run", "--check", "--install"):
        modes.add_argument(flag, dest="mode", action="store_const", const=flag)
    sys.exit(main(parser.parse_args().mode))
