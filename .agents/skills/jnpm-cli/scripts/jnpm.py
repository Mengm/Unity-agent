"""Console entry point for the portable Windows executable."""
import sys


def main():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["credentials"]:
        from workflow_tokens import main as credentials
        del sys.argv[1]
        try:
            return credentials()
        except Exception as exc:
            sys.exit(str(exc) if type(exc) in (ValueError, RuntimeError)
                     else f"Credential operation failed ({type(exc).__name__}).")
    try:
        from jnpm_cli import main as cli
    except (ValueError, OSError, KeyError, TypeError):
        print('{"ok":false,"error":{"code":"AUTH_OR_CONFIG_ERROR","message":"Check config.json"}}')
        return 3
    return cli()


if __name__ == "__main__":
    raise SystemExit(main())
