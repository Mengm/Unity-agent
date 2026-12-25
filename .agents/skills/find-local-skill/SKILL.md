---
name: find-local-skill
description: Find and use a reusable skill from the local Unity-agent checkout. Use when the user asks for a local skill or the task needs a reusable workflow and no known route clearly matches. Supports exact names and Chinese or English keywords.
---

# Find Local Skill

Keep explicitly assigned handoff routes and CLI choices. For discovery use Unity-agent shared skills first. This standalone command searches only the shared library. The Orca T3 entry also searches project-only skills using T3 settings. It reserves shared names before matching, ranks by relevance and prefers shared results on ties. Within a library, standalone identifiers break ties with substring matches. Choose the workflow that answers the current evidence question. Never use a duplicate to bypass exclusions or explicit-only rules. Report unreadable metadata as incomplete coverage.

The finder uses `--config` or the user’s `~/.agents/find-local-skill.json` when configured. Without a settings file it locates the checkout from the resolved script path, including through directory junctions. It reads the Git checkout's `.agents/skills` directly and reports paths to the matching `SKILL.md` files. It requires Python 3.11 or later with PyYAML. If the interpreter cannot import `yaml`, lookup also checks `~/.agents/find-local-skill-deps/yaml`. For isolated environments, provision PyYAML into that parent directory from a trusted distribution during setup. The finder never installs dependencies. Resolve the helper relative to this `SKILL.md` and run it from the original task working directory.

```powershell
python -X utf8 '<skill-dir>/scripts/find_local_skill.py' --name 'download-install-apk'
python -X utf8 '<skill-dir>/scripts/find_local_skill.py' --keywords 'Alfred' '日志' '失败'
```

Use `--name` for a skill name the user explicitly requested. For a workflow request, pass a few distinctive keywords, such as product, file type or failure mode. Check the returned descriptions to choose the closest fit. If no candidate fits, refine the terms once with new information. Chinese lists separated by 、 or ， are also accepted. Keep the result in the context of the original request.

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
