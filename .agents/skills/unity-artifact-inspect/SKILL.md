---
name: unity-artifact-inspect
description: 查询 Unity project 中 asset 的 GUID、路径、引用关系、Library artifact 文件、binary2text 文本，或检查资源索引异常。触发场景包括："查 AssetDatabase"、"查 guid/path"、"xxx.mat / prefab / fbx 引用了哪些资源"、"依赖关系"、"resolve artifact"、"这个 Library 文件是哪个 asset"、"binary2text 这个资源"、用户提供 .meta、资源文件、Library/Artifacts 路径、GUID 或 Unity project 根目录。
---

# Unity Artifact Inspect

默认使用仓库内的 assetdb-cli 读取磁盘快照。将 `$SkillDir` 设为本 `SKILL.md` 所在目录的绝对路径。

```powershell
$ASSETDB = Join-Path $SkillDir "..\..\..\tools\assetdb-cli\assetdb.cmd"
```

这个 CLI 读取 `.meta`、`Assets/`、`Packages/`、`Library/PackageCache/`、`Library/ArtifactDB`、`Library/Artifacts/` 和文本序列化资源。它不是 Editor 内实时 AssetDatabase；如果 Editor 正在 import，查询结果以磁盘上已经落盘的 Library 为准。

## Agent 默认流程

1. 先确认 Unity 工程根目录，必须包含 `Assets/`。
2. 面向 Agent 的调用一律加 `--json`，优先消费结构化字段，不解析人类输出。
3. 查路径/GUID 用 `search` 或 `index`。
4. 查资源引用用 `refs`。YAML 资源直接读源文件；二进制资源会走 `ArtifactDB -> Library/Artifacts -> binary2text`。
5. 查导入产物用 `resolve`。
6. 查索引健康度用 `doctor`。

## 常用命令

```powershell
& $ASSETDB --json index  <project>
& $ASSETDB --json search <project> "rock" --type mat --folder Assets
& $ASSETDB --json doctor <project>
& $ASSETDB --json refs   <project> "Assets/Path/Asset.prefab"
& $ASSETDB --json resolve <project> "Assets/Path/Model.fbx"
& $ASSETDB --json inspect <project> "Assets/Path/Model.fbx"
```

`target` 支持：

- 32 位 GUID
- 工程相对路径，例如 `Assets/Foo/Bar.prefab`
- 绝对路径
- `.meta` 文件路径

## LMDB dumper 准备

`resolve`、二进制 `refs`、`inspect` 需要 `assetdb-cli\bin\unity_lmdb_dump.exe`。如果 JSON 错误码是 `dump_exe_not_found`，运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File `
  (Join-Path (Split-Path $ASSETDB) "bin\build-lmdb-dump.ps1") `
  -UnitySourceRoot <Unity源码根目录>
```

脚本从 Unity 源码的 `External\LMDB` 编译，只依赖本机 MSVC C++ 工具链，不依赖 Unity Editor。

## binary2text

`inspect` 和二进制资源的 `refs` 需要 `binary2text.exe`。解析顺序：

1. 命令行 `--bin2text <path>`
2. 环境变量 `UNITY_BINARY2TEXT`
3. `UNITY_SOURCE_ROOT\artifacts\Binary2Text\release_Win64_VS2019\binary2text.exe`
4. 常见 Unity Hub Editor 安装目录

找不到时会返回 JSON 错误码 `binary2text_not_found`。对 YAML 资源查引用不需要 binary2text。

## JSON 输出重点

- `search.results[]`: `guid`、`path`、`type`、`source_root`
- `doctor.summary`: `duplicate_guid_count`、`orphan_meta_count`、`missing_meta_count`
- `resolve`: `guid`、`lmdb_guid`、`artifact_id`、`artifacts[]`
- `refs.references[]`: `guid`、`path`、`status`
- 失败时：`ok=false`，读取 `error.code` 和 `error.message`

## 关键实现约束

GUID 到 artifact 的链路：

```text
.meta guid
  -> 每 byte nibble swap
  -> ArtifactDB.CurrentRevisions 当前 artifactID
  -> ArtifactDB.ArtifactIDToArtifactMetaInfo
  -> producedFiles[].contentHash
  -> Library/Artifacts/<contentHash[0:2]>/<contentHash>
```

磁盘 artifact 文件名是 `producedFiles[].contentHash`，不是 GUID，也不是 artifactID。

## Python 入口

当仓库 CLI 缺失或用户指定 Python 时，参照 [Python CLI 用法](references/python-cli.md) 调用技能自带的 `unity_artifact.py`。支持 `refs`、`resolve`、`inspect`、`index`。此入口使用技能目录下的 LMDB 工具，详细依赖和输出格式见该说明。
