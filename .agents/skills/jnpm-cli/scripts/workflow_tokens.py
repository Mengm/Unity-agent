"""Manage the Windows user's JN workflow credentials. No secret-valued CLI arguments."""
import argparse
import base64
import getpass
import json
import os
from pathlib import Path
import re
import sys
import tempfile

STORE = Path.home() / ".agents" / "credentials" / "unity-workflow.json"
NAMES = ("alfred", "adp", "jnpm")


def validate(name, value):
    if name not in NAMES or not isinstance(value, str) or not value.strip() or any(c in value for c in "\r\n\0"):
        raise ValueError("Invalid credential")
    if name == "alfred":
        user, _, token = base64.b64decode(value, validate=True).partition(b":")
        if not user or not token or b"\n" in token or b"\r" in token:
            raise ValueError("Invalid Alfred credentials")
    return value


def read_config():
    if not STORE.exists():
        return {}
    config = json.loads(STORE.read_text(encoding="utf-8-sig"))
    if config.get("version") != 1 or not isinstance(config.get("protected"), dict):
        raise ValueError("Unknown workflow credential format")
    return config["protected"]


def read_token(name):
    try:
        import win32crypt
        encrypted = base64.b64decode(read_config()[name], validate=True)
        raw = win32crypt.CryptUnprotectData(encrypted, None, None, None, 1)[1]
        return validate(name, raw.decode("utf-8"))
    except Exception:
        raise RuntimeError(f"{name} Token unavailable. Install requirements and run workflow_tokens.py status or set {name}.") from None


def save(values, replace=False):
    import win32crypt
    existing = read_config()
    for name, value in values.items():
        raw = validate(name, value).encode("utf-8")
        if name in existing and not replace:
            if read_token(name) == value:
                continue
            raise ValueError(f"{name} already configured. Use --replace to rotate it.")
        blob = win32crypt.CryptProtectData(raw, None, None, None, None, 1)
        existing[name] = base64.b64encode(blob).decode("ascii")
    STORE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=STORE.parent, delete=False) as f:
        tmp = Path(f.name)
        json.dump({"version": 1, "protected": existing}, f)
    try:
        os.replace(tmp, STORE)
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


def write_key(path, key):
    # Create the recovery key with an owner-only DACL before writing any key bytes.
    import win32api
    import win32con
    import win32file
    import win32security as sec
    import pywintypes
    sid = sec.GetTokenInformation(sec.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY), sec.TokenUser)[0]
    acl = sec.ACL()
    acl.AddAccessAllowedAce(sec.ACL_REVISION, win32con.GENERIC_ALL, sid)
    attrs = pywintypes.SECURITY_ATTRIBUTES()
    attrs.SECURITY_DESCRIPTOR.SetSecurityDescriptorDacl(1, acl, 0)
    attrs.SECURITY_DESCRIPTOR.SetSecurityDescriptorControl(0x1000, 0x1000)  # SE_DACL_PROTECTED
    handle = win32file.CreateFile(str(path), win32con.GENERIC_WRITE, 0, attrs,
                                  win32con.CREATE_NEW, win32con.FILE_ATTRIBUTE_NORMAL, None)
    try:
        win32file.WriteFile(handle, key)
    finally:
        handle.Close()


def transfer(args):
    from cryptography.fernet import Fernet
    bundle, keyfile = args.bundle.resolve(), args.key.resolve()
    if args.action == "export":
        if bundle.exists() or keyfile.exists() or bundle.parent == keyfile.parent:
            raise ValueError("Use new files in separate folders for the bundle and recovery key.")
        if any((p / ".git").is_file() or (p / ".git/HEAD").is_file()
               for path in (bundle, keyfile) for p in path.parents):
            raise ValueError("Export outside the repository.")
        values = {name: read_token(name) for name in read_config()}
        if not values:
            raise ValueError("No configured tokens")
        key = Fernet.generate_key()
        ciphertext = Fernet(key).encrypt(json.dumps(values).encode())
        with bundle.open("xb") as out:
            out.write(ciphertext)
        write_key(keyfile, key)
    else:
        data = Fernet(keyfile.read_bytes().strip()).decrypt(bundle.read_bytes())
        values = json.loads(data)
        if not isinstance(values, dict) or not values or not set(values).issubset(NAMES):
            raise ValueError("Invalid migration bundle")
        save(values, args.replace)
    print(args.action, ", ".join(sorted(values)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status")
    edit = commands.add_parser("set")
    edit.add_argument("name", choices=NAMES)
    edit.add_argument("--from-file", type=Path, help="Explicit migration source")
    for action in ("export", "import"):
        x = commands.add_parser(action)
        x.add_argument("--bundle", type=Path, required=True)
        x.add_argument("--key", type=Path, required=True)
        if action == "import":
            x.add_argument("--replace", action="store_true")
    edit.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    if args.action == "status":
        config = read_config()
        for name in NAMES:
            if name not in config:
                print(name, "missing")
            else:
                read_token(name)
                print(name, "configured")
    elif args.action == "set":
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
    else:
        transfer(args)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError) as exc:
        sys.exit(str(exc) if type(exc) in (RuntimeError, ValueError) else "Invalid credential data")
    except Exception as exc:
        sys.exit(f"Credential operation failed ({type(exc).__name__}). Check dependencies, permissions and input files.")
