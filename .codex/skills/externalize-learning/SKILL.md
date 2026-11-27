---
name: externalize-learning
description: Use when a code-reading, debugging, or investigation pass produced important understanding that should be written down for future sessions
user_invocable: true
---

# Externalize Learning

Turn investigation results into reusable written knowledge instead of leaving them implicit in the session.

## When to Use

Use after a meaningful pass through code, logs, tests, or tool output when the agent has learned something that a future session should not have to rediscover.

Do not use for raw status updates alone. This skill is for extracted understanding.

## Required Output

Externalize these five items:

1. `Confirmed facts`
2. `Ruled-out paths`
3. `Current strongest hypothesis`
4. `Evidence path`
5. `Next probe`

## Writing Rules

- `Confirmed facts`: only statements directly supported by code, command output, or tests
- `Ruled-out paths`: theories or interpretations that no longer fit the evidence
- `Current strongest hypothesis`: the best current explanation, explicitly labeled as a hypothesis until verified
- `Evidence path`: the files, symbols, commands, and outputs that support the current understanding
- `Next probe`: the smallest next action that can confirm or falsify the hypothesis

## Persistence

If the result should survive the session:

- write immediate baton-passing into `docs/agent-memory/handoffs/`
- write deeper investigation summaries into `docs/agent-memory/sessions/`
- write stable recurring facts into `docs/agent-memory/known-traps.md`
- write long-lived choices into `docs/agent-memory/decisions/`
- if the learning is specific to one module, write it into `docs/agent-memory/modules/<ModuleName>/` instead of the top-level files

## Prompt Template

Use this structure:

```text
Confirmed facts
- ...

Ruled-out paths
- ...

Current strongest hypothesis
- ...

Evidence path
- ...

Next probe
- ...
```
