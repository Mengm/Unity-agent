#!/usr/bin/env bash
# Bootstrap script for the /skill-evo skill.
#
# Idempotent: safe to re-run. Mirrors agent-specific-foundations into
# ~/.skill-evo/.repo/ via sparse-checkout (only packages/skill-evo-runtime/),
# then rsyncs the runtime subtree into ~/.skill-evo/runtime/ whenever the
# pinned VERSION file changes.
#
# Layout:
#   ~/.skill-evo/.repo/                                full sparse-checkout clone
#     └── packages/skill-evo-runtime/
#           ├── VERSION
#           ├── requirements.txt
#           └── runtime/
#   ~/.skill-evo/runtime/                              rsync'd from .repo subtree (or symlinked in --sync mode)
#   ~/.skill-evo/VERSION                               copied from .repo subtree
#   ~/.skill-evo/.venv/                                Python 3.13 venv
#
# Two install modes:
#   (default)        git source-of-truth: clone + rsync from $SKILL_EVO_RUNTIME_REPO_URL
#   --sync <PATH>    local source-of-truth: symlink ~/.skill-evo/runtime -> <PATH>/packages/skill-evo-runtime/runtime
#                    so edits to local Python code take effect immediately. Useful
#                    for debugging runtime changes before they land on main.
#                    PATH is REQUIRED and must be the repo root, which must contain
#                    packages/skill-evo-runtime/{VERSION,requirements.txt,runtime/}.
#                    No env var fallback, no default — pass the path explicitly.
set -euo pipefail

# ---- args ----
SKILL_EVO_INSTALL_SYNC=0
SYNC_PATH_ARG=""
while [ $# -gt 0 ]; do
    case "$1" in
        --sync)
            SKILL_EVO_INSTALL_SYNC=1
            shift
            # PATH is REQUIRED: must exist as the next token, must not start with -.
            if [ $# -eq 0 ] || [ "${1#-}" != "$1" ]; then
                echo "ERROR: --sync requires a PATH argument (local runtime repo root)." >&2
                echo "Usage: $0 [--sync <PATH>]" >&2
                echo "Example: $0 --sync $HOME/path/to/skill-evo-runtime" >&2
                exit 2
            fi
            SYNC_PATH_ARG="$1"
            shift
            ;;
        -h|--help)
            sed -n '2,21p' "$0"
            exit 0
            ;;
        *)
            echo "ERROR: unknown argument: $1" >&2
            echo "Usage: $0 [--sync <PATH>]" >&2
            exit 2
            ;;
    esac
done

# ---- config ----
SKILL_EVO_HOME="${SKILL_EVO_HOME:-${GEPA_HOME:-$HOME/.skill-evo}}"
SKILL_EVO_RUNTIME_REPO_URL="${SKILL_EVO_RUNTIME_REPO_URL:-${GEPA_RUNTIME_REPO_URL:-git@code.byted.org:flow/agent-specific-foundations.git}}"
SKILL_EVO_RUNTIME_BRANCH="${SKILL_EVO_RUNTIME_BRANCH:-${GEPA_RUNTIME_BRANCH:-main}}"
# Sync mode requires an explicit --sync <PATH>; no env var fallback, no default.
SKILL_EVO_RUNTIME_LOCAL_PATH="$SYNC_PATH_ARG"

REPO_DIR="$SKILL_EVO_HOME/.repo"
SUBTREE_REL="packages/skill-evo-runtime"
DST_VERSION_FILE="$SKILL_EVO_HOME/VERSION"

# ---- preflight ----
PY="$(command -v python3.13 || true)"
if [ -z "$PY" ]; then
    echo "ERROR: python3.13 not found." >&2
    echo "  Install with: brew install python@3.13" >&2
    exit 1
fi

if [ "$SKILL_EVO_INSTALL_SYNC" = "0" ] && ! command -v git >/dev/null 2>&1; then
    echo "ERROR: git not found in PATH." >&2
    exit 1
fi

mkdir -p "$SKILL_EVO_HOME"

