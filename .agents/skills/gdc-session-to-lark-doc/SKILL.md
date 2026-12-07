---
name: gdc-session-to-lark-doc
disable-model-invocation: true
description: "Turn a GDC/GDC Vault session into a polished Feishu/Lark document with real slide images, bilingual transcript, translation QA, and structure verification. Use only when the user explicitly invokes `$gdc-session-to-lark-doc`, explicitly names `gdc-session-to-lark-doc`, or directly links this skill's `SKILL.md`. Never trigger from a GDC URL or a natural-language extraction/document request alone."
---

# GDC Search Session to Feishu/Lark Document

Use this skill to turn a GDC Search session page into a polished Feishu/Lark document, or to continue editing an existing document produced from a GDC session. Preserve only the final adopted workflow: extract resources, render real slide images, interleave original transcript and Chinese translation, run translation QA as a separate stage, and verify the final document structure.

## Mandatory activation and preflight gate

Run this gate immediately after the skill is loaded and before reading GDC page data, downloading resources, creating artifacts, or calling any Feishu/Lark document API.

### 1. Require explicit invocation

Proceed only when the current user message does at least one of the following:

- Invokes `$gdc-session-to-lark-doc` in Codex or `/gdc-session-to-lark-doc` in Claude Code.
- Explicitly names `gdc-session-to-lark-doc`.
- Directly links this skill's `SKILL.md`.

A GDC Search/GDC Vault URL, or a natural-language request to extract a session or create a Feishu/Lark document, is not sufficient by itself. If the skill was loaded without one of the explicit signals above, stop and tell the user to invoke `$gdc-session-to-lark-doc` explicitly. Do not begin the workflow.

### 2. Verify `lark-cli` installation and user login

Perform both checks before any session work:

1. Run `lark-cli --version` (or an equivalent PATH lookup). Treat command-not-found, launch failure, or a non-zero exit as not installed.
2. Run `lark-cli auth status --json --verify`. Require a usable user identity: the command succeeds, top-level `verified` is `true`, and `identities.user.available` is `true`. A refreshable user token is acceptable only when verification succeeds.

If `lark-cli` is not installed, stop immediately. Tell the user to install `lark-cli` and complete user login before returning. Do not download GDC resources, create local extraction artifacts, initiate authentication, or continue with a fallback tool.

If `lark-cli` is installed but the user login is missing, expired, or unverifiable, stop immediately. Tell the user to complete user login (for example, with `lark-cli auth login --domain docs --domain drive`) and return after it succeeds. Do not initiate the login flow on the user's behalf and do not continue the workflow.

## Expected output

Unless the user asks otherwise, deliver a Feishu/Lark document with this structure:

1. Original GDC Search session URL at the very beginning of the document as the source/reference link.
2. Full-document summary near the top, after the source link.
3. Logical `h1` chapters organized by theme, not a single flat "page-by-page" section.
4. A short Chinese chapter summary under each `h1`.
5. Per-slide `h2` sections formatted as `Slider XX [mm:ss–mm:ss]` when a time range is known.
6. The actual slide image immediately under the `Slider XX` heading.
7. Bilingual transcript content after the slide image:
   - English original as a `blockquote`.
   - Simplified Chinese translation as a normal paragraph.
   - One blank paragraph after each English+Chinese pair.
8. No time-range / paragraph-count tables unless explicitly requested.
9. No guide labels such as `原文`, `译文`, or `逐字稿：` unless explicitly requested.
10. No "术语处理说明" section unless the user specifically wants one.

## Core workflow

### 1. Resolve the GDC session resources

1. Start from the user-provided GDC Search session URL.
2. Treat `gdc-search.github.io` as a client-rendered SPA. A direct fetch may only return the shell, so inspect or retrieve the underlying JavaScript/data resources used by the page.
3. Find the session record and extract:
   - Session title and metadata.
   - Slide PDF URL.
   - Video URL or stream metadata.
   - Captions, tracks, or WebVTT playlist/segments.
4. Save raw resources and intermediate JSON files in the current session working directory so the workflow can resume after interruptions. See `references/workflow.md` for the full artifact list and resume logic.

### 2. Parse slides and transcript

1. Download the slide PDF.
2. Parse slide text for reference, but do not use text-only slide placeholders in the final document.
3. Render every slide/page as an actual image.
4. Extract captions from video tracks or WebVTT segments.
5. Deduplicate and clean caption cues.
6. Merge cues into readable transcript paragraphs with time ranges.
7. Align transcript paragraphs to slides using slide order, time cues, and content continuity.

### 3. Render and compress slide images

1. Render each slide page to an image.
2. Compress before insertion into Feishu/Lark to balance quality and loading speed.
3. Recommended defaults:
   - Convert to JPEG when transparency is not needed.
   - Max width around `1800px`.
   - JPEG quality around `82`.
   - Use progressive/optimized JPEG output when available.
4. Insert the compressed images, not the original high-resolution renders, unless the user explicitly requests original quality.
5. Verify that the final document contains exactly one slide image per slide.

### 4. Build or update the Feishu/Lark document

Use the `lark-doc` skill for Feishu/Lark document operations.

