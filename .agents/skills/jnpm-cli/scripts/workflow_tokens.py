"""Manage the plaintext JN workflow credentials kept in each skill directory. No secret-valued CLI arguments."""
import argparse
import base64
import getpass
import json
import os
from pathlib import Path
import re
import sys
import tempfile

NAMES = ("alfred", "adp", "jnpm")
SKILL_DIRS = {"alfred": "alfred-issue-analysis", "adp": "download-install-apk", "jnpm": "jnpm-cli"}


def credential_path(name):
    if name not in NAMES:
        raise ValueError("Unknown credential")
    if getattr(sys, "frozen", False):
        root = Path(sys.executable).resolve().parent
    else:
        root = Path(__file__).resolve().parents[2] / SKILL_DIRS[name]
    return root / f"{name}.credential.json"


def validate(name, value):
    if name not in NAMES or not isinstance(value, str) or not value.strip() or any(c in value for c in "\r\n\0"):
        raise ValueError("Invalid credential")
    if name == "alfred":
        try:
            decoded = base64.b64decode(value, validate=True)
        except Exception:
            raise ValueError("Invalid Alfred credentials") from None
        user, _, token = decoded.partition(b":")
        if not user or not token or b"\n" in token or b"\r" in token:
            raise ValueError("Invalid Alfred credentials")
    return value


def to_record(name, value):
    if name == "alfred":
        user, _, token = base64.b64decode(value, validate=True).decode("utf-8").partition(":")
        return {"username": user, "token": token}
    return {"token": value}


def from_record(name, data):
    if not isinstance(data, dict):
        raise ValueError("Invalid credential file")
    if name == "alfred":
        user, token = data.get("username"), data.get("token")
        if not isinstance(user, str) or not isinstance(token, str):
            raise ValueError("Invalid Alfred credentials")
        value = base64.b64encode((user + ":" + token).encode("utf-8")).decode("ascii")
    else:
        value = data.get("token")
    return validate(name, value)


def read_token(name):
    try:
        path = credential_path(name)
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return from_record(name, data)
    except Exception:
        raise RuntimeError(f"{name} Token unavailable. Run jnpm credentials set {name}.") from None


def save(values, replace=False):
    for name, value in values.items():
        validate(name, value)
        path = credential_path(name)
        if path.exists() and not replace:
            if read_token(name) == value:
                continue
            raise ValueError(f"{name} already configured. Use --replace to rotate it.")
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            json.dump(to_record(name, value), f, ensure_ascii=False)
            f.write("\n")
        try:
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def from_source(name, path):
    # One-time migration only. No eval, dot-sourcing, directory scan or token logging.
    text = path.read_text(encoding="utf-8-sig").strip()
    if name == "alfred" and path.name == ".env":
        matches = re.findall(r"""(?im)^\s*headers\[['"]Authorization['"]\]\s*=\s*['"]Basic ([a-zA-Z0-9+/=]+)['"]\s*$""", text)
        if len(matches) != 1:
            raise ValueError("Expected exactly one literal Alfred Basic header")
        return matches[0]
    if path.suffix.lower() == ".json":
        data = json.loads(text)
        if name == "alfred":
            return base64.b64encode((data["username"] + ":" + data["token"]).encode()).decode()
        return data["token"]
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status")
    edit = commands.add_parser("set")
    edit.add_argument("name", choices=NAMES)
    edit.add_argument("--from-file", type=Path, help="Explicit migration source")
    edit.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    if args.action == "status":
        for name in NAMES:
            if not credential_path(name).exists():
                print(name, "missing")
            else:
                read_token(name)
                print(name, "configured")
    else:
        if args.from_file:
            value = from_source(args.name, args.from_file)
        else:
            if not sys.stdin.isatty():
                raise ValueError("Use an interactive terminal or --from-file.")
            if args.name == "alfred":
                user = input("Alfred username: ").strip()
            value = getpass.getpass(f"{args.name} token: ").strip()
            if args.name == "alfred":
                value = base64.b64encode((user + ":" + value).encode()).decode()
        save({args.name: value}, args.replace)
        print(args.name, "configured")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError) as exc:
        sys.exit(str(exc) if type(exc) in (RuntimeError, ValueError) else "Invalid credential data")
    except Exception as exc:
        sys.exit(f"Credential operation failed ({type(exc).__name__}). Check permissions and input files.")
