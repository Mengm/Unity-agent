---
name: unity-builtin-resource-update
description: "重建、替换并验证 Unity 引擎内置 Shader 与序列化资源，覆盖 Windows/macOS/Linux Editor 和 Player、Android、iOS/tvOS/visionOS、WebGL 及具备构建支持的其他平台。用于 unity default resources、unity_builtin_extra、内置资源 Transfer 或缓存版本变更，以及仅替换引擎二进制后资源仍旧的问题；不用于普通项目 AssetBundle、Addressables 或仅更新 native 引擎。"
---

# Unity 引擎内置资源更新

沿着“源码 → 生成产物 → 引擎/Player 打包输入 → 最终运行资源”追踪更新，区分文件已部署、运行时已加载、正式包已集成三个结果。根据目标平台选择目录文件替换、已有开发覆盖入口或重新打包，不假设某个平台的热补丁机制在其他平台也存在。

## 先定位资源与目标

从当前任务和环境确认：引擎 checkout/提交、构建主机、目标平台与图形 API、Editor 或 Player、测试项目/安装包、实际进程路径、资源种类、临时验证或正式交付范围。设备、路径和参数从现场解析，不复制历史案例中的固定值。

- 引擎可执行文件、DLL、dylib、so 与内置资源通常是不同产物；更新前者不能证明后者已变化。
- 先查资源生成与消费链，不能只凭同名文件替换：`Runtime/Resources/Assets/DefaultResources`、`Editor/Src/BuildPipeline/BuildBuiltinAssetBundles.cpp`、平台 Support/构建代码、`Runtime/Misc/PlayerPaths.cpp` 及实际包体。
- `unity default resources`、`unity_builtin_extra`、Editor 专用资源使用不同生成入口和消费位置；先确认目标 Shader/对象实际属于哪个文件。
- Editor 产物与各平台 Player 产物不能互换。相同 Unity 版本字符串也不能证明提交、序列化布局及 Shader 平台兼容，尤其涉及 `Transfer` 时。
- 备份当前消费文件、引擎补丁及启动配置；记录来源提交、生成命令、时间、目标平台/API、SHA-256。目标原先不存在也应记录。

按需读取参考资料：

- 各平台资源映射与替换方式：[references/platforms.md](references/platforms.md)。
- Windows 构建主机上的正式生成入口、独立生成命令：[references/generation.md](references/generation.md)。
- Android 开发包覆盖路径、adb 部署及加载核验：[references/android.md](references/android.md)。仅 Android 任务读取此文件。

## 重建与应用资源

遵循当前仓库 AGENTS 的编译、资源版本、项目启动和交付要求；与其他构建 skill 合并为一次工作流，沿用用户明确选择的验证方式和范围。

1. 使用匹配修改源码的 Editor/资源构建工具；需要修改加载入口或序列化代码时，构建匹配的目标引擎。复用已验证且匹配的产物，不因 skill 支持多平台而构建所有 Player。
2. 核实并使用仓库规定的资源生成入口。当前 jnunity 的 `BuildScripts\GenerateBuiltinResources.bat` 在 Windows 主机先生成资源，再执行 `build.pl ... --applyBuildsZip=...`。非 Windows 主机使用当前 checkout 文档规定的等价入口或指定构建环境，不能直接执行 `.bat` 或猜测参数。
3. 检查生成与应用两个阶段的日志和新产物；包装脚本可能没有严格传播中间错误，最后的退出码 `0` 不能证明生成成功。不得接受失败后遗留的旧 ZIP。
4. 按 AGENTS 要求，在需要让缓存失效、尤其是内置数据 `Transfer` 变化时，更新 `Runtime/Export/Application/Application.bindings.cs` 的 `builtinResourceVersion`，完成对应编译检查。清理用户项目缓存不能代替正确的资源版本更新。
5. 检查目标平台/API 的 Shader 编译结果、文件哈希、序列化兼容性和平台产物完整性。生成进程成功退出仍可能伴随 Shader 错误；区分影响目标的错误与其他平台问题并准确报告。
6. 核对生成资源包及最终构建消费目录都已更新。后续引擎构建可能重新展开旧 `Runtime/Resources/builds.zip`，覆盖手工复制的资源；一次 Data/Resources 文件替换不能替代正式资源包更新。

