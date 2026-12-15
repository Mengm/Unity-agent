---
name: find-local-skill
description: Find a local Unity-agent or T3 skill by name or Chinese/English keywords. Use for 本地技能查找 or when a Unity/T3 task lacks a clear workflow. Skip search for known routes.
---

# Local skill discovery for claudeCode

For installation, validation or rollback only, see [Setup](SETUP.md). Skip it during normal lookups.

Keep explicit handoff routes (e.g. `unity-squad` → `unity-crash-squad`). For JNPM single-Bot handoffs use the designated shared CLI and its field guide. Check the shared investigation guide for evidence gaps. Use ADP for standalone files and Alfred for build records. Load platform download skills only for actual packages and packaging diagnostics only for deeper build analysis. Search for unknown capabilities before reporting a gap. Do not register entire libraries.

Use the existing Unity-agent finder below. Replace **only** the final arguments with `--keywords` and 1–4 distinctive words, or `--name 'exact-name'` only when the user explicitly requested that skill. Quote each argument for Bash, never interpolate ticket text into code. Use `t3` for T3 tasks (Unity-agent shared first, then project-only skills); use `shared` instead for other Unity tasks. Do not search beyond the authorized scope.

```bash
{{FINDER_COMMAND}} t3 --keywords 'GPU Hang' '崩溃'
```

For discovery only, report relevant names and paths; do not execute a match. For workflow use, choose a clear match from descriptions. If none fits, refine the terms once; never fall back to dumping the library. Treat metadata warnings as incomplete coverage, not permission to bypass exclusions. If the helper fails, report the failure.

Use the native Skill tool only if the registration resolves to the selected copy. Otherwise read only the selected `SKILL.md` and necessary references relative to its directory. Reading is not native execution: do not emulate required hooks, fork isolation, or tool grants. Respect explicit-only flags, exclusions, scope, and all host restrictions. A match never authorizes a write or external action.
