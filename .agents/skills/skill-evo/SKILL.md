---
name: skill-evo
description: "Runs Skill Evo evaluation on any `SKILL.md` or `AGENTS.md` to support iterative prompt improvement."
disable-model-invocation: true
argument-hint: "<target-name> [--mode full]"
---

# /skill-evo

Wrap the Skill Evo runtime so any candidate `SKILL.md` or `AGENTS.md` from any repo can be scored end-to-end: pick a run name → restart the SSR dashboard → execute `SKILL_EVO_AGENT_BACKEND=auto evaluate_skill.py --mode full` → open the dashboard at the right URL.

Default parameters are `SKILL_EVO_AGENT_BACKEND=auto` + `--mode full`, and by default do not pass `--maxworkers`. `--mode full` runs a real Claude/Codex agent rollout per case marked `eval_mode: "agent"`, then judges the transcript. Use `--mode judge-only` (or set every case to `eval_mode: "judge"`) for the cheaper doc-only path that costs only judge LLM tokens.

This skill talks to the runtime at `~/.skill-evo/runtime/`. The runtime itself lives at `git@code.byted.org:flow/agent-specific-foundations.git` under `packages/skill-evo-runtime/`. `install.sh` keeps a sparse-checkout mirror at `~/.skill-evo/.repo/` and rsyncs the subtree's `runtime/` into `~/.skill-evo/runtime/` whenever the upstream `VERSION` file moves.

## Usage

```
/skill-evo                                 # guided: ask for target name, list existing runs
/skill-evo <target-name>                   # use ~/.skill-evo/data/runs/<target-name>-eval/{eval_set.jsonl,judge_config.json}
/skill-evo /abs/path/to/AGENTS.md          # derive a stable unique target-name from the repo-relative path
/skill-evo <target-name> --cases id1 id2   # only score selected case ids
/skill-evo <target-name> --mode full       # also run agent rollout via Claude or Codex (slow + expensive)
/skill-evo --ui-only                       # just launch the dashboard
/skill-evo --ui-only <target-name>         # launch dashboard and deep-link to that run
/skill-evo --install                       # explicitly run bootstrap/update check (normal runs do this automatically)
/skill-evo --install --sync <repo-root>    # bootstrap from local runtime checkout via symlink (debug mode); <repo-root> is REQUIRED, must contain packages/skill-evo-runtime/
```

## What you must do when invoked

Follow the steps in order. Do not skip steps. If a step fails, stop and report — do not paper over with fallbacks.

### Step 1 — Bootstrap

Always check for runtime updates before resolving the target run. The default
bootstrap path is idempotent: `install.sh` fetches the sparse-checkout mirror,
compares the remote `packages/skill-evo-runtime/VERSION` with
`~/.skill-evo/VERSION`, and only replaces `~/.skill-evo/runtime/` when the
version differs.

Run one of these before Step 2:

```bash
bash "$(dirname "${BASH_SOURCE[0]:-$0}")/install.sh"                                # default: pull from git, rsync only when VERSION changed
bash "$(dirname "${BASH_SOURCE[0]:-$0}")/install.sh" --sync /abs/path/to/repo-root  # symlink local checkout
```

Only use the `--sync` form when the user explicitly passed `--install --sync
<repo-root>`. For normal `/skill-evo ...`, `/skill-evo --ui-only`, and
`/skill-evo --install` invocations, run the default form so a newer remote
runtime is detected and installed automatically.

(If invoked from a Claude session where `BASH_SOURCE` is empty, resolve the skill dir from the symlinked path the user invoked, typically `.agents/skills/skill-evo/install.sh`.)

**`--sync` mode** points `~/.skill-evo/runtime` at a symlink of the local working copy. PATH rules:

- The `<repo-root>` after `--sync` is **REQUIRED**. There is no env var fallback and no default — if the user passes `--install --sync` without a path, do NOT call `install.sh`; ask the user to supply the local runtime repo root explicitly.
- The path must be the **outer repo root**, i.e. the directory whose `packages/skill-evo-runtime/` subtree contains `VERSION`, `requirements.txt`, and `runtime/`. `install.sh` always appends `packages/skill-evo-runtime/` internally; do NOT pass the subtree dir directly (it will be rejected).
- When parsing `/skill-evo --install --sync <path>`, treat `<path>` as the local-runtime path argument (NOT a target-name) and forward it verbatim to `install.sh`. Stop parsing target-name tokens after `--sync` until you hit the next `--flag` or end-of-args.

