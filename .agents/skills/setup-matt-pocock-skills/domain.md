# External Domain Docs

Domain root: `<absolute-external-domain-root>`.

Agent-maintained domain documentation lives below the domain root, outside the Git repository.

## Before exploring

- Read `<domain-root>/CONTEXT-MAP.md` when it exists and follow relevant context pointers.
- Otherwise read `<domain-root>/CONTEXT.md` when it exists.
- Read relevant ADRs below `<domain-root>/adr/` and feature-specific `adr/` directories.
- Proceed silently when files do not exist; create them lazily through `/domain-modeling`.

## Layout

Single context:

```text
<domain-root>/
|-- CONTEXT.md
`-- adr/
```

Multiple contexts:

```text
<domain-root>/
|-- CONTEXT-MAP.md
|-- adr/
`-- features/
    `-- <context>/
        |-- CONTEXT.md
        `-- adr/
```

Use the glossary's canonical vocabulary and explicitly flag output that contradicts an ADR.
