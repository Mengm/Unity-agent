# Reference Workflow: GDC Search Session to Feishu/Lark Doc

## Inputs

- GDC Search session URL, typically like `https://gdc-search.github.io/#/26/pg/1035967/`.
- Optional existing Feishu/Lark document URL.
- Optional user preference for original-document editing or copy editing.

## Artifacts to keep

Save these artifacts in the session working directory when available. Their presence also serves as resume checkpoints — before starting a step, check whether its output file already exists and skip if so.

| Artifact | Resume checkpoint |
|----------|-------------------|
| Raw session data script or JSON | Skip step 1 if present |
| Slide PDF | Skip PDF download if present |
| Parsed slide text JSON | Skip slide text parse if present |
| Rendered slide images (`slide-NN.png`) | Skip render if all pages present |
| Compressed slide images (`slide-NN.jpg`) | Skip compress if all pages present |
| Caption/WebVTT cue JSON | Skip caption extraction if present |
| Merged transcript paragraph JSON | Skip merge if present |
| Generated Feishu/Lark XML chunks | Skip skeleton build if present |
| Translation pair extraction JSON | Skip pair extraction if present |
| Translation correction JSON | Skip proofreading if present |
| Batch edit logs and verification JSON | Skip already-applied batches |

## Recommended document block pattern

Start the document with the source/reference link before the summary:

```xml
<p><b>引用来源：</b><a href="GDC_SEARCH_URL">GDC_SEARCH_URL</a></p>
```

For each slide:

```xml
<h2>Slider 01 [00:00–01:20]</h2>
<img .../>
<blockquote>English original transcript paragraph.</blockquote>
<p>对应的简体中文翻译。</p>
<p></p>
```

Repeat the bilingual pair as needed under the same slide. Keep exactly one blank paragraph after each English+Chinese pair.

## Slide render + compress (example commands)

Rendering with poppler + ImageMagick:

```bash
# Render each PDF page to PNG at ~200 DPI
pdftoppm -png -r 200 slides.pdf slide

# Compress each render to a progressive JPEG, max width 1800px, quality 82
for f in slide-*.png; do
  magick "$f" -resize '1800x1800>' -quality 82 -interlace Plane "${f%.png}.jpg"
done
```

Or with Python (`pymupdf` + `Pillow`):

```python
import fitz  # pymupdf
from PIL import Image

doc = fitz.open("slides.pdf")
for i, page in enumerate(doc, 1):
    pix = page.get_pixmap(dpi=200)
    pix.save(f"slide-{i:02d}.png")
    img = Image.open(f"slide-{i:02d}.png").convert("RGB")
    img.thumbnail((1800, 1800))
    img.save(f"slide-{i:02d}.jpg", "JPEG", quality=82, optimize=True, progressive=True)
```

## Translation QA heuristics

Flag a Chinese paragraph for review if any of the following are true:

- It contains too few CJK characters for the English source length. *(mechanical)*
- It contains many English words and is not just preserving technical terms. *(mechanical)*
- It has a high Latin-letter ratio. *(mechanical)*
- It contains placeholder language such as `本段主要说明`. *(mechanical)*
- It starts with residual labels such as `原文`, `译文`, or `逐字稿：`. *(mechanical)*
- It is semantically misaligned with the adjacent English blockquote. *(requires semantic judgment — delegate to subagent review rather than mechanical rejection)*

## Update strategy

- Use `docs +fetch --api-version v2 --doc-format xml --detail with-ids` before editing.
- Use `block_replace` for corrected translations or cleaned headings.
- Use `block_insert_after` for blank paragraphs after bilingual pairs.
- Use `block_delete` for obsolete tables or sections.
- Use `+update-batch` for batches of 5–8 edits.
- Stop on any failed edit and re-fetch before retrying.
