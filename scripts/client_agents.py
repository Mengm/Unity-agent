"""Native Gemini CLI and Antigravity adapters for the shared Unity roles."""

from pathlib import Path

import yaml

import squad_release

ROOT = Path(__file__).resolve().parents[1]
SPECIAL = ROOT / ".agents/agents/antigravity"
READ = ["read_file", "list_dir", "find_by_name", "grep_search"]


def specialists(document):
    if {p.stem for p in SPECIAL.glob("*.md")} != set(squad_release.SPECIALISTS):
        raise ValueError("Expected exactly the two ACP roles")
    for name in squad_release.SPECIALISTS:
        path = SPECIAL / (name + ".md")
        meta, body = document(path)
        if (meta.get("name") != name or not body or meta.get("commandExecutionPolicy") != "off"
                or meta.get("tools") != READ or not meta.get("subagent") or not meta.get("mainAgent")
                or meta.get("skills") != ["skills/" + s for s in squad_release.SPECIALISTS[name]]):
            raise ValueError(f"Invalid read-only ACP role or skill bindings: {path}")
        yield ROOT / "antigravity/agents" / path.name, path.read_text(encoding="utf-8-sig")


def render(meta, body, client, marker, instructions):
    fields = {"name": meta["name"], "description": meta["description"], "model": "inherit"}
    if client == "antigravity":
        fields.update(mainAgent=True, subagent=True, tools=READ.copy())
        if meta["name"] == "unity_architect":
            fields["commandExecutionPolicy"] = "off"
        else:
            fields["tools"].extend(["run_command", "edit_file", "write_file"])
    elif meta["name"] == "unity_architect":
        fields["tools"] = ["read_file", "list_directory", "glob", "grep_search"]
    prompt = instructions(meta, body, client, False, False)
    header = yaml.safe_dump(fields, allow_unicode=True, sort_keys=False, width=1000)
    return f"---\n{marker}\n{header}---\n\n{prompt}\n"
