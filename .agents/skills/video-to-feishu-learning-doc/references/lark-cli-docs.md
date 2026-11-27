# Lark CLI Docs Publishing

This skill assumes `lark-cli` is installed and authenticated.

## Health Check

```bash
lark-cli doctor
```

## Create a New Document

```bash
lark-cli docs +create --title "My Title" --markdown @notes.md
```

## Update an Existing Document

```bash
lark-cli docs +update --doc "https://example.feishu.cn/docx/..." --mode replace_all --new-title "My Title" --markdown @notes.md
```

## Fetch a Document

```bash
lark-cli docs +fetch --doc "https://example.feishu.cn/docx/..."
```

## Notes

- Keep the local Markdown file even after publishing.
- Prefer `replace_all` for deterministic updates.
- If a publish fails, keep the local file path and error output in the final report.
