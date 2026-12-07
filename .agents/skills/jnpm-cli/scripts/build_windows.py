"""Build an offline Windows x64 distribution from the current Python environment."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

root = Path(__file__).resolve().parents[1]


def build(target):
    if sys.platform != "win32":
        raise SystemExit("Build on Windows with PyInstaller, pywin32 and the runtime requirements.")
    target = target.resolve()
    if target.exists():
        raise SystemExit("Choose a new output filename.")
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        subprocess.run([
            sys.executable, "-m", "PyInstaller", "--clean", "--onefile", "--noupx",
            "--log-level", "ERROR", "--name", "jnpm", "--distpath", str(work),
            "--paths", str(root / "scripts"), str(root / "scripts/jnpm.py"),
        ], cwd=work, check=True)
        shutil.copyfile(root / "config.json", work / "config.json")
        env = dict(os.environ, USERPROFILE=temp, HOME=temp)
        for args in (["list-tools"], ["credentials", "status"]):
            subprocess.run([str(work / "jnpm.exe"), *args], check=True, cwd=work,
                           env=env, stdout=subprocess.DEVNULL, timeout=90)
        with ZipFile(target, "x") as release:
            release.write(work / "jnpm.exe", "jnpm.exe")
            release.write(work / "config.json", "config.json")
            for name in ("command-catalog.md", "credentials.md"):
                release.write(root / "references" / name, name)
    print(target)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python build_windows.py OUTPUT.zip")
    build(Path(sys.argv[1]))