仅当任务限定临时验证且仓库规则允许时，使用 `-buildBuiltinUnityResources -outputpath ...` 生成独立产物；它不自动生成或应用正式 ZIP，也不等于重建了 `unity_builtin_extra`、Editor 专用资源或项目内置资源引用。其他资源的生成选项从当前脚本/源码确认。

生成器对本地 console 资源有警告时，核实对应模块、SDK、Shader 编译器及平台产物是否完整，按要求使用项目构建环境；不要覆盖已知有效的平台资源。按当前 AGENTS 包含/上传所需生成资源，不将旧脚本警告扩大成“永远不提交资源”。

## 选择替换方式

| 目标状态 | 处理方式 |
|---|---|
| 可写的 Editor 安装目录或未封装的桌面 Player 数据目录 | 停止目标进程，备份精确文件，暂存新资源并校验哈希，替换实际消费文件；需要时同步匹配的引擎，再冷启动 |
| 已有且已验证的开发版资源覆盖入口 | 部署到入口要求的位置，以完整参数冷启动；日志确认实际映射。检查编译宏和运行二进制，不只检查源码 |
| 签名应用、受保护安装包或封装资源 | 在构建/暂存目录更新，再沿原有签名与打包流程部署；不假设安装后能直接写入资源或通过改名绕过封装 |
| WebGL 等虚拟文件系统或网络分发产物 | 更新实际数据包及加载引用/压缩文件，按已配置的版本和缓存规则部署；验证客户端加载的构建版本 |
| 缺少目标平台生成能力 | 使用指定的构建环境生成所需平台产物，不能拿另一平台文件改名冒充 |

当前 jnunity 的 `-override-default-resources` 位于 `PLATFORM_ANDROID && UNITY_DEVELOPER_BUILD` 条件内；这是 Android 专属实现，扩展 skill 的平台范围不会扩展引擎参数的可用范围。其他平台优先使用实际支持的文件替换或重新打包方式；若任务确实需要新的覆盖入口，再按授权范围实现并编译验证。

## 验证与回滚

验证至少覆盖：

- **部署**：最终消费文件与本次生成产物哈希一致，匹配的引擎确实位于目标路径；压缩、封装或签名时在相应阶段核对数据，不能仅用整个安装包的哈希替代资源内容核验。
- **加载**：新进程来自预期 Editor/Player；有覆盖入口时检查精确覆盖路径日志，无入口时结合构建清单、实际消费路径/读取证据及运行行为核验。没有序列化不兼容或目标 Shader 错误。
- **行为**：在用户指定项目/复现场景验证。若任务要求 GPU 抓帧，选择该平台实际支持的工具，检查新启动进程产生的新帧中的实际 Shader、资源和输出；离线替换 Shader 后的成功画面只证明方案，不证明部署成功。

数值问题依据数据格式给出误差范围，例如 Packed Skinning 的 CPU/GPU 比较应计入量化误差。目标 draw/dispatch 没有出现的帧不能作为修复证据。只验证了某个平台就只报告该平台，不能因 skill 覆盖多平台而声称跨平台回归通过。

重启、调试器/抓帧回放、进程被回收或工具切换后，重新检查启动参数和资源加载状态。覆盖参数通常不是持久设置，保留可复用的启动命令并说明适用范围。

回滚时停止目标进程，恢复备份资源、匹配引擎和原启动配置，再验证。移除覆盖参数前先确认包内资源与当前引擎兼容；恢复签名/封装应用时使用有效旧产物及既有部署流程。不要用清应用数据、清项目 Library 或整目录删除替代准确回滚。

## 正式交付

- 按仓库要求将生成资源与源码一起纳入变更，必要时包含缓存版本更新；提交范围只覆盖本任务，推送/开 MR 依用户授权和仓库审查流程执行。
- 构建正式包，核验其中的目标资源，并以不依赖临时覆盖目录/参数的方式启动验证，才能声称正式包已集成。
- 报告已完成的层次、验证平台/API、产物位置、加载方式与证据，以及仍需执行的打包或其他平台验证；不把临时验证扩大为已发布。
