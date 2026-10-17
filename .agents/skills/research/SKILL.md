---
name: research
description: Investigate a question against high-trust primary sources and capture the findings in the configured external research store. Use when the user wants a topic researched, docs or API facts gathered, or reading legwork delegated to a background agent.
---

Spin up a **background agent** to do the research, so you keep working while it reads.

For a Git project, follow [External Project Artifacts](../PROJECT-ARTIFACTS.md), resolve the `research` root, and save under `<research-root>/<feature>/`. A missing project configuration is a blocker; do not fall back to the repository.

Its job:

1. Investigate the question against **primary sources** — official docs, source code, specs, first-party APIs — not a secondary write-up of them. Follow every claim back to the source that owns it.
2. Write the findings to a single Markdown file, citing each claim's source.
3. Save it below the resolved external feature root and report the absolute path.
