---
name: share-mr-review
description: Share a Codebase/GitLab merge request to a Feishu group and natively @mention a requested reviewer, with group-member resolution, optional confirmed bot invitation, idempotent sending, and post-send mention verification. Use when the user asks to 发 MR 到群里、@ 某人 review、邀请代码评审、share an MR for review, or repeat this workflow reliably on Windows.
---

# Share MR for Review

Send review invitations with `scripts/send_mr_review.mjs`. The script uses a structured Feishu `post` with a dedicated `at` node and verifies the saved message's `mentions` array.

## Required workflow

1. Read the available `lark-shared` and `lark-im` skills before any Feishu action.
2. Resolve these inputs:
   - MR URL and title.
   - Target `oc_...` chat ID.
   - Reviewer's exact group display name or `ou_...` open_id.
3. Confirm the recipient group, message content, and bot sending identity before sending, as required by `lark-im`.
4. Run the script without `--add-bot` first. This performs read-only identity/member checks, resolves the reviewer, and sends only if the Codex bot is already in the group.
5. If the script reports `bot_not_in_chat`, explain that adding the bot changes group membership. Obtain explicit user approval, then rerun with `--add-bot`.
6. Claim success only when the script returns `mention_verified: true`. Report the returned message ID and app link.

## Command

```powershell
node scripts/send_mr_review.mjs `
  --chat-id oc_xxx `
  --reviewer "Reviewer Display Name" `
  --mr-url "https://code.byted.org/group/project/merge_requests/123" `
  --mr-title "fix: concise MR title" `
  --details "修复问题摘要"
```

Pass `--reviewer-id ou_xxx` instead of `--reviewer` when the open_id is known. Pass `--dry-run` to resolve identities and preview the structured post without adding the bot or sending.

After explicit approval to add the bot:

```powershell
node scripts/send_mr_review.mjs <same arguments> --add-bot
```

## Reviewer resolution

- Prefer an exact group display-name match.
- If the user gives an alias or pinyin, inspect the returned group member names and map it only when unambiguous. For example, `baixiaolou` may refer to `白小楼`; verify membership before using it.
- If multiple members match or the mapping is uncertain, ask the user rather than mentioning the wrong person.

## Guardrails

- Never use inline `<at user_id="...">` through a shell argument. Windows argument handling can strip quotes and turn it into visible text instead of a mention.
- Never silently add the bot to a group. `--add-bot` is allowed only after explicit approval in the current conversation.
- Never fall back to `--as user` sending when `im:message.send_as_user` is unavailable. Add the bot with approval or ask the user to send manually.
- Never auto-recall a malformed message. Ask for explicit approval, then use the `lark-im` recall flow.
- Do not report a successful @ based only on the send response. Require `mentions[].id` to equal the resolved reviewer open_id.

## Failure handling

- Missing user authorization: follow `lark-shared` minimal-scope authorization guidance.
- Bot cannot be added: report the exact Feishu error and ask a group owner/admin to add the Codex bot manually.
- Reviewer not found: show concise candidate names and request the exact display name or open_id.
- Message sent but mention verification fails: report the message ID, do not resend repeatedly, and ask before recalling it.