# ---- venv (cheap to re-check; only created once) ----
if [ ! -x "$SKILL_EVO_HOME/.venv/bin/python3" ]; then
    echo "Creating venv at $SKILL_EVO_HOME/.venv (Python 3.13)..."
    "$PY" -m venv "$SKILL_EVO_HOME/.venv"
fi

# ---- resolve subtree dir (git mirror or local repo) ----
if [ "$SKILL_EVO_INSTALL_SYNC" = "1" ]; then
    LOCAL_ROOT="${SKILL_EVO_RUNTIME_LOCAL_PATH%/}"
    if [ ! -d "$LOCAL_ROOT" ]; then
        echo "ERROR: --sync path not found: $LOCAL_ROOT" >&2
        echo "  Pass the local runtime repo root explicitly, e.g.:" >&2
        echo "    $0 --sync $HOME/path/to/skill-evo-runtime" >&2
        exit 1
    fi
    # PATH must be the repo root; we always look for the subtree under it.
    SUBTREE_DIR="$LOCAL_ROOT/$SUBTREE_REL"
    if [ ! -d "$SUBTREE_DIR" ] \
        || [ ! -f "$SUBTREE_DIR/VERSION" ] \
        || [ ! -f "$SUBTREE_DIR/requirements.txt" ] \
        || [ ! -d "$SUBTREE_DIR/runtime" ]; then
        echo "ERROR: $LOCAL_ROOT does not look like a skill-evo-runtime repo root." >&2
        echo "  Expected: $SUBTREE_DIR/{VERSION,requirements.txt,runtime/}" >&2
        echo "  Pass the OUTER repo root (the dir that contains packages/skill-evo-runtime/), not the subtree itself." >&2
        exit 1
    fi
    echo "Sync mode: using local subtree at $SUBTREE_DIR (no git fetch)."
else
    SUBTREE_DIR="$REPO_DIR/$SUBTREE_REL"
    # clone or update the sparse-checkout mirror
    if [ ! -d "$REPO_DIR/.git" ]; then
        echo "Cloning $SKILL_EVO_RUNTIME_REPO_URL (sparse: $SUBTREE_REL) -> $REPO_DIR"
        # Drop any stale non-git directory before cloning.
        rm -rf "$REPO_DIR"
        git clone \
            --filter=blob:none \
            --no-checkout \
            --branch "$SKILL_EVO_RUNTIME_BRANCH" \
            --single-branch \
            "$SKILL_EVO_RUNTIME_REPO_URL" "$REPO_DIR"
        git -C "$REPO_DIR" sparse-checkout init --cone
        git -C "$REPO_DIR" sparse-checkout set "$SUBTREE_REL"
        git -C "$REPO_DIR" checkout "$SKILL_EVO_RUNTIME_BRANCH"
    else
        echo "Updating mirror at $REPO_DIR (branch: $SKILL_EVO_RUNTIME_BRANCH)..."
        # Ensure sparse-checkout still scoped to our subtree in case someone
        # widened it manually.
        git -C "$REPO_DIR" sparse-checkout set "$SUBTREE_REL" >/dev/null 2>&1 || true
        git -C "$REPO_DIR" fetch --quiet origin \
            "$SKILL_EVO_RUNTIME_BRANCH:refs/remotes/origin/$SKILL_EVO_RUNTIME_BRANCH"
        # Hard reset to remote tip — this mirror is read-only by design,
        # we never expect local commits here.
        git -C "$REPO_DIR" reset --hard "origin/$SKILL_EVO_RUNTIME_BRANCH" >/dev/null
    fi
fi

# ---- sanity check the subtree shape ----
SRC_VERSION_FILE="$SUBTREE_DIR/VERSION"
SRC_REQS_FILE="$SUBTREE_DIR/requirements.txt"
SRC_RUNTIME_DIR="$SUBTREE_DIR/runtime"

