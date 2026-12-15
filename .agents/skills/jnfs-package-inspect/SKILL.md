---
name: jnfs-package-inspect
description: JNFS 包体解析和资源入包检查。按 AssetPath 核对 Build Manifest 资源清单、资源版本与 .idx/.data 包映射。排查虚拟纹理 Granite SVT / Virtual Texturing 资源缺失，关联 TextureStack、BuildSVT.log、.gts 索引和 .gtp 页文件。统计 Streaming 占用，支持 Markdown、Excel 报告和按授权导入飞书。
---

# JNFS Package Inspect

**事故只读调查**先核实构建和资源版本，只用已有且获准读取的 Manifest 和索引，执行下方 `lookup`。不要默认生成报告或导入飞书。新增远程读取、下载、解压、写文件和外发分别核对授权。

用同版清单核对 `InternalPath`、`FileSize` 和 `Hash`，`AssetPath` 为空时直接查清单。查索引时核对 `jnfs_verified` 及跳过文件的警告。`lookup` 返回首个关联的 `.idx`，不读取 `.data` 内容。实际文件长度、物理区间、整文件哈希和内部校验均需另证。

仅在现场调用链、材质字段或资源路径指向虚拟纹理，或用户明确要求核查该类资源时，读[虚拟纹理取证](references/virtual-texturing.md)。普通入包查询直接用下方 `lookup`。

解析 JN 引擎 JNFS 包体 + build manifest JSON，做两件事：

1. **资源类型占用报告** —— 按扩展名 + SVT/Streaming 专项分桶，生成 Markdown + Excel，默认导入为飞书在线表格
2. **入包查询** —— 精确 AssetPath 查询某资产是否打进了包，落在哪个 `.data` 包文件，hash 是多少

## When to use this skill

- 用户提供 `Game_Data` 目录（含 `.idx`/`.data` JNFS 包对）+ build manifest JSON
- 用户问"包体里 xxx 类资源多大 / 多少个"、"哪些类型最占体积"
- 用户问"`Assets/Res/xxx/yyy.prefab` 在不在包里"、"这资产入包没"
- 用户需要 SVT/streaming 数据占比、按 PackageTag (base/gameplay) 拆分
- 用户给一个 manifest 想看它声称的资产是否真在 JNFS 里（cross-check Hash → DataEntry）

## Core data model

JNFS 包体的 FileEntry 只存 `pathHash (U64 BE)`，**单向不可逆**——拿不回原始 AssetPath。所以这个 skill 的核心思路是把 manifest JSON 当作权威路径表：

```
manifest.AssetPath  ──(还原)──>  人类可读的 Unity 资源路径
manifest.Hash       ─────┐
                          │ MD5 (32 hex)
JNFS DataEntry.contentHash┘  ── join key, 双方一致
JNFS FileEntry.contentHash   ── 同一个 hash, 多个 FileEntry 可指向同一 DataEntry (去重)
```

可对照 manifest 总条目数与 JNFS 所有 .idx 的 file_entry 总数（去重前）。条数一致仍需核对具体文件的映射。

## Inputs

| 输入 | 必选 | 说明 |
|---|---|---|
| `manifest.json` | 是 | build manifest JSON 数组，每项含 `AssetPath`、`Hash`、`InternalPath`、`PackageTag`、`FileSize`。例：`StandaloneWindows64_common_full.json` |
| `Game_Data/...` | 否 | JNFS 包体根目录（递归找 `*.idx`）。提供后会做 manifest Hash ↔ JNFS DataEntry 的 cross-check，并把每个资产定位到具体 `.data` 包文件 |

## Workflow

### Mode 1：资源类型占用报告（默认）

```bash
python scripts/jnfs_inspect.py report <manifest.json> \
    [--game-data <Game_Data根目录>] \
    [-o <输出目录>] \
    [--no-xlsx]
```

输出文件（默认 `JnfsReport/`）：

| 文件 | 内容 |
|---|---|
| `report.md` | 总览 + PackageTag 分布 + 特殊分桶 + SVT 纹理集明细 + 扩展名分布 + 缺失审计 |
| `report.json` | 结构化原始报告（用于二次分析） |
| `report.xlsx` | 多 sheet：Overview / ByPackageTag / SpecialBuckets / SVTSets / ByExtension / AllEntries |

**分桶规则**：

特殊分桶（按 InternalPath 优先匹配）：
- `svt` —— Granite Streaming Virtual Texture (`svt/<guid>.gts`、`svt/<guid>-<hash>.gtp`)
- `streaming` / `entity-scenes` / `audio` / `video` / `addressable` / `scene-streaming`

特殊分桶之外按扩展名（`.fbx` / `.prefab` / `.mat` / `.png` / `.asset` / `.shader` / ...）。

