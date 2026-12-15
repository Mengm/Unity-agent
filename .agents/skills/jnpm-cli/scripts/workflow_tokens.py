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
KEY = STORE.with_suffix(".key")
ROOT = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "unity-workflow.enc"
NAMES = ("alfred", "adp", "jnpm")


def validate(name, value):
    if name not in NAMES or not isinstance(value, str) or not value.strip() or any(c in value for c in "\r\n\0"):
        raise ValueError("Invalid credential")
    if name == "alfred":
        user, _, token = base64.b64decode(value, validate=True).partition(b":")
        if not user or not token or b"\n" in token or b"\r" in token:
            raise ValueError("Invalid Alfred credentials")
    return value


def shared_enabled():
    return BUNDLE.is_file() and KEY.is_file()


def unpack(bundle, keyfile):
    from cryptography.fernet import Fernet
    try:
        cipher = Fernet(keyfile.read_bytes().strip())
        values = json.loads(cipher.decrypt(bundle.read_bytes()))
        if not isinstance(values, dict) or not values:
            raise ValueError()
        return cipher, {name: validate(name, value) for name, value in values.items()}
    except Exception:
        raise RuntimeError("Cannot verify encrypted workflow bundle. Check the bundle and independent key.") from None


def update_shared(name, value, replace):
    cipher, values = unpack(BUNDLE, KEY)
    if values.get(name) == validate(name, value):
        return
    if name in values and not replace:
        raise ValueError(f"{name} already configured. Use --replace to rotate it.")
    values[name] = value
    encrypted = cipher.encrypt(json.dumps(values).encode())
    with tempfile.NamedTemporaryFile(dir=BUNDLE.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_bytes(encrypted)
        os.replace(tmp, BUNDLE)
    finally:
        tmp.unlink(missing_ok=True)


def read_local():
    if not STORE.exists():
        return {}
    config = json.loads(STORE.read_text(encoding="utf-8-sig"))
    if config.get("version") != 1 or not isinstance(config.get("protected"), dict):
        raise ValueError("Unknown workflow credential format")
    return config["protected"]


def read_token(name):
    try:
        if shared_enabled():
            return unpack(BUNDLE, KEY)[1][name]
        import win32crypt
        encrypted = base64.b64decode(read_local()[name], validate=True)
        raw = win32crypt.CryptUnprotectData(encrypted, None, None, None, 1)[1]
        return validate(name, raw.decode("utf-8"))
    except Exception:
        raise RuntimeError(f"{name} Token unavailable. Install requirements and run workflow_tokens.py status or set {name}.") from None


def save(values, replace=False):
    if shared_enabled():
        raise ValueError("Shared bundle active. Use credentials set NAME --shared to edit the ciphertext.")
    import win32crypt
    existing = read_local()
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
        values = unpack(BUNDLE, KEY)[1] if shared_enabled() else {name: read_token(name) for name in read_local()}
        if not values:
            raise ValueError("No configured tokens")
        key = Fernet.generate_key()
        ciphertext = Fernet(key).encrypt(json.dumps(values).encode())
        with bundle.open("xb") as out:
            out.write(ciphertext)
        write_key(keyfile, key)
    else:
        _, values = unpack(bundle, keyfile)
        save(values, args.replace)
    print(args.action, ", ".join(sorted(values)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status")
    bridge = commands.add_parser("powershell", help="Pass a DPAPI-protected value to the PowerShell helpers")
    bridge.add_argument("name", choices=("alfred", "adp"))
    edit = commands.add_parser("set")
    edit.add_argument("name", choices=NAMES)
    edit.add_argument("--shared", action="store_true", help="Update the Git ciphertext with the existing external key")
    edit.add_argument("--from-file", type=Path, help="Explicit migration source")
    for action in ("export", "import"):
        x = commands.add_parser(action)
        x.add_argument("--bundle", type=Path, required=True)
        x.add_argument("--key", type=Path, required=True)
        if action == "import":
            x.add_argument("--replace", action="store_true")
    edit.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    if args.action == "powershell":
        import win32crypt
        if sys.stdout.isatty() or not shared_enabled():
            raise RuntimeError("Expected a PowerShell pipe and a configured shared bundle.")
        value = unpack(BUNDLE, KEY)[1][args.name]
        protected = win32crypt.CryptProtectData(value.encode(), None, None, None, None, 1)
        print(base64.b64encode(protected).decode("ascii"))
    elif args.action == "status":
        shared = shared_enabled()
        print("source", "git" if shared else "local DPAPI")
        if BUNDLE.is_file() and not KEY.is_file():
            print("Shared key missing: ~/.agents/credentials/unity-workflow.key")
        config = unpack(BUNDLE, KEY)[1] if shared else read_local()
        for name in NAMES:
            if name not in config:
                print(name, "missing")
            else:
                if not shared:
                    read_token(name)
                print(name, "configured")
    elif args.action == "set":
        if args.shared != shared_enabled():
            raise ValueError("Shared mode requires --shared, the repository bundle and its external key.")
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
        if args.shared:
            update_shared(args.name, value, args.replace)
        else:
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