for f in "$SRC_VERSION_FILE" "$SRC_REQS_FILE"; do
    if [ ! -f "$f" ]; then
        echo "ERROR: expected file missing in subtree: $f" >&2
        if [ "$SKILL_EVO_INSTALL_SYNC" = "1" ]; then
            echo "  Local checkout layout looks wrong. Confirm SKILL_EVO_RUNTIME_LOCAL_PATH points to packages/skill-evo-runtime." >&2
        else
            echo "  Did the upstream layout change? Inspect $REPO_DIR." >&2
        fi
        exit 1
    fi
done
if [ ! -d "$SRC_RUNTIME_DIR" ]; then
    echo "ERROR: expected directory missing: $SRC_RUNTIME_DIR" >&2
    exit 1
fi

# ---- install runtime (symlink in --sync, rsync-on-VERSION-change otherwise) ----
SRC_VER="$(cat "$SRC_VERSION_FILE")"

if [ "$SKILL_EVO_INSTALL_SYNC" = "1" ]; then
    # Symlink ~/.skill-evo/runtime -> <local>/runtime so edits land immediately.
    # If a real directory already exists from a prior non-sync install, replace it.
    if [ -L "$SKILL_EVO_HOME/runtime" ]; then
        CURRENT_TARGET="$(readlink "$SKILL_EVO_HOME/runtime")"
        if [ "$CURRENT_TARGET" = "$SRC_RUNTIME_DIR" ]; then
            echo "Symlink already points at $SRC_RUNTIME_DIR, leaving in place."
        else
            echo "Re-pointing symlink: $SKILL_EVO_HOME/runtime -> $SRC_RUNTIME_DIR (was $CURRENT_TARGET)"
            ln -sfn "$SRC_RUNTIME_DIR" "$SKILL_EVO_HOME/runtime"
        fi
    elif [ -e "$SKILL_EVO_HOME/runtime" ]; then
        echo "Replacing real directory $SKILL_EVO_HOME/runtime with symlink -> $SRC_RUNTIME_DIR"
        rm -rf "$SKILL_EVO_HOME/runtime"
        ln -s "$SRC_RUNTIME_DIR" "$SKILL_EVO_HOME/runtime"
    else
        echo "Linking $SKILL_EVO_HOME/runtime -> $SRC_RUNTIME_DIR"
        ln -s "$SRC_RUNTIME_DIR" "$SKILL_EVO_HOME/runtime"
    fi
    # Mark VERSION with a sync sentinel so future non-sync installs notice the
    # version may not match the upstream tag and re-rsync.
    echo "${SRC_VER}+sync" > "$DST_VERSION_FILE"
else
    DST_VER="$([ -f "$DST_VERSION_FILE" ] && cat "$DST_VERSION_FILE" || echo none)"
    # If the existing runtime is a symlink (from a prior --sync run), drop it
    # so rsync writes a real directory back.
    if [ -L "$SKILL_EVO_HOME/runtime" ]; then
        echo "Removing prior --sync symlink at $SKILL_EVO_HOME/runtime; rsync will materialize a real dir."
        rm -f "$SKILL_EVO_HOME/runtime"
        DST_VER="none"
    fi
    if [ "$SRC_VER" != "$DST_VER" ] || [ ! -d "$SKILL_EVO_HOME/runtime" ]; then
        echo "Syncing runtime: $DST_VER -> $SRC_VER"
        # Excludes:
        #   ui/log/      — preserve local dashboard logs (uvicorn-*.log)
        #   __pycache__  — pyc trash, regenerated on import
        rsync -a --delete \
            --exclude 'ui/log/' \
            --exclude '__pycache__' \
            --exclude '*.pyc' \
            "$SRC_RUNTIME_DIR/" "$SKILL_EVO_HOME/runtime/"
        cp "$SRC_VERSION_FILE" "$DST_VERSION_FILE"
    else
        echo "Runtime already at $DST_VER, skipping rsync."
    fi
fi

# ---- pip install (idempotent; pip resolves already-satisfied wheels fast) ----
"$SKILL_EVO_HOME/.venv/bin/pip" install -q --disable-pip-version-check -r "$SRC_REQS_FILE"

echo "Done. Next: bash $SKILL_EVO_HOME/runtime/ui/launch_ui.sh"
