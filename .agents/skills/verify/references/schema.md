# Verify result schema (v1)

Every `verify` subcommand writes one JSON file at `<root>/<task>/<check-id>/result.json`.
`<root>` is the evidence root (default: nearest `.validation` directory found upward from the
current directory, or `VERIFY_ROOT`, or `--root <dir>`).

## Directory layout

```
<root>/
  <task-id>/
    candidate.json
    review.json            (optional; required by plans with require_review)
    report.json            (written by verify report)
    <check-id>/
      result.json
      logs/
        console.txt
        run.log
        results.xml        (EditMode / PlayMode NUnit results)
      artifacts/
```

Results must stay outside the code checkouts. Never write logs into a Perforce working copy.

## result.json fields

| Field | Meaning |
|---|---|
| `schema` | `verify-result-v1` |
| `check_id` | Unique check id inside the task |
| `type` | `native`, `editmode`, `playmode`, `build`, `log-assert`, `judge`, `process-clean`, ... |
| `candidate` | Candidate id from `candidate.json`, or `null` when the task has no candidate |
| `command` | Argv actually executed |
| `exit_code` | Process exit code, or `null` when not applicable |
| `status` | One of the statuses below |
| `human_reason` | Only for `NEEDS_HUMAN`: `visual`, `subjective`, `device`, `login`, `approval` |
| `human_request` | Only for `NEEDS_HUMAN`: one sentence, what the human must do and what resumes after |
| `evidence` | List of `{kind, path, detail}`; every item points at a real local file |
| `started_at`, `ended_at` | UTC ISO-8601 timestamps |
| `host` | `{hostname, workspace}` |
| `issues`, `assertions`, `totals`, ... | Type-specific extra fields |

## Statuses

| Status | Meaning | Exit code |
|---|---|---|
| `PASS` | Verified with evidence | 0 |
| `FAIL` | Ran and failed | 1 |
| `BLOCKED` | Environment or dependency unavailable; nothing was proven | 2 |
| `NOT_RUN` | Planned but never executed | 3 |
| `INCONCLUSIVE` | Ran but evidence cannot decide (missing xml, zero tests, timeout, missing candidate) | 3 |
| `NEEDS_HUMAN` | Requires a human; reason and request must be present | 3 |

Usage or configuration errors exit `4`.

## candidate.json

```json
{
  "schema": "verify-candidate-v1",
  "created_at": "2026-12-28T10:00:00+00:00",
  "repos": [
    {"vcs": "git", "path": "<repo root>"},
    {"vcs": "p4", "path": "<client root>"}
  ],
  "state": {
    "schema": "verify-candidate-v1",
    "repos": [
      {"vcs": "git", "path": "...", "head": "...", "diff_sha256": "...", "untracked": {"file": "sha256"}},
      {"vcs": "p4", "path": "...", "client": "...", "have_change": "...",
       "opened": [{"depot_file": "...", "client_file": "...", "action": "edit", "change": "...", "sha256": "..."}]}
    ]
  },
  "candidate_id": "sha256 of the canonical state JSON"
}
```

`verify candidate check` recomputes the state and compares `candidate_id`. `verify judge` treats
any mismatch or missing manifest as `INCONCLUSIVE`.

## plan.json (for verify judge)

```json
{
  "required": ["native-1", "editmode-1"],
  "optional": ["build-1"],
  "require_review": true
}
```

- Every required check must exist, have `status: PASS` and a nonempty `evidence` list.
- With `require_review: true`, `<task>/review.json` must exist with `author`, `verifier`
  (`verifier != author`), `verdict: "PASS"` and nonempty `evidence`.

## review.json

```json
{"author": "session-a", "verifier": "session-b", "verdict": "PASS",
 "evidence": [{"kind": "report", "path": "<file>", "detail": "independent rerun"}]}
```
