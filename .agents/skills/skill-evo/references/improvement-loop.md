# GEPA Improvement Loop in this Repo

> Companion to `SKILL.md`. The main skill **evaluates** a single candidate (judge-only).
> This doc describes how to **iterate** a candidate through the full GEPA 5-stage loop, using the same runtime.

## Why this doc

`/skill-evo <target>` answers "is this skill good enough?" — one shot, one report.

But the runtime can also drive a Reflect/Mutate optimizer that takes a starting candidate (a skill's doc tree), runs N rounds of judge → reflect → propose → re-evaluate, and keeps the best candidates on a Pareto frontier. That's the loop this doc covers.

There is no wrapper script for it yet; you call it from Python through `gepa.optimize_anything()` plus the local `GEPAAdapter` in `runtime/adapter.py`.

## The 5 stages, mapped to this repo

Upstream `gepa-ai/gepa` calls the loop `Select → Execute → Propose (= Reflect + Mutate) → Accept`. The reference implementation is `src/gepa/core/engine.py::GEPAEngine.run()` plus `src/gepa/proposer/reflective_mutation/reflective_mutation.py`. Here's how each stage lands in our runtime:

### 1. Select — pick a candidate from the pool

- **Upstream:** `src/gepa/strategies/candidate_selector.py` — `ParetoCandidateSelector` is the default.
- **Here:** the pool lives in `gepa.optimize_anything`'s internal state; persisted snapshots are on disk under the run's `iterations/iter-<N>/` from past runs. The candidates themselves are multi-file trees (skill dirs), not a single string.
- **Picking strategy:** keep the default Pareto selector unless you have a reason to pin to "current best".

### 2. Execute — score the picked candidate

- **Upstream:** `ReflectiveMutationProposer.execute_proposal()` calls `self.adapter.evaluate(..., capture_traces=True)`.
- **Here:** the adapter is `runtime/adapter.py::FlowWebAdapter`. Its `evaluate()` writes the candidate's file tree to a tmp dir, runs `evaluate_skill.py --mode judge-only`, parses `report.json`, and returns scores + traces.
- **Trace shape:** each case carries an `asi_log` (Adapter State Information log, via `adapter.py:119`'s `oa.log()` chain) capturing per-dimension reasoning. This is what Reflect reads.

### 3. Reflect — turn low scores into a structured prompt

- **Upstream:** `GEPAAdapter.make_reflective_dataset()` (protocol in `src/gepa/core/adapter.py`).
- **Here:** `FlowWebAdapter.make_reflective_dataset()` joins per-dimension scores with their `asi_log` entries, filters to dimensions below a threshold, and builds the reflection input.
- **What it surfaces:** "case X scored 0.3 on dimension Y because <reason from asi_log>". Reflection LLM sees only the failure narrative, not the whole eval set.

### 4. Mutate — propose new candidate text

- **Upstream:** `ReflectiveMutationProposer.propose_new_texts()` + `InstructionProposalSignature` produce a single new instruction string (`candidate: dict[str, str]` with one key, `"skills"`).
- **Here:** `runtime/harness/mutator.py` is **multi-file aware** — the reflection LLM emits a unified-diff-like patch spanning several files in the candidate tree (`SKILL.md`, `references/*.md`, scripts), and `candidate.py` parses it back into the candidate dict (`{filepath: content}`).
- **Why multi-file:** our skills are doc trees, not single files. Mutating only `SKILL.md` while `references/improvement-loop.md` (this doc!) goes stale defeats the point.

### 5. Accept — admit/reject and update the pool

- **Upstream:** `src/gepa/strategies/acceptance.py` — `StrictImprovementAcceptance` is the default; `engine.py::_accept_reflective_proposal()` integrates the new candidate.
- **Here:** the adapter passes the new candidate's score back to `gepa.optimize_anything`, which handles acceptance + Pareto bookkeeping. After acceptance the run's `iterations/iter-<N>/before` + `iterations/iter-<N>/after` directories are written so the UI can diff them at `/runs/<name>/improvements/iter-<N>`.

## How to start a loop

There's no CLI yet. Minimal Python entry point:

```python
import gepa
from runtime.adapter import FlowWebAdapter  # path relative to ~/.skill-evo/runtime

adapter = FlowWebAdapter(
    eval_set_path="~/.skill-evo/data/runs/myskill-eval/eval_set.jsonl",
    judge_config_path="~/.skill-evo/data/runs/myskill-eval/judge_config.json",
    output_dir="~/.skill-evo/data/runs/myskill-eval",
)

# initial candidate = current state of the skill's doc tree, read into a dict
initial = adapter.load_initial_candidate("path/to/.agents-standard/skills/myskill/")

result = gepa.optimize_anything(
    adapter=adapter,
    initial_candidate=initial,
    max_metric_calls=600,        # cap LLM calls; judge ≠ rollout, but still costs
    reflection_model="gpt-5.2-pro",
    workers=4,                   # parallel judge calls
)

print(result.best_candidate)     # dict[filepath, str]
print(result.history)            # per-iteration scores
```

Run with `~/.skill-evo/.venv/bin/python3` so it sees the rsynced runtime. Don't try to `pip install gepa` into your own venv — the adapter expects the rsync layout.

## When to stop

Five independent stop conditions; whichever hits first wins. (1) is the pass signal — the others are bail-out signals that mean the loop must end *without* claiming success.

1. **Pass line reached (agent mode).** `aggregate.overall_score ≥ 0.8` with the **median of 3 reruns** of the final candidate (single-run jitter alone can swing 0.05+). At median-pass, accept and exit. Sub-0.8 single runs do not pass even if one rerun happens to cross.
2. **Score plateaus below 0.8.** If the best Pareto candidate's `overall_score` doesn't move >0.01 for 3 consecutive iterations AND is still <0.8, stop and report **why it's stuck**: which dimensions in `aggregate.by_dimension` are pinned low, and the recurring complaint in their `asi_log`. Do NOT keep mutating in hopes of luck. Surface the diagnosis to the user — common root causes are noisy eval set, mis-scoped judge prompt, or a dimension with no signal in the cases.
3. **Line-add cap hit (large candidates).** When the starting candidate's largest file is **>200 lines**, total net new lines across the candidate tree must stay ≤ `floor(original_lines × 0.5)`. If the next mutate would exceed the cap, reject it and feed the cap back to the reflection LLM as a compression instruction. If three compression attempts still can't fit the proposed rule, accept the current candidate and stop — readability for the consuming agent outweighs marginal score gains. See `[[feedback_gepa_line_budget_tradeoff]]`.
4. **Per-file line cap hit (small candidates).** Skill docs have a soft cap (typically 100 lines per file) regardless of the 50% rule. Same exit policy as (3).
5. **`max_metric_calls` exhausted.** Hard ceiling on LLM spend. If you hit this without convergence, the eval set is probably too noisy or the judge prompt is misaligned — fix those before re-running.

**Forbidden shortcuts** when chasing the 0.8 line: re-weighting `judge_config.dimensions`, dropping low-scoring cases from the eval set, swapping to a more lenient judge model, rewriting `score_anchors` to be easier, or editing the judge prompt to flatter the candidate. The score is only valid against the user's original `judge_config.json` + `eval_set.jsonl` snapshot. If those are themselves broken, fix them out of band with the user's sign-off **before** re-running — don't quietly mutate them inside the loop.

## Common pitfalls

| Pitfall | Detection | Fix | Memory |
|---|---|---|---|
| Judge gives systematic low scores even on obviously-good candidates | All dimensions cluster at 0.3–0.5 regardless of input | Judge prompt is rating "does doc let agent hit criteria" but receives no candidate answer — restructure prompt to score the doc directly | `[[feedback_gepa_judge_prompt]]` |
| Single eval case takes >2x previous runs AND scores drop | Compare iter-N+1 latency to iter-N | Rerun 3 times, take median. If stable, blame LLM jitter not doc regression. Do not "fix" based on one noisy run | `[[feedback_gepa_llm_jitter]]` |
| Score still climbing at line budget | Candidate at cap + delta still positive | Stop. Hard cap wins over marginal score. Trying to fit more rules degrades skill readability for the agent | `[[feedback_gepa_line_budget_tradeoff]]` |
| Reflect surfaces same complaint every iter | Reflection LLM repeats "dimension Y is weak" but no mutate fixes it | The complaint is real but the mutate LLM can't address it — either (a) the dimension is poorly defined, (b) the eval cases lack signal for it. Inspect `judge_config.json` and the worst cases |
| Optimizer accepts a candidate that wins overall but tanks one dimension | Pareto frontier admits trade-offs by design | Add a per-dimension floor in the acceptance strategy, or down-weight `aggregate.overall_score` and let `by_dimension` drive selection |

## Differences vs upstream `gepa-ai/gepa` gskill

| Axis | Upstream gskill | This runtime |
|---|---|---|
| Task source | HuggingFace `SWE-bench/SWE-smith` (real bugs) | hand-curated `eval_set.jsonl` (skill-specific) |
| Feedback signal | F2P/P2P unit tests inside Docker | LLM-as-Judge against `judge_config.dimensions` |
| Rollout cost | High — every example launches a Docker container | Low — judge-only path is pure LLM API calls |
| Candidate shape | single string in `dict["skills"]` | multi-file tree, one key per filepath |
| Output artifact | `best_skills.txt` (single file) | full skill dir snapshot under `iterations/iter-<N>/after/` |
| UI | none (logs to wandb + jsonl) | FastAPI SSR dashboard at `:8765` |
| Use case | optimizing a coding skill against a real benchmark | optimizing any skill doc against curated rubrics |

Both share `gepa.optimize_anything` as the optimizer; only adapters and rollout strategies differ.

## Pointers

- Upstream engine: `/tmp/gepa-ref/gepa/src/gepa/core/engine.py`
- Upstream reflection proposer: `/tmp/gepa-ref/gepa/src/gepa/proposer/reflective_mutation/reflective_mutation.py`
- Local adapter: `~/.skill-evo/runtime/adapter.py`
- Local mutator: `~/.skill-evo/runtime/harness/mutator.py`
- Local candidate model: `~/.skill-evo/runtime/harness/candidate.py`
- Run output schema reference: any of `~/.skill-evo/data/runs/{i18n,slardar-logger,slow}-eval/`
