---
name: find-local-skill
description: Find and use a reusable skill from the local Unity-agent checkout. Use when the user asks for a local skill or the task needs a reusable workflow and no available project or user skill clearly matches. Supports exact names and Chinese or English keywords.
---

# Find Local Skill

Use the current project's applicable skill first unless the user explicitly names a different one. Use this finder to look up the shared local skills when an available skill does not clearly fit.

The finder uses `--config` or the user’s `~/.agents/find-local-skill.json` when configured. Without a settings file it locates the checkout from the resolved script path, including through directory junctions. It reads the Git checkout's `.agents/skills` directly and reports paths to the matching `SKILL.md` files. It requires Python 3.11 or later with PyYAML. Resolve the helper relative to this `SKILL.md` and run it from the original task working directory.

```powershell
python -X utf8 '<skill-dir>/scripts/find_local_skill.py' --name 'download-install-apk'
python -X utf8 '<skill-dir>/scripts/find_local_skill.py' --keywords 'Alfred' '日志' '失败'
```

Use `--name` for a skill name the user explicitly requested. For a workflow request, pass a few distinctive keywords, such as product, file type or failure mode. Check the returned descriptions to choose the closest fit. If no candidate fits, try a more specific term or synonym. Keep the result in the context of the original request.

For a lookup request, report the matching skills and paths. To use a match, read its returned `SKILL.md` and follow its workflow under the original task's authorization. Resolve its scripts and references relative to that skill. If the selected workflow depends on a tool, verify that the tool is available.

## Local setup

Expose this skill in the user's `.agents/skills/find-local-skill` directory so Codex finds it from other projects. A directory junction to the checkout works on Windows.

For a standalone copy or custom exclusions, create `.agents/find-local-skill.json` under the user's home directory. Set `repository` to the absolute path of the local `Unity-agent` checkout. For example:

```json
{
  "repository": "<absolute-path-to-checkout>",
  "excluded_names": []
}
```

The finder checks skill name and canonical path rules from the user and project Codex settings. Use `excluded_names` for local opt-outs that should carry over from disabled personal copies with different paths. Skills marked explicit-only are available by exact user-requested name.
