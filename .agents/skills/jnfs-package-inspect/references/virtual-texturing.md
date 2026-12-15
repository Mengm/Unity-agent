# 虚拟纹理取证

先明确要验证的关联。可用线索包括 Granite / SVT 调用栈、材质的 `m_BuildTextureStacks`、`svt/` 下的 `.gts` 索引或 `.gtp` 页文件。仅见异步读取失败、通用 PageFiles 字样或构建目录中的日志时，先回到[通用调查](../../unity-squad-core/references/investigation.md)定位失败对象。

## 按问题选取同版证据

- **材质引用了哪组页文件？** 已知材质或 TextureStack 时，可用同版 `BuildSVT.log` 关联纹理集、GTS 索引和候选 GTP 页文件。先复用已有证据。缺少对应关系且已授权时，按 [ADP 独立文件](../../adp-issue-analysis/SKILL.md#独立文件)或 [Alfred 构建归档](../../alfred-issue-analysis/SKILL.md)查实际登记的日志。已有目标路径时可以跳过日志。
- **发布包实际引用什么？** 有同版包体且获准提取时，按 [JNFS 解包与引用核对](../../jnfs-unpack/SKILL.md#align-a-material-with-svt-data)检查材质保存的组和条目标识、GTS 内部引用与 GTP 文件名。日志缺失时也可从包内材质或 GTS 反查。若引用不符，先区分分组变化、条目变化和产物缺失。
- **目标文件是否登记、是否有索引？** 用同版 Build Manifest 按 `InternalPath`、`AssetPath` 和 `Hash` 核对，记录资源版本、分包及 `FileSize`。路径字段为空时按内部路径查清单。按 [JNFS 入包核对](../SKILL.md)检查 `jnfs_verified` 和跳过的索引。分别报告构建日志、清单记录、索引映射与实际数据，前三项均不能证明包内字节完整。
- **读取是否越界或损坏？** 先确认运行时打开的文件及版本。分开 GTP 逻辑偏移和 JNFS 物理区间，分别核对请求长度、实读长度与对应边界。相同偏移不能标识文件，非整页请求不足以证明截断。整文件哈希和内部校验分别取证，缺字节、解析器或格式不受支持时注明未验证项。

只追踪能改变当前判断的关联。若失败文件属于其他资源或调用链排除了虚拟纹理，记录反证并切换调查方向。
