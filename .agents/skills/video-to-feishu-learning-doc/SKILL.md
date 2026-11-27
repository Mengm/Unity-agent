---
name: video-to-feishu-learning-doc
description: Use when a user wants to turn a teaching video URL into a high-fidelity learning document, especially when Codex must pull subtitles/transcript, preserve the instructional content instead of over-compressing it, and optionally publish the final result to a Feishu/Lark cloud document with lark-cli.
---

# Video To Feishu Learning Doc

## Overview

Turn a teaching video URL into a study document without flattening away the pedagogy.

Default behavior:

1. Pull subtitles or auto-captions
2. Build a clean transcript
3. Extract teaching signal before writing
4. Write the requested output mode
5. Publish to Feishu with `lark-cli` if requested

## Workflow

### 1. Acquire transcript first

Use `scripts/extract_subtitles.py` for YouTube URLs. It downloads subtitles or auto-captions only, not the video body.

Then convert the `.srt` file into plain text with `scripts/srt_to_plain.py`.

Do not summarize directly from subtitle fragments if you can first build a clean transcript.

### 2. Extract signal before drafting

Before writing the learning doc, inventory the transcript for:

- the speaker's main pipeline or conceptual map
- concrete examples
- important numbers
- datasets, papers, tools, products, model names
- contrasts and caveats
- practical heuristics and engineering takeaways
- late-video content that is easy to drop

If the topic is a teaching video, do not jump straight to a smooth article. First preserve the teaching signal.

If needed, read `references/fidelity-checklist.md`.

### 3. Choose the right output mode

Use one of these modes:

- `summary`: shortest acceptable teaching summary
- `detailed`: default; best for fast but high-fidelity study
- `timeline`: preserve the original lecture progression

Decision rule:

- If the user asks for a summary, start with `detailed`, not `summary`, unless they explicitly want aggressive compression
- If the user says information was lost, upgrade to a higher-fidelity mode instead of rewriting more smoothly
- If the video contains many examples, named resources, or late-stage conceptual turns, prefer `detailed` or `timeline`

### 4. Write in learning-document form

Each major section should usually include:

- what this part is about
- the concrete anchors from the transcript
- why it matters
- what the learner should retain

Keep sections scan-friendly. Prefer explicit section titles over long narrative transitions.

For high-value sections, preserve at least one concrete anchor:

- named dataset
- paper
- model
- tool
- protocol
- number
- example prompt
- example failure mode

### 5. Prevent the common failure mode

The main failure mode is over-compression:

- writing a smooth article that loses examples
- stripping out numbers, papers, tools, and model names
- keeping only high-level concepts
- dropping the second half of the lecture

Counter-rule:

**Preserve instructional information before optimizing prose smoothness.**

### 6. Publish to Feishu if requested

Use `scripts/publish_feishu_doc.py`.

Read `references/lark-cli-docs.md` if you need the underlying `lark-cli docs +create` and `+update` patterns.

Default publishing behavior:

- create a new doc when no target doc is given
- update an existing doc when the user gives a Feishu doc URL or token
- keep the local Markdown file even after successful publishing

Resolve `<skill-dir>` to this SKILL.md's directory and `<output-dir>` to the chosen local output folder; do not assume the current directory is the skill folder.

## Quick Commands

```bash
python "<skill-dir>/scripts/extract_subtitles.py" "https://www.youtube.com/watch?v=VIDEO_ID" --outdir "<output-dir>"
python "<skill-dir>/scripts/srt_to_plain.py" "<output-dir>/video.en-orig.srt"
python "<skill-dir>/scripts/publish_feishu_doc.py" --mode create --title "LLM Lecture Notes" --markdown-file "<output-dir>/notes.md"
python "<skill-dir>/scripts/publish_feishu_doc.py" --doc "<requested-document-url>" --mode replace_all --title "<requested-title>" --markdown-file "<output-dir>/notes.md"
```

## Feishu Publishing

Assume `lark-cli` is the primary publishing interface.

Before publishing:

- confirm `lark-cli doctor` is healthy if there is any doubt
- keep the Markdown locally
- publish only after the doc content is finalized enough to be useful

After publishing:

- capture the returned doc URL or token
- verify by fetching or opening the document if needed

## Common Mistakes

- Starting from prose before extracting the lecture structure
- Treating subtitle text as if it were already clean written prose
- Converting everything into generic explanations
- Losing concrete anchors like `FineWeb`, `GPT-2`, `DeepSeek-R1`, `Move 37`, `chat template`, or exact numbers
- Mistaking `summary` for "throw away detail"
- Publishing to Feishu before keeping a stable local Markdown artifact

## Minimal Quality Bar

Before calling the work complete, check:

- transcript exists locally
- output mode is explicit
- at least one concrete anchor survives in each major section
- the second half of the lecture was not dropped
- local Markdown exists
- Feishu doc creation or update returned successfully if publishing was requested
