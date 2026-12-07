---
name: jnfs-unpack
description: Extract and inspect resources from Unity projects that ship JNFS PKMF v2 packages. Use for JNFS 解包, data.manifest/data.N.idx/data.N.data, JNTE decoding, shipped Material or Shader fields, and SVT GTS/GTP reference checks.
---

# Inspect a JNFS package

Use the shipped package as the source of truth. Work offline on the unpacked release directory and put extracted files in a separate output directory. Locate each resource category's `data.manifest` and its sibling `data.N.idx` / `data.N.data` files. A common Windows Player layout is `Game_Data/StreamingAssets/res/common/gameplay`. Search the other categories when the target path is missing. Keep the package version and category with each finding.

Run the bundled scripts with Python 3.10 or newer. Paths below are relative to this skill directory.

## Locate and extract

```powershell
python -X utf8 scripts/jnfs_extract.py --root '<category-directory>' --contains 'target.mat'
python -X utf8 scripts/jnfs_extract.py --root '<category-directory>' --path 'jnfs/full/path/target.mat' --out '<output-directory>'
```

The first command lists matching manifest rows. Use `--prefix svt/` to list the SVT namespace and repeat `--path` to select multiple exact resource paths. Extraction requires exact paths, checks index ranges and encoded MD5, checks decoded size, and reports decoded SHA-256. The extractor supports raw data and JNTE chunks of type 0 or 3. For type 3, it restores the custom Zstd magic and frame content size, then decompresses with a local libzstd DLL. It checks the usual Git for Windows location or accepts `--zstd-dll '<full-path>'`. Use the package's matching engine source to investigate any unsupported magic, chunk type, or index layout.

## Inspect a serialized Material or Shader

```powershell
python -X utf8 scripts/unity_serialized.py '<extracted-file>' --common-strings '<matching-engine>/Runtime/Containers/CommonStrings.h' --class-id 21
```

The parser supports little-endian Unity SerializedFile v22 with an embedded Type Tree and the matching engine common string table. Material class ID is 21 and Shader is 48. Output includes object offsets, parsed fields, and the external reference table. Use `--field m_BuildTextureStacks` for a concise material dump. Follow `m_Shader.m_FileID` into the 1-based external table (`0` means the same file), then select `m_Shader.m_PathID` with `--path-id` in the extracted Shader. Use `--field m_ParsedForm.m_PropInfo` to inspect `TextureStack.*` attributes. The Shader parser stops after `m_ParsedForm` by default to avoid reading shader blobs.

## Align a material with SVT data

Use the stored `m_BuildTextureStacks` pairs to look up `svt/<group>.gts` and `svt/<group>-<item>.gtp`. Search the item across groups to detect a group change. Extract the candidate GTS and inspect its internal entries and page references:

```powershell
python -X utf8 scripts/gts_inspect.py '<extracted-group.gts>' --item '<item-hash>'
```

This inspects Granite GTS v6 metadata and page names. Extract the GTP separately to verify its package bytes. An absent exact pair can result from a changed group, a changed item, or a missing artifact. Follow the same-package Shader to check the stack layout and separate observed serialized fields from reconstructed hash inputs. If stack texture PPtrs were stripped from the built material, identify candidate GUIDs from source assets and label any original-engine hash recomputation as corroboration.
