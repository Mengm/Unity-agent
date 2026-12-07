---
name: externalize-feature-learning
description: Use when feature design or implementation work produced reusable understanding about requirements, architecture, integration points, or constraints that future sessions should retain
user_invocable: true
---

# Externalize Feature Learning

Turn feature-development understanding into reusable written knowledge instead of leaving it implicit in the session.

## When to Use

Use after a meaningful feature design, implementation, or integration pass when the agent has learned things that a future session should not have to rediscover.

Do not use for raw progress updates alone. This skill is for extracted feature knowledge.

## Required Output

Externalize these seven items:

1. `Confirmed requirements`
2. `Chosen design and why`
3. `Key integration points`
4. `Important invariants and constraints`
5. `Ruled-out or deferred options`
6. `Evidence path`
7. `Next milestone`

## Writing Rules

- `Confirmed requirements`: only requirements that are explicit in user intent, design docs, code, or verified implementation behavior
- `Chosen design and why`: describe the current architecture direction and the reason it won over alternatives
- `Key integration points`: identify modules, files, APIs, ownership boundaries, and side-effect paths the feature depends on
- `Important invariants and constraints`: record thread, lifecycle, ordering, performance, compatibility, or state-synchronization rules
- `Ruled-out or deferred options`: list options consciously excluded, delayed, or kept out of scope
- `Evidence path`: list the files, symbols, commands, tests, and docs that support the current understanding
- `Next milestone`: name the next concrete implementation or verification step

## Persistence

If the result should survive the session:

- write immediate baton-passing into `docs/agent-memory/handoffs/`
- write deeper feature summaries into `docs/agent-memory/sessions/`
- write stable recurring facts into `docs/agent-memory/known-traps.md`
- write long-lived feature or architecture choices into `docs/agent-memory/decisions/`
- if the feature work is specific to one module, write it into `docs/agent-memory/modules/<ModuleName>/` instead of the top-level files

## Prompt Template

Use this structure:

```text
Confirmed requirements
- ...

Chosen design and why
- ...

Key integration points
- ...

Important invariants and constraints
- ...

Ruled-out or deferred options
- ...

Evidence path
- ...

Next milestone
- ...
```
