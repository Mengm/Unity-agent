# Protected branch rule configuration

Use `rule get` to inspect a complete protected-branch rule and `rule update` to
preview or submit a partial configuration update. Both require an explicit
`-R/--repo` or `--repo-id` and the exact numeric rule `--id`.

```bash
bytedcli --json codebase repo protected-branch rule get -R example-org/example-repo --id 123456
bytedcli codebase repo protected-branch rule update -R example-org/example-repo --id 123456 --input '{"bypass_access":"master"}'
bytedcli --json codebase repo protected-branch rule update --repo-id 12345 --id 123456 --input @./patch.json
cat patch.json | bytedcli --json codebase repo protected-branch rule update --repo-id 12345 --id 123456 --input -
# Only after explicit user confirmation of this exact target and preview:
bytedcli codebase repo protected-branch rule update --repo-id 12345 --id 123456 --input @./patch.json --yes
```

## Confirmation

Without `--yes`, update performs reads only and displays the full repository,
rule ID, branch pattern, matching branches, changes, and API payload. Show this
preview to the user and wait for explicit confirmation before rerunning the same
command with `--yes`. **Do not automatically rerun with `--yes`.** If the target
or JSON changes, preview and obtain confirmation again.

Messages are English in text and JSON modes. JSON previews include
`submitted: false`, `user_confirmation_required: true`, and
`safe_to_execute_automatically: false`. Unchanged configuration returns
`outcome: "no_op"` and sends no update, even with `--yes`.

`--yes` is the only execution flag; it does not technically prove a human
reviewed a previous invocation. Updates are read back and verified. Inspect an
uncertain write using `rule get`; never automatically retry or roll back. The
server does not expose an atomic conditional-version update.

The caller must be able to read the repository, protected rule, and branch
list; submitting also requires protected-branch write permission. Narrowly
scoped PAT or App credentials must cover these read operations as well as the
requested update. Existing Codebase authentication is reused.

## JSON input

`--input` accepts an inline JSON object, `@file` for UTF-8 JSON, or `-` for stdin.
Quote file paths containing spaces: `--input '@./sample directory/patch.json'`.
Bare file paths need the `@` prefix.

All public keys, including nested keys, use **snake_case**. Unspecified fields
are preserved. Arrays and nested configuration objects replace their entire
field; there is no implicit append, deep merge, or default insertion. Unknown
keys, null, read-only metadata, and repository/rule IDs inside JSON are rejected.

```json
{
  "create_access": "master",
  "merge_access": "developer",
  "push_access": "nobody",
  "force_push_access": "nobody",
  "delete_access": "master",
  "bypass_access": "master",
  "allow_code_owner_bypass": false
}
```

The six access fields accept `nobody`, `developer` (Developer or higher), or
`master` (Master or higher). The CLI translates them into API selectors. To
select personal users or groups, use ID arrays:
`{"bypass_access":{"users":["123456"],"groups":["234567"]}}`.
Empty selector objects are invalid; use `nobody`. Unrecognized server conditions
are preserved under read-only `raw_selectors`, never reclassified as a role.

| Configuration | Supported keys |
| --- | --- |
| Branch pattern | `name_pattern` |
| Access | `create_access`, `merge_access`, `push_access`, `force_push_access`, `delete_access`, `bypass_access` |
| Owner bypass | `allow_code_owner_bypass` |
| Review source and rules | `require_review`, `use_inherited_review_rules`, `review_ruleset_id`, `review_rules` |
| Approval behavior | `require_code_owner_review`, `allow_author_approval`, `prevent_commit_author_approval`, `approval_reset_level` |
| Merge requirements | `require_thread_resolution`, `require_check_run_pass`, `check_run_rules`, `require_work_item_link` |
| Merge queue | `require_merge_queue`, `merge_queue_setting` |

`approval_reset_level` accepts `not_allowed`, `allowed`, `encouraged`, or
`required`. These describe approval **reset** behavior, not the similarly named
"Always Approve" UI labels. Changes can affect existing merge requests.

## Nested configuration

Include only the settings the user intends to change:

```json
{
  "require_review": true,
  "use_inherited_review_rules": false,
  "review_rules": [
    {
      "name": "reviewer",
      "approvals_required": 1,
      "reviewer_selectors": [
        {
          "user_selector": { "user_type": "personal", "user_id": "123456" },
          "backup": false
        }
      ]
    }
  ],
  "require_code_owner_review": true,
  "allow_author_approval": false,
  "prevent_commit_author_approval": true,
  "require_thread_resolution": true,
  "require_check_run_pass": true,
  "check_run_rules": [
    { "name": "Required CI", "app_id": "234567", "check_run_name": "ci/test" }
  ],
  "require_merge_queue": true,
  "merge_queue_setting": {
    "merge_method": "merge_commit",
    "check_strategy": "all_green",
    "check_concurrency": 2,
    "check_timeout": 20
  }
}
```

Reviewers accept `user_selector`, `backup`, and optional `reason`. Review and
check-rule lists allow at most 200 entries. For repository review rules, set
`use_inherited_review_rules: true` and provide a `review_ruleset_id` from that
repository; preview resolves the selected ruleset without modifying it.

`merge_queue_setting` is a complete object. `merge_method` accepts `merge_commit`,
`merge_commit_with_semi_linear_history`, or `rebase_merge`. `check_strategy`
accepts `all_green` or `head_green`; `check_concurrency` is 1–20 and
`check_timeout` is 1–360 minutes.

An empty `app_id` and `check_run_name` selects all status checks, as shown by
`rule get`. A specific app with an empty check name selects all its checks.
Disabling review/check/queue enforcement preserves stored dependent settings.
`prevent_commit_author_approval` takes precedence over `allow_author_approval`.
