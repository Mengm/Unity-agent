# Global Agent Rules

## Default Browser: ego-browser (ego-lite)

- For all web browsing, inspecting web pages or web apps (especially internal / SSO-authenticated sites like JN Workflow / Alfred, Jenkins, Codebase, Lark/Feishu, etc.), downloading logs, taking page screenshots, or browser automation, **use `ego-browser` (ego-lite) by default** instead of the built-in `browser` subagent.
- Before the first `ego-browser` task in a conversation (or after compaction), read `C:\Users\Admin\.agents\skills\ego-browser\SKILL.md` and run `ego-browser skill`, then follow its usage guide (on Windows PowerShell, write UTF-8 `.mjs` scripts and run `ego-browser nodejs -e "await import('file:///...')"`).
- Always close finished task spaces with `await task.finish({ keep: [] })` when a goal is done unless the user asked to keep tabs open.
- Only fall back to the built-in `browser` subagent if the user explicitly asks for it or `ego-browser` is unavailable.
