# External Project Artifacts

Use this protocol before a Matt workflow reads or writes project-scoped Markdown. It applies to specs, tickets, maps, CONTEXT files, ADRs, research, handoffs, questionnaires, triage knowledge, and scheduler state.

## Resolve the project

1. Determine the current Git repository root and normalized `origin` remote.
2. Run `scripts/resolve-project-artifacts.ps1` for the required artifact kind.
3. Read the returned project configuration and any referenced tracker, labels, or domain instructions.
4. Treat a missing or ambiguous project match, missing `external-only` policy, missing root, or repository-contained root as a hard blocker. Do not fall back to the repository.

When there is no Git repository, only transient handoffs and questionnaires may use the operating-system temporary directory. Other stateful workflows require project setup.

## Artifact roots

| Kind | Content |
|---|---|
| `tracker` | specs, tickets, wayfinder maps, ticket comments, orchestrator state |
| `domain` | CONTEXT files, ADRs, rejected-feature knowledge |
| `research` | cited research reports |
| `handoff` | handoffs and questionnaires |

Feature-scoped tracker, research, and handoff artifacts live at `<root>/<feature>/`. Feature-scoped domain artifacts live at `<domain-root>/features/<feature>/`.

## Write guard

Before writing, capture `git status --porcelain=v1 --untracked-files=all -- '*.md' '*.md.meta'`. Resolve the destination to an absolute path and confirm it is below the returned external root.

After writing, capture the same status again. The before and after output must be identical. If it changed, stop and report the repository Markdown paths; do not stage or commit them.

This guard covers Matt workflow artifacts. It does not redefine an implementation ticket that explicitly requires changing an existing, human-maintained repository document.