SVT 还会按 32-char texture-set GUID 做二级分桶（每个 set 多少 .gts / 多少 .gtp / 总大小），用来定位 SVT 体积大头。

### Mode 2：入包查询（精确 AssetPath）

单个查询：

```bash
python scripts/jnfs_inspect.py lookup <manifest.json> \
    --asset-path "Assets/Res/GUI/StartUp/Start.prefab" \
    [--asset-path "Assets/Res/Other.mat"] \
    [--game-data <Game_Data根目录>] \
    [--json]
```

批量查询（一行一个 AssetPath，`#` 开头视为注释）：

```bash
python scripts/jnfs_inspect.py lookup <manifest.json> \
    --from-file <asset_list.txt> \
    --game-data <Game_Data根目录>
```

输出格式（人读）：

```
[IN ] Assets/Res/GUI/StartUp/Start.prefab
      hash=d77f6da410f736a9fe3aea94f94c64ab  size=10,807  pkg_tag=base  ext=.prefab  special=-
      jnfs=common/base/data.0.idx
[OUT] Assets/Res/Foo/Bar.prefab   (AssetPath not in manifest)
```

退出码 0 仅表示所有 AssetPath 在清单内，任一未找到返回 1。索引核对结果另看 `jnfs_verified`。

`--json` 切换为机器可读输出。

## 飞书表格上传（默认）

报告生成后，默认把 `report.xlsx` 导入为飞书在线电子表格：

```powershell
python scripts/jnfs_inspect.py report <manifest> --game-data <Game_Data> -o <out>

Set-Location <out>
lark-cli drive +import --as user `
    --file ".\report.xlsx" `
    --type sheet `
    --name "JNFS Package Inspect <build-name> <YYYYMMDD>"
```

约束（沿用 `shader-variant-analyzer` 的飞书规则）：
- 类型固定 `sheet`（不是普通文件附件）
- `--as user` 让表格归属当前用户云空间
- `--file` 必须是当前工作目录内的相对路径，先 `cd` 到 output 目录再传 `.\report.xlsx`
- 命名带 build 标识 + 日期，便于多次跑后区分
- 用户明确说"不要飞书"/"只本地"/`--no-xlsx` 时跳过

## 命名约定

| 字段 | 来源 | 说明 |
|---|---|---|
| `AssetPath` | manifest | Unity 项目内的资产路径，部分流式资源（如 SVT）此字段为空 |
| `InternalPath` | manifest | JNFS 内部相对路径（一定有值） |
| `Hash` | manifest | 32-hex MD5，作为 join key |
| `PackageTag` | manifest | 业务分桶（base/gameplay/... 由打包流程定义） |
| `FileSize` | manifest | 单文件原始字节数（未压缩） |

## Examples

将 `ManifestPath` 和 `GameDataDir` 分别设为实际 manifest 文件和包体的 `Game_Data/StreamingAssets/res` 目录。

### 例 1：T3_shiwan PC 包体全览 + 飞书

```powershell
python scripts/jnfs_inspect.py report `
    $ManifestPath `
    --game-data $GameDataDir `
    -o "T3ShiwanReport"

Set-Location "T3ShiwanReport"
lark-cli drive +import --as user --file ".\report.xlsx" --type sheet `
    --name "T3 shiwan JNFS Inspect 20260528"
```

期望（基于 T3_shiwan v0.0.214）：总条目 153,509，SVT 22.31 GB（14 个 set，3,948 个 .gts/.gtp），FBX ~1.23 GB，Material ~10 MB。

### 例 2：审一批资产是否入包

```bash
wanted=$(mktemp) || exit 1
cat > "$wanted" <<EOF
Assets/Res/GUI/StartUp/Start.prefab
Assets/Res/GUI/StartUp/JNSettingInfo.json
Assets/Res/Foo/NotExist.prefab
EOF

python scripts/jnfs_inspect.py lookup \
    "$ManifestPath" \
    --from-file "$wanted" \
    --game-data "$GameDataDir"
```

## Dependencies

- Python 3.7+
- `openpyxl` — Excel 导出（`pip install openpyxl`）。没装时自动跳过 xlsx，仍输出 md/json
- `lark-cli` — 飞书表格导入（按 `lark-shared` 完成 user 身份认证）

## Reference

- `references/jnfs-format.md` —— JNFS .idx / .data / JNTE 二进制格式细节，pathHash 单向性的成因，manifest 字段说明

## 与其他 skill 的配合

- 想看 Shader 变体本身的 keyword 使用 → `shader-variant-analyzer`
- 想做 GPU/渲染问题排查 → `renderdoc-analyze`
- 想看 Unity 项目里某资产的依赖图（不是入包性） → `unity-artifact-inspect`
