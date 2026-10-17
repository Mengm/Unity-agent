---
name: find-skills
description: Helps users discover and install agent skills from both internal (company) and external (open-source) registries when they ask questions like "how do I do X", "find a skill for X", "is there a skill that can...", or express interest in extending capabilities. This skill should be used when the user is looking for functionality that might exist as an installable skill.
---

# Find Skills

This skill helps you discover and install skills from both the **internal company registry** and the **external open-source ecosystem**. Results are combined with internal skills listed first, then external skills, each clearly labeled.

## When to Use This Skill

Use this skill when the user:

- Asks "how do I do X" where X might be a common task with an existing skill
- Says "find a skill for X" or "is there a skill for X"
- Asks "can you do X" where X is a specialized capability
- Expresses interest in extending agent capabilities
- Wants to search for tools, templates, or workflows
- Mentions they wish they had help with a specific domain (design, testing, deployment, etc.)

## Two Skill Registries

Skills can be discovered from two sources:

| Registry | URL | Description |
|----------|-----|-------------|
| **Internal** | `skills.byted.org` | Company-internal skills. Requires authentication via `npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest login`. |
| **External** | `skills.sh` | Public open-source skills ecosystem. No authentication required. |

By default, the CLI searches **both registries** and returns combined results with internal skills first.

## What is the AgentBuddy CLI?

The AgentBuddy CLI (`npx -y agentbuddy@latest`) is the package manager for agent skills. It supports both internal and external registries.

**Key commands:**

- `npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest skill find [keywords]` - Search for skills across both registries (use `-y` flag in non-interactive/agent mode)
- `npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest skill find [keywords] --source internal` - Search only the internal registry
- `npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest skill find [keywords] --source external` - Search only the external registry
- `npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest skill add <package>` - Install a skill from any source
- `npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest check` - Check for skill updates
- `npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest update` - Update all installed skills
- `npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest login` - Authenticate for internal registry access

**Browse skills at:**
- Internal: https://skills.bytedance.net/
- External: https://skills.sh/

## How to Help Users Find Skills

### Step 1: Extract Search Keywords (CRITICAL)

The internal search API only supports **traditional keyword search** — it does NOT understand natural language or semantic queries. Before running the find command, you MUST convert the user's intent into concise, space-separated keywords.

**Keyword extraction rules:**
1. Remove filler words (how, do, I, can, you, help, me, want, need, etc.)
2. Keep domain-specific terms (react, go, kafka, docker, kubernetes, etc.)
3. Keep action verbs that describe the task (deploy, test, monitor, review, lint, etc.)
4. Split keywords only on spaces — do NOT split on hyphens or underscores. A hyphen/underscore-joined token (e.g. `find-skills`, `react-best-practices`, `ci_cd`) may be an exact skill name, so keep it intact as a single keyword. Other connectors such as slashes (`/`) are NOT preserved — treat them as separators (e.g. `CI/CD` → `ci cd`).
5. Strip punctuation (commas, periods, etc.), trim leading/trailing whitespace, and collapse repeated spaces into one.
6. Aim for 2-4 keywords for best results

**Conversion examples:**

| User says | Keywords to use |
|-----------|-----------------|
| "How do I make my React app faster?" | `react performance` |
| "Can you help me with PR reviews and code quality?" | `pr review` |
| "I need to deploy my service to the internal cloud" | `deploy cloud` |
| "Help me write unit tests for Go services" | `go unit test` |
| "Is there a tool for monitoring Kafka topics?" | `kafka monitor` |
| "I want to set up CI/CD pipelines" | `ci cd pipeline` |
| "Can you help me with database migrations?" | `database migration` |
| "Is the find-skills skill installed?" | `find-skills` |

### Step 2: Search for Skills

Run the find command with the extracted keywords:

```bash
npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest skill find [keywords] -y
```

The `-y` flag enables non-interactive mode (required when running from an agent).

For example:

- User asks "how do I make my React app faster?" → `npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest skill find react performance -y`
- User asks "can you help me with PR reviews?" → `npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest skill find pr review -y`
- User asks "I need to create a changelog" → `npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest skill find changelog -y`

If you want to search only one registry:

