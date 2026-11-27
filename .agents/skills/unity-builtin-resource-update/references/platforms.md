# 平台资源映射与替换

以下映射已从本次 jnunity checkout 的生成、加载和 Support 代码核对；执行时仍以当前分支、Player 配置及最终包体为准。构建主机与目标平台是两个维度：在 Windows 上生成文件，不代表该文件用于 Windows Player。

## 已核对的映射

| 目标 | 生成产物 | 消费位置与核对要点 |
|---|---|---|
| Windows/macOS/Linux Editor | `unity default resources`，由对应构建主机的 `GetBuildTargetForEditor(true)` 生成 | `<editorContentsRoot>/Resources/unity default resources`；Windows 源码 Editor 常见为 `build/WindowsEditor/x64/Release/Data/Resources/...`，macOS 通常在 `.app/Contents/Resources/...`；解析实际进程和 EditorModule 规则 |
| Windows Player | `resources_pc` | 构建 variation 的 `Data/Resources/unity default resources`；成品通常是 `<应用名>_Data/Resources/unity default resources`，以实际 DataFolder 为准 |
| Linux Player | 当前仓库同样使用 `resources_pc` | `LinuxStandaloneSupport.cs` 复制到 variation 的 `Data/Resources/unity default resources`；运行时可查找 `<程序名>_Data`、`DataSource` 或 `Data`，不能只靠扩展名猜路径 |
| macOS Player | `resources_macos` | 模板由 `MacStandaloneSupport.cs` 复制到 `contentsDir/Resources/unity default resources`，Server 模式增加 `Data/`；导出后的 `.app` 位置继续由打包代码及运行加载路径确认 |
| Android Player | `resources_android` | `build/AndroidPlayer/Data/unity default resources` → APK `assets/bin/Data/unity default resources`；开发覆盖单独见 android.md |
| iOS / tvOS / visionOS | `resources_ios` / `resources_tvos` / `resources_visionos` | 对应 trampoline/导出工程的 `Data/unity default resources`，随应用打包；确认最终 app 的资源落点 |
| UWP | `resources_uwp` | 构建输入 `Data/Resources/unity default resources`，经原应用打包流程部署 |
| WebGL | `resources_webgl` | 构建支持目录 `data/unity_default_resources`，运行映射 `Resources/unity_default_resources`；最终通常进入虚拟文件系统的数据产物，不是服务器上一个可随意替换的同名散文件 |
| 其他平台、console、嵌入式 | 对应目标生成的 `resources_*` | 查 `BuildBuiltinAssetBundles.cpp` 的目标和该平台构建模块；平台模块/编译器不可用时改用指定构建环境，不借用 PC 或 Android 文件 |

源码入口：

- `Editor/Src/BuildPipeline/BuildBuiltinAssetBundles.cpp`：Editor 与各 Player 产物的目标平台和序列化标记；Player 与 Editor 数据类型树等选项可能不同。
- `Runtime/Misc/PlayerPaths.cpp`：`kDefaultResourcePath`、`CalculateStandaloneDataFolder()`、资源路径重映射。DataFolder 与 applicationContentsFolder 不一定是同一目录，不要重复拼接 `Data`。
- `Tools/Unity.BuildSystem/Unity.BuildSystem/V2/EditorModule.cs`：Editor 内容根目录下的默认资源复制。
- `PlatformDependent/WinPlayer/WinStandaloneSupport.cs`、`PlatformDependent/OSXPlayer/MacStandaloneSupport.cs`、`PlatformDependent/LinuxStandalone/LinuxStandaloneSupport.cs`：桌面 Player 资源复制。
- `PlatformDependent/AndroidPlayer/Jam/AndroidSupport.cs`、`PlatformDependent/iPhonePlayer/Jam/iOSSupport.cs`、`PlatformDependent/VisionOS/Jam/VisionOSSupport.cs`：移动平台构建输入。
- `PlatformDependent/WebGL/Jam/WebGLSupport.cs` 和 `Tools/Unity.BuildSystem/Unity.BuildSystem/V2/UWPSupport.cs`：WebGL/UWP 资源输入。

## Editor 与可写桌面 Player

1. 从实际 Editor/Player 可执行文件与日志定位内容目录；确认问题是在 Editor、Player 还是两者发生。
2. 停止本次目标进程，备份精确资源文件。暂存新资源、校验哈希后替换，按序列化兼容性同步匹配的引擎。可在任务测试副本中操作，避免覆盖另一项目正在使用的安装目录。
3. Editor 使用 Editor 产物，Player 使用目标平台产物。若修改的是 `unity_builtin_extra` 或 Editor 专用资源，跟踪各自生成和复制流程；更新默认资源并不能覆盖它们。
4. 使用用户指定项目的启动入口重新运行目标引擎；按 AGENTS 需要创建测试启动 `.bat` 时，从该项目的 `UnityStart_win.bat` 派生，保留项目参数并显式指向测试引擎。
5. 核对新进程路径、日志及复现场景；正式打包再核对导出的消费文件，防止构建复制规则重新带回旧资源。

macOS `.app` 或其他签名安装目录中的修改可能使签名失效；在允许的开发副本/构建暂存目录验证，并用原有签名流程生成可部署应用，不将关闭系统安全检查当作替换步骤。

## Apple 移动平台、UWP 与其他封装应用

通常在导出工程或打包暂存目录更新目标资源，再用匹配的引擎和原签名流程构建、部署。不得把 Android 的外部 `patch_so` 目录或 `unity` Intent 参数套用到这些平台。

如果当前平台已实现开发资源覆盖入口，可以沿用，但必须核对编译宏、资源映射发生时机、应用可读路径及启动参数传入方式，再以加载证据验证。新建此入口属于引擎修改，不是单纯复制文件，需在任务授权范围内进行。

不要为了覆盖资源而清用户数据、卸载应用或换用未知签名。正式包验证使用不依赖临时覆盖的配置，明确检查签名/包体状态及真实启动结果。

## WebGL 与网络分发

沿构建代码定位 `resources_webgl` 如何进入 `.data`、压缩文件及 loader 引用。修改构建输入后重新生成相关发布产物，保持压缩内容、文件名/哈希和加载引用一致；未经项目打包支持，不直接十六进制修改封装文件。

仅在已授权的部署环境发布，按项目的资源版本、CDN、HTTP 或 Service Worker 策略处理旧构建缓存；先确认客户端取得本次构建和正确响应内容，再检查场景行为。浏览器手工清缓存只可辅助诊断，不代替正式缓存失效机制。

## GPU 验证工具

依据实际平台和图形 API 选择支持的抓帧/调试工具。例如 Android Vulkan 和 Windows D3D/Vulkan 可在支持的环境使用 RenderDoc；Apple Metal 采用当前项目支持的 Metal/Xcode 抓帧流程；WebGL 采用适合浏览器渲染路径的工具。不要将某工具在一个设备上的成功作为其他平台支持的保证，也不要在没有用户授权的情况下增加整套平台构建或抓帧工作。
