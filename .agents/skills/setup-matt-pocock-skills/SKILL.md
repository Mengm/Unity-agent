---
name: setup-matt-pocock-skills
description: Configure a Git project for Matt engineering skills using an external-only artifact store, project registry entry, tracker vocabulary, and domain layout.
disable-model-invocation: true
---

# Setup Matt Pocock's Skills

Configure Matt workflows without writing Agent-generated Markdown into the Git repository. Follow [External Project Artifacts](../PROJECT-ARTIFACTS.md); this setup creates the configuration that its resolver consumes.

## Output

For project key `<project-key>`, create or update:

```text
<user-profile>/.codex/projects/registry.md
<user-profile>/.codex/projects/<project-key>/project.md
<user-profile>/.codex/projects/<project-key>/agents/issue-tracker.md
<user-profile>/.codex/projects/<project-key>/agents/triage-labels.md
<user-profile>/.codex/projects/<project-key>/agents/domain.md
<user-profile>/.codex/projects/<project-key>/domain/
<user-profile>/.codex/projects/<project-key>/research/
<user-profile>/.codex/projects/<project-key>/handoffs/
<user-profile>/.codex/trackers/<project-key>/
```

The repository remains unchanged.

## Process

### 1. Identify the project

1. Resolve the Git repository root and `origin` remote.
2. Normalize SSH and HTTPS forms to `host/namespace/repository` without `.git`.
3. Derive a stable lowercase project key from the namespace and repository name.
4. Read the existing project registry and reject ambiguous remote matches.

A repository without an `origin` requires an explicit root-path matcher from the user. Never guess identity from the directory name alone.

### 2. Explore existing configuration

Read existing registry entries and external project files before proposing changes. Inspect repository Markdown only as migration input; do not edit or create it. Detect an existing external tracker, domain root, triage vocabulary, and any repository-local Agent artifacts that should be migrated.

### 3. Select the tracker

Recommend the tracker implied by the remote when GitHub or GitLab is present. Otherwise recommend external local Markdown:

- **GitHub** — issues use GitHub Issues.
- **GitLab** — issues use GitLab Issues.
- **External local Markdown** — specs, maps, and tickets use `<user-profile>/.codex/trackers/<project-key>/`.
- **Other** — record the user's tracker workflow in the external issue-tracker configuration.

When `triage` is installed, default its five canonical roles to `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, and `wontfix`; collect overrides only when the user requests them.

### 4. Select the domain layout

Default to one external context: `<domain-root>/CONTEXT.md` plus `<domain-root>/adr/`. For a genuine multi-context project, use `<domain-root>/CONTEXT-MAP.md` with contexts below `<domain-root>/features/<context>/`.

### 5. Draft and confirm

Show the registry row, `project.md`, and external `agents/*.md` contents before writing. Include this required policy block in `project.md`:

```markdown
## Agent artifact policy

- Markdown policy: `external-only`
- Tracker root: `<absolute-external-tracker-root>`
- Domain root: `<absolute-external-domain-root>`
- Research root: `<absolute-external-research-root>`
- Handoff root: `<absolute-external-handoff-root>`
```

Every configured root must be absolute and outside the repository.

### 6. Write externally

Create or update the registry row and external project files. Use these templates as starting points:

- [issue-tracker-github.md](./issue-tracker-github.md)
- [issue-tracker-gitlab.md](./issue-tracker-gitlab.md)
- [issue-tracker-local.md](./issue-tracker-local.md)
- [triage-labels.md](./triage-labels.md)
- [domain.md](./domain.md)

Do not add an Agent-skills block to repository `AGENTS.md` or `CLAUDE.md`. Personal project discovery is owned by the registry.

### 7. Verify

Run `../scripts/resolve-project-artifacts.ps1` for `tracker`, `domain`, `research`, and `handoff`. Each command must resolve one project and return an external root. Confirm the repository Markdown status is unchanged from before setup.

Report the project key, configuration path, artifact roots, and any repository-local artifacts that remain to be migrated.