```bash
npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest skill find [keywords] --source internal -y
npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest skill find [keywords] --source external -y
```

### Step 3: Interpret the Results

The CLI output groups results under two headers:

```
INTERNAL SKILLS
internal-group@skill-name    12 installs

EXTERNAL SKILLS
owner/repo@skill-name    185K installs
└ https://skills.sh/owner/repo/skill-name
```

- **Internal skills** show as `<source>@<name>` with star/install counts. These are hosted on `skills.byted.org`.
- **External skills** show as `<owner/repo>@<name>` with install counts and a `skills.sh` link for more info.

### Step 4: Verify Quality Before Recommending

**Do not recommend a skill based solely on search results.** Always verify:

1. **Install/star count** — Prefer skills with higher adoption. Be cautious with very low counts.
2. **Source reputation** — For external skills, official sources (`vercel-labs`, `anthropics`, `microsoft`) are more trustworthy. For internal skills, check the group/team ownership.
3. **Relevance** — Make sure the skill actually matches what the user needs, not just keyword overlap.

### Step 5: Present Options to the User

When you find relevant skills, present them clearly with the source labeled:

```
I found skills that might help!

**[Internal]** "byteconf-knowledge" — ByteConf configuration management for Go services
  Source: skills.byted.org/ttarch/byteconf-knowledge
  To install: npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest skill add skills.byted.org/ttarch/byteconf-knowledge -g -y

**[External]** "react-best-practices" — React and Next.js performance optimization from Vercel Engineering (185K installs)
  Source: vercel-labs/agent-skills
  To install: npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest skill add vercel-labs/agent-skills@react-best-practices -g -y
  Learn more: https://skills.sh/vercel-labs/agent-skills/react-best-practices
```

Always clearly mark each skill as **[Internal]** or **[External]** so the user knows the source.

### Step 6: Offer to Install

If the user wants to proceed, install the skill for them:

**For internal skills:**

```bash
npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest skill add skills.byted.org/<group>/<name> -g -y
```

**For external skills:**

```bash
npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest skill add <owner/repo@skill> -g -y
```

The `-g` flag installs globally (user-level) and `-y` skips confirmation prompts.

## Common Skill Categories

When searching, consider these common categories:

| Category        | Example Keywords                         |
| --------------- | ---------------------------------------- |
| Web Development | react, nextjs, typescript, css, tailwind |
| Testing         | testing, jest, playwright, e2e           |
| DevOps          | deploy, docker, kubernetes, ci cd        |
| Documentation   | docs, readme, changelog, api docs        |
| Code Quality    | review, lint, refactor, best practices   |
| Design          | ui, ux, design system, accessibility     |
| Productivity    | workflow, automation, git                |
| Data            | kafka, redis, mysql, database            |
| Monitoring      | monitor, alert, log, metrics             |

## Tips for Effective Searches

1. **Use specific keywords**: "react testing" is better than just "testing"
2. **Try alternative terms**: If "deploy" doesn't work, try "deployment" or "ci cd"
3. **Broaden or narrow**: If no results, try fewer/broader keywords. If too many results, add more specific terms.
4. **Use `--source` to filter**: `--source internal` to search only company skills, `--source external` for open-source only.
5. **For internal skills**: Use terms that match package names or descriptions in the internal registry.
6. **Try multiple searches**: If the first keyword set doesn't yield good results, try different keyword combinations.

## When No Skills Are Found

If no relevant skills exist:

1. If searching both sources returned nothing, try different keyword combinations
2. If internal results are empty, check if the user is authenticated: `npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest login`
3. Acknowledge that no existing skill was found
4. Offer to help with the task directly using your general capabilities
5. Suggest the user could create their own skill with `npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest skill init`

Example:

```
I searched for skills related to "xyz" across both internal and external registries
but didn't find any matches.

A few things to try:
- Make sure you're authenticated for internal skills: npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest login
- Try different keywords (e.g., "abc" instead of "xyz")

I can still help you with this task directly! Would you like me to proceed?

If this is something your team does often, you could create your own skill:
npm_config_registry="https://bnpm.byted.org" npx -y agentbuddy@latest skill init my-xyz-skill
```