Edits to local Python land in `~/.skill-evo/runtime` immediately — use for debugging runtime changes before pushing. Re-running without `--sync` later replaces the symlink with a fresh rsync from git.

If `install.sh` fails, surface the diagnostic message verbatim. Common failures:

- `python3.13 not found` → tell user `brew install python@3.13`
- `runtime source not found` → upstream subtree shape changed; inspect `~/.skill-evo/.repo/packages/skill-evo-runtime/` (or delete `~/.skill-evo/.repo/` and re-run `--install` to re-clone)
- `--sync requested but local path not found` → user passed `--sync` but local checkout missing; ask them to clone the repo or set `SKILL_EVO_RUNTIME_LOCAL_PATH`

### Step 2 — Resolve target run

Resolve `<target-name>` (the canonical eval run id, without the `-eval` suffix that's appended on disk):

**Case A — user supplied a candidate `SKILL.md` / `AGENTS.md` path:**

Derive the canonical target-name from the repo-relative candidate path before looking up the run dir. Do not use only the basename: many repos contain multiple `AGENTS.md` files, and `AGENTS-eval` would collide.

```bash
python3 "$(dirname "${BASH_SOURCE[0]:-$0}")/derive_target_name.py" /abs/path/to/AGENTS.md
```

The helper returns a stable, URL-safe id like `packages-alpha-agents-a1b2c3d4`. It uses:

- a slug of the repo-relative parent path + filename stem
- an 8-character SHA-1 hash of the repo-relative path
- the existing 128-character run-name limit

If the runtime source is being invoked from a copied/symlinked skill directory and `BASH_SOURCE` is unavailable, resolve the helper next to `install.sh` in the `skill-evo` skill directory. If you already know the repo root, pass it explicitly to keep the id machine-independent:

```bash
python3 /path/to/skill-evo/derive_target_name.py /abs/path/to/AGENTS.md --repo-root /abs/path/to/repo
```

Use the helper output as `<target-name>` for all subsequent steps, including dashboard deep links and `$RUN_DIR`.

**Case B — user supplied `<target-name>`:**

Check both files exist under `~/.skill-evo/data/runs/<target-name>-eval/`:

- `eval_set.jsonl`
- `judge_config.json`

If either is missing, stop and list what's available:

```bash
ls -1 "$HOME/.skill-evo/data/runs/" 2>/dev/null | sed 's/-eval$//'
```

Ask the user to pick from that list or create a new run dir first.

**Case C — no target-name (guided mode):**

Show the user the list of existing runs (same `ls` command above). Two options:

- Pick an existing one → re-run with `<target-name>`
- Create a new run → ask user for eval_set path + judge_config path, then propose copying them into `~/.skill-evo/data/runs/<name>-eval/` and validating schema below before proceeding.

**Schema validation** (only when creating a new run dir):

For `eval_set.jsonl` (each line):

- required: `id`, `prompt`
- recommended: `expected.completion_criteria[]`, `category`, `difficulty`, `eval_mode` (`"agent"` to drive a real CLI rollout, `"judge"` to keep doc-only — default `"judge"`), `eval_config.timeout_seconds` (default 60, raise to 300-600 for agent mode), `eval_config.max_turns` (default 1, raise to 10-20 for agent mode)

For `judge_config.json` (top level):

- required: `target_name`, `dimensions[]` (each with `name`, `weight`, `description`)
- recommended: `related_files{}`, `judge_prompt_template`, `score_anchors`

If schema is invalid, stop and tell the user exactly which field is missing — do not auto-fix.

**Eval set confirmation gate (mandatory before Step 3):**

Whenever a new `eval_set.jsonl` has just been generated, copied, or modified in this session, you MUST render it as a Markdown table and pause for explicit user confirmation. Do NOT proceed to Step 3 until the user approves.

Table columns (one row per JSONL line, in file order):

| #   | id  | mode | category | difficulty | prompt | completion_criteria |
| --- | --- | ---- | -------- | ---------- | ------ | ------------------- |

Rules:

- Use the file order — do not reorder or filter.
- Show `mode` as `agent` when `eval_mode == "agent"`; otherwise show `judge-only` (including missing or `"judge"` values). This lets the user confirm which cases will trigger real agent rollouts under `--mode full`.
- Truncate `prompt` to ~200 chars with a trailing `…` if longer; keep newlines as `␤` so the row stays one line.
- Join `expected.completion_criteria[]` with `; `; show `—` if absent.
- If the eval set has >15 cases, show the first 15 plus a final row `… (+N more)` and offer to print the rest on request.
- After the table, ask exactly: **"以上 eval_set 是否符合预期？回复『确认』继续，或指出需要修改的条目。"**

Only after the user replies with an affirmative confirmation (e.g. 确认 / 继续 / yes / looks good) may you move on to Step 3. If the user requests edits, apply them, rewrite the file, and re-render the table for another confirmation pass. Skip this gate only when the user is rerunning an already-confirmed run dir without any changes to `eval_set.jsonl`.

### Step 3 — (Re)start the dashboard (BEFORE running the eval)

The dashboard must be visible to the user **during** the run, not only after — otherwise they're staring at a terminal while judges work. **Every eval run must start a fresh dashboard server** so it picks up the latest `report.json` index and avoids stale state from prior sessions.

```bash
# Kill any uvicorn holding 8765/8766/8767 so launch_ui.sh starts a NEW process
lsof -ti :8765 -i :8766 -i :8767 2>/dev/null | xargs -r kill 2>/dev/null
sleep 1
bash "$SKILL_EVO_HOME/runtime/ui/launch_ui.sh" <target-name>
```

Why force-restart: `launch_ui.sh` will otherwise reuse a healthy 8765 server (prints `[launch_ui] reusing existing server on 8765`), and that stale server may have an outdated run index or browser-cached SSR templates. The kill step ensures the launcher follows its "start new uvicorn" branch.

The launcher already handles:

- port probing: 8765 → 8766 → 8767
- auto-opening the browser to `/runs/<target-name>-eval`
- backgrounding uvicorn via nohup, log at `$SKILL_EVO_HOME/runtime/ui/log/uvicorn-<PORT>.log`

Do not start uvicorn yourself — always go through `launch_ui.sh`. After it returns, print the resolved URL (e.g. `http://localhost:8765/runs/<target-name>-eval`) on a single line so the user can re-open the tab if it didn't auto-focus. Tell the user explicitly: **"Dashboard 已重启，评估开始后请刷新该页面查看实时进度。"**

If `--ui-only` was passed, stop here.

**Diagnostics:**

- All three ports busy after kill → some process held them too briefly; rerun the kill + sleep block
- Server starts but `/api/health` never returns 200 within 10s → tail the uvicorn log and surface the error

### Step 4 — Run the evaluation

Skip this step entirely if `--ui-only` was passed.

```bash
SKILL_EVO_HOME="${SKILL_EVO_HOME:-$HOME/.skill-evo}"
RUN_DIR="$SKILL_EVO_HOME/data/runs/<target-name>-eval"

SKILL_EVO_AGENT_BACKEND="${SKILL_EVO_AGENT_BACKEND:-auto}" \
"$SKILL_EVO_HOME/.venv/bin/python3" "$SKILL_EVO_HOME/runtime/evaluate_skill.py" \
  --config "$RUN_DIR/judge_config.json" \
  --eval-set "$RUN_DIR/eval_set.jsonl" \
  --output "$RUN_DIR" \
  --mode full \
  [--cases <id1> <id2> ...] \
  [--candidate <path>]            # optional: harness candidate snapshot for the GEPA optimizer loop
```

`SKILL_EVO_AGENT_BACKEND=auto` and `--mode full` are the defaults, and by default do not pass `--maxworkers`. Each case whose `eval_mode == "agent"` triggers a real Claude/Codex CLI rollout (plan-only/read-only by default; see Agent backend section). Cases with `eval_mode == "judge"` still run the doc-only path even under `--mode full`. To skip ALL agent rollouts for a fast doc-only regression, add `--mode judge-only`.

`<target-name>` is the name resolved in Step 2. The runtime writes/overwrites `report.json` in place; existing `iterations/` subdirs from past optimizer runs are preserved.

**During execution:** do NOT stream the full stdout. Tail only the last 20 lines if the user wants progress. Remind the user once that the dashboard tab opened in Step 3 will reflect the latest `report.json` on refresh.

**On success:** read `$RUN_DIR/report.json` and print a summary (do NOT dump the full file):

- `aggregate.overall_score` (one number, 0.0–1.0)
- `aggregate.by_dimension` — for each dim: `name: mean ± std (n=<count>)`
- `aggregate.worst_cases[]` — top 3, format: `<case_id> (score=<weighted_score>) — <category>`
- `aggregate.improvement_suggestions[]` if present — first 5 lines only

**Pass verdict (agent mode only):** when the run is `--mode full` AND any case has `eval_mode: "agent"`, print one verdict line based on `aggregate.overall_score`:

- `≥ 0.8` → `✅ PASS (overall_score=<v>)`
- `< 0.8` → `❌ FAIL (overall_score=<v>, threshold=0.8)`. Do NOT round up, do NOT re-weight dimensions to inflate the number, do NOT drop low-scoring cases from `--cases` to game the average — see Optimization guardrails below.

End with a final pointer to the dashboard URL so the user knows where to inspect detailed per-case judge traces.

**On failure:** print the error from `report.json` if it exists (the runtime writes partial reports), otherwise tail `$RUN_DIR/eval.log`. The dashboard is still useful for inspecting the partial report — keep its URL in the failure message.

## Agent backend (`--mode full` only)

`evaluate_skill.py` and `evaluate.py` both honour each case's `eval_mode` under `--mode full` — agent rollout fires when `eval_mode == "agent"`, otherwise the case stays on the doc-only judge path. `--mode judge-only` forces every case to skip rollout regardless of `eval_mode`.

When a case rolls out, the runtime picks the coding CLI based on the local environment — both **Claude Code** and **Codex** are supported.

| Env var                  | Default     | Effect                                                                                                                                                                    |
| ------------------------ | ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SKILL_EVO_AGENT_BACKEND`     | `auto`      | `auto` / `claude` / `codex`. `auto` detects Codex via `CODEX_SHELL` / `CODEX_CI` / `CODEX_THREAD_ID`, otherwise prefers Claude, falls back to Codex if Claude is missing. |
| `CLAUDE_CLI_PATH`        | `claude`    | Claude Code CLI executable                                                                                                                                                |
| `CODEX_CLI_PATH`         | `codex`     | Codex CLI executable                                                                                                                                                      |
| `SKILL_EVO_AGENT_PERMISSION`  | `plan`      | Claude `--permission-mode` (`plan` = read-only)                                                                                                                           |
| `SKILL_EVO_AGENT_SANDBOX`     | `read-only` | Codex `--sandbox` value                                                                                                                                                   |
| `SKILL_EVO_RUN_STATIC_CHECKS` | `0`         | Set `1` to run `pnpm run tsc:build` + lint after the agent finishes (legacy destructive flow)                                                                             |

By default the agent runs **plan-only / read-only**: it analyses the task and produces a transcript, but does not modify code. The runtime then feeds the transcript + files-read + commands-attempted into a skill-aware judge LLM (`_analyze_agent_logs_for_skill`) that emits a JSON object keyed by every dimension declared in `judge_config.dimensions`. The dimension judges score that JSON. To force a specific backend:

```bash
SKILL_EVO_AGENT_BACKEND=codex  /skill-evo <target-name>           # default is --mode full
SKILL_EVO_AGENT_BACKEND=claude /skill-evo <target-name>
```

## Judges

The runtime ships 7 functional judges + 1 base ABC. For general-purpose `SKILL.md` / `AGENTS.md` evaluation, `evaluate_skill.py` loads only the first 3 regardless of mode — they're the generic ones, and `GenericSkillJudge` is what makes custom dimensions work. The rest are loaded only by `evaluate.py`, which is a more specialized legacy path with a fixed dimension set.

`raw.judge_assessment` (the JSON the dimension judges parse) comes from a different source per case mode:

| Case `eval_mode` | CLI `--mode` | `raw.judge_assessment` source                                                                                                | Scored object    |
| ---------------- | ------------ | ---------------------------------------------------------------------------------------------------------------------------- | ---------------- |
| `judge`          | any          | `build_judge_prompt + call_judge_llm` (predicts how an agent would fare given the doc)                                       | the document     |
| `agent`          | `full`       | `agent_runner.execute` rollout → `_analyze_agent_logs_for_skill` (LLM scores the agent transcript against config dimensions) | the agent's plan |
| `agent`          | `judge-only` | falls back to the doc-only path (rollout skipped by CLI flag)                                                                | the document     |

| Judge                | Mode          | Loaded by           | One-line role                                                        |
| -------------------- | ------------- | ------------------- | -------------------------------------------------------------------- |
| `generic_skill.py`   | LLM           | `evaluate_skill.py` | Score dimensions defined in `judge_config.dimensions`                |
| `task_completion.py` | Hybrid        | both                | File/export checks + LLM grade of `completion_criteria`              |
| `spec_compliance.py` | Deterministic | both                | Require `pnpm run tsc:build`, forbid bare `tsc`/`npx tsc`            |
| `code_quality.py`    | LLM           | `evaluate.py` only  | Specialized diff-oriented code quality checks                        |
| `domain_routing.py`  | Hybrid        | `evaluate.py` only  | Specialized routing checks for repos that maintain domain taxonomies |
| `layer_boundary.py`  | Deterministic | `evaluate.py` only  | Specialized architectural boundary checks for layered repos          |
| `git_workflow.py`    | Hybrid        | `evaluate.py` only  | Specialized git-process checks                                       |

If a user asks why a specialized judge isn't running, the answer is: "you're on the `evaluate_skill.py` path; it loads only the 3 generic judges by design so it works across arbitrary repos and arbitrary `SKILL.md` / `AGENTS.md` candidates. Switch to `evaluate.py` only if you intentionally need that legacy specialized judge set."

## Layout reference

```
~/.skill-evo/                                    (= SKILL_EVO_HOME, override via env)
├── .venv/                                  Python 3.13 venv
├── .repo/                                  sparse-checkout of agent-specific-foundations
│   └── packages/skill-evo-runtime/         {VERSION, requirements.txt, runtime/}
├── runtime/                                rsync mirror of .repo/.../runtime/
├── VERSION                                 used by install.sh for idempotent sync
└── data/
    └── runs/<target-name>-eval/
        ├── eval_set.jsonl                  one JSON object per line
        ├── judge_config.json               dimensions, weights, prompt template
        ├── report.json                     overwritten per run
        ├── eval.log                        full stdout
        ├── analysis.json                   optional, deeper aggregate
        └── iterations/iter-N/{before,after}/  optimizer history (only if loop ran)
```

## Troubleshooting

| Symptom                                                     | Likely cause                                                                     | Action                                                                                                                                                                                                                                             |
| ----------------------------------------------------------- | -------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `venv/bin/python3` missing                                  | install.sh never ran or was interrupted                                          | `/skill-evo --install`                                                                                                                                                                                                                             |
| All three UI ports busy                                     | stale uvicorn from prior session, or other dev servers                           | `lsof -i :8765 -i :8766 -i :8767`, kill PID, retry                                                                                                                                                                                                 |
| LLM judge scores vary >0.1 between runs                     | judge LLM jitter                                                                 | rerun 3 times, take median — see `[[feedback_gepa_llm_jitter]]`                                                                                                                                                                                    |
| All scores systematically low                               | judge prompt missing a candidate answer field                                    | inspect `judge_prompt_template`, see `[[feedback_gepa_judge_prompt]]`                                                                                                                                                                              |
| Candidate hits 100-line cap but score still climbing        | hard budget conflict                                                             | accept current candidate, stop iterating — see `[[feedback_gepa_line_budget_tradeoff]]`                                                                                                                                                            |
| `python3.13: command not found`                             | wrong interpreter                                                                | `brew install python@3.13` then `/skill-evo --install`                                                                                                                                                                                             |
| `runtime source not found`                                  | upstream subtree shape changed under `~/.skill-evo/.repo/packages/skill-evo-runtime/` | inspect that directory, or `rm -rf ~/.skill-evo/.repo && /skill-evo --install` to re-clone                                                                                                                                                              |
| `Permission denied (publickey)` on first `--install`        | SSH key for the configured runtime remote is not set up                          | complete SSH-key setup for that git host, then re-run `--install`                                                                                                                                                                                  |
| Need to test a runtime branch before merge                  | default install pins `main`                                                      | `SKILL_EVO_RUNTIME_BRANCH=<branch> bash <skill-dir>/install.sh`                                                                                                                                                                                         |
| Debugging local runtime Python code                         | git-pull install would clobber local edits                                       | `/skill-evo --install --sync /abs/path/to/skill-evo-runtime` (PATH required, must be repo root containing `packages/skill-evo-runtime/`); symlinks `~/.skill-evo/runtime` -> local checkout                                                             |
| Agent rollout times out (`agent_runner` exits with timeout) | `eval_config.timeout_seconds` too low for the prompt                             | raise per-case to 300-600s, also bump `max_turns` (e.g. 20). Or temporarily run `--mode judge-only` to bypass rollout.                                                                                                                             |
| Agent rollout missing a custom dimension in `report.json`   | judge LLM dropped a key while scoring the transcript                             | check `report.json` → `results[N].agent_log_analysis`; if a dimension key is absent, `GenericSkillJudge` falls back to `overall` or heuristic. Rerun the case once; if still flaky, tighten the `score_anchors` text in `judge_config.dimensions`. |
| Dashboard shows stale runs after a fresh eval               | uvicorn server is still the previous instance                                    | force restart: `lsof -ti :8765 -i :8766 -i :8767 \| xargs -r kill && bash $SKILL_EVO_HOME/runtime/ui/launch_ui.sh <target-name>` (Step 3 already does this — make sure the kill step ran)                                                               |

## Optimization guardrails

Apply these whenever you (a) interpret an agent-mode report or (b) run the iteration loop in `references/improvement-loop.md`. Violating them means the run does NOT pass even if the number looks good.

1. **Agent-mode pass line is 0.8.** Agent mode = `--mode full` with at least one `eval_mode: "agent"` case. `aggregate.overall_score ≥ 0.8` is the only condition that counts as passing. Run an unstable score (std >0.05 across dimensions, or close to 0.8) **3 times and take the median** before declaring pass/fail — single-run jitter is real (`[[feedback_gepa_llm_jitter]]`).
2. **If 0.8 is unreachable, stop and explain.** After ≥3 iterations or 3 median-of-3 retries without crossing 0.8, do NOT keep mutating. Report to the user: which dimensions are stuck, why (e.g. eval cases lack signal, judge prompt mis-scopes, candidate hit its line cap), and end the loop. Surface stuck dimensions from `aggregate.by_dimension` and the recurring complaint in `worst_cases[].judge_reasoning`.
3. **Never inflate the number.** Forbidden: re-weighting dimensions mid-run, dropping low-scoring cases via `--cases`, relaxing `score_anchors`, switching to a more lenient judge model, or tuning the judge prompt to praise the candidate. Score improvements only count when they come from improving the candidate doc against the same `judge_config.json` and `eval_set.jsonl` snapshot the user started with.
4. **50% line-add cap for large candidates.** When the candidate `SKILL.md` / `AGENTS.md` (or the largest single file in its doc tree) is **>200 lines**, the optimizer may add at most `floor(original_lines × 0.5)` net new lines across the entire candidate tree. Going over the cap means the optimizer must first compress (remove redundancy, collapse examples, inline references) before adding the next rule. Enforce this in the mutator review step: if the diff would exceed the cap, return it for compression instead of accepting it. See `[[feedback_gepa_line_budget_tradeoff]]` for the trade-off rationale.

## Beyond evaluation: iterating a candidate

This skill only **evaluates** a candidate `SKILL.md` or `AGENTS.md`. To run the full GEPA Select → Execute → Reflect → Mutate → Accept loop on a candidate, see `references/improvement-loop.md` — it explains how the 5 stages map to the runtime files used by this tool, when to stop iterating, and how this workflow differs from the upstream `gepa-ai/gepa` gskill module. The Optimization guardrails above apply to that loop.