1. For a new document:
   - Prefer XML.
   - Create a skeleton first if the full content is large.
   - Append content in chunks.
2. For an existing document:
   - Respect the user's explicit mode:
     - If the user says original-document editing, edit the original.
     - If the user says copy editing, create a copy and edit the copy.
   - If no mode is clear, follow `lark-doc` confirmation rules.
3. Use precise edits, not full overwrite:
   - Prefer `block_replace`, `block_insert_after`, `block_delete`, and `+update-batch`.
   - Preserve all resource blocks/tokens such as images, files, sheets, bitables, whiteboards, and synced references.
4. Batch edits conservatively:
   - Use small batches, typically 5–8 edits per batch.
   - Stop immediately if any batch reports failed edits.
   - Fetch and verify after major batches.

### 5. Document organization rules

When restructuring the final document:

1. Put the original GDC Search session URL at the very beginning of the document as a source/reference link, before the full-document summary.
2. Replace the opening highlight/callout with a full-document summary unless the user asks to preserve the callout.
3. Organize slides into logical `h1` chapters based on the talk's narrative.
4. Place corresponding `Slider XX` sections under each chapter.
5. Add a concise Chinese chapter summary under each `h1`.
6. Move video time ranges into the `Slider XX [mm:ss–mm:ss]` heading.
7. Remove auxiliary time/paragraph-count tables unless they serve a user-requested purpose.
8. Remove guide prefixes and labels from content blocks.
9. Keep the document readable: one blank paragraph after each bilingual pair.

## Separate translation proofreading stage

Paragraph-level translation proofreading is a separate required phase. Do not bury it inside the initial generation step.

### When to run

Run translation proofreading after the document has the main bilingual content in place and before final formatting verification.

### How to run

1. Fetch the current document with block IDs.
2. Extract bilingual pairs where:
   - English original is a `blockquote`.
   - Chinese translation is the following normal paragraph.
3. Detect suspicious translations using these heuristics:
   - Chinese paragraph has too few CJK characters for the English source length.
   - Chinese paragraph contains many English words (not just technical terms).
   - Chinese paragraph is mostly Latin text.
   - Chinese paragraph contains placeholder phrasing such as `本段主要说明`.
   - Residual prefixes appear, such as `原文`, `译文`, or `逐字稿：`.
   - Chinese paragraph does not match the meaning of the English original. *(requires semantic judgment — flag for subagent review rather than mechanical rejection)*
4. Chunk the extracted pairs so each review batch is small enough for careful reasoning.
5. If subagents are available, spawn a fresh subagent (`Agent` tool) specifically for translation proofreading. Give it only the relevant pair chunk and a strict output schema. This avoids main-context overload and improves review quality.
6. Require the subagent to return corrected Chinese translations keyed by block ID or pair ID. Do not rely on the subagent's prose claims; validate the returned JSON or structured output.
7. Apply corrections with precise `block_replace` edits.
8. Re-fetch and re-run the translation QA heuristics.

### Translation review subagent prompt pattern

Use a prompt like this, adjusted to the current chunk:

> Review these English-original / Simplified-Chinese-translation pairs from a GDC technical talk. For each item, determine whether the Chinese translation is faithful, complete, and natural. Preserve technical terms where appropriate. If a correction is needed, return only JSON objects with `pair_id`, `zh_block_id`, `corrected_zh`, and `reason`. If no correction is needed for a pair, omit it. Do not rewrite slide titles or image blocks.

### Translation quality principles

1. Preserve the technical meaning, not word-for-word syntax.
2. Keep game/AI/engine terms accurate and consistent.
3. Translate English-only paragraphs fully into Simplified Chinese unless they are intentional terms, names, code, or product titles.
4. Avoid generic placeholders like "本段主要说明".
5. Keep timestamps and protected placeholders byte-for-byte unchanged.
6. Do not add unsupported claims that are not present in the English original.

## Final verification checklist

After all edits, fetch the document and verify:

1. Original GDC Search URL appears at the beginning of the document, before the full-document summary.
2. Slide count matches image count.
3. `h2` slider heading count matches slide count.
4. Slider headings use `Slider XX [mm:ss–mm:ss]` where time ranges are known.
5. There are no leftover time-range / paragraph-count tables unless requested.
6. There are no residual guide labels: `原文`, `译文`, `逐字稿：`.
7. There is no "术语处理说明" section unless requested.
8. Every detected bilingual pair has:
   - English blockquote.
   - Chinese paragraph.
   - Exactly one blank paragraph after the pair.
9. Translation QA reports no suspicious Chinese paragraphs.
10. Embedded resources such as images remain intact.
11. No duplicate old high-resolution slide images remain after compressed image replacement.

## Failure handling

1. If a web fetch returns only the SPA shell, inspect the app data scripts instead of treating the page as empty.
2. If image insertion reports shell success but business JSON shows validation errors, treat it as failed.
3. If an edit batch has failed edits, stop and report the failing batch and reason.
4. If `block_id` values drift, fetch the document again with `--detail with-ids` and rebuild the edit list.
5. If a translation review agent returns inconsistent prose counts, trust validated structured data instead.
6. If the document becomes too large for one command, split into skeleton and chunks rather than overwriting.
