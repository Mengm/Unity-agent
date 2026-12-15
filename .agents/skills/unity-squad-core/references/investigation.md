# 调查闭环：本轮还缺什么证据？

1. 先描述可观察现象、预期行为、事故版本和实际执行路径。分开记录现场事实、源码推断和未验证假设。日志引用时间段，源码引用版本、文件和符号，不传整份材料。
2. 从最有解释力的假设开始，找一个能推翻它的证据。崩溃核对事故构建与首个异常；画面问题核对异常首次出现的位置及资源来源；性能问题核对可比采样；功能问题核对触发条件和正常对照。不要用当前分支代替事故构建，用已提交代替已上线，或用未复现代替已修复。
3. 按下表补证。仍有具体、可用、已授权且可能改变结论的检查时，将它列为 `follow_up` 并继续调查。返工先处理评审异议。没有新输入不重复检索。仅在检查完成、明确受阻或预算用尽时交付剩余缺口。
4. Confirm a cause only when the evidence links the observed failure to the mechanism in the incident version and no material contradiction remains. Require independent review for confirmed causes, complex claims and conflicting evidence. A reviewer may accept an honest inconclusive report; acceptance is not confirmation of the cause.
5. 每单最多 4 轮主查、2 轮复核。连续两轮没有新增证据或达到 30 分钟软预算后不再追加主查。预算不足以解决异议时保留未确认结论，不绕过复核。系统错误与证据不足不同：登录、队列、工具调用或执行状态异常必须阻塞，不交假报告。

## 按缺口补证

按同一设备、事件时间和平台记录事故版本、底包、热更（保留 0）、构建标识与证据位置。分开不同日期、设备和版本组合，禁止笛卡尔积配对。先读适用的共享 Skill，按原任务授权、工作区、排除及显式调用限制做最小只读查询。发现技能不增加权限。

| 缺口 | 先查什么 |
|---|---|
| 工单、现场崩溃 | [JNPM](../../jnpm-cli/SKILL.md) 沿用交接指定 CLI，仅查本单。仅在支持的 iOS/Android 崩溃类型使用 [GPM](../../gpm-crash-analysis/SKILL.md)，Windows 另核现场日志、Dump 和符号 |
| 包体线索、App ID、独立日志或资源清单 | [ADP](../../adp-issue-analysis/SKILL.md) 按已知组合查候选，核实版本和分页。已知 ID 用 `files`，按授权用 `download_evidence.py` 单取日志、Manifest 或索引，不预读整包技能 |
| 构建、分支、提交、阶段日志、Artifacts | [Alfred](../../alfred-issue-analysis/SKILL.md) 查记录、阶段日志和归档。仅需引擎提交时先用 ADP 的 `trace_engine_revision.py` |
| 资源缺失、读取失败、JNFS、Streaming | [JNFS 入包核对](../../jnfs-package-inspect/SKILL.md) 对照同版清单和已有索引 |
| 尚无对应能力 | 先用 [find-local-skill](../../find-local-skill/SKILL.md) 按缺口查找，再判定是否缺工具。共享优先，T3 仅补项目独有能力 |

按当前缺口选择一条路径，已知能力不重复检索。以下技能延后加载。

- 确需整包下载、解压、安装或启动时，按已确认的平台只选 [PC ZIP](../../download-run-pc-zip/SKILL.md) 或 [Android APK](../../download-install-apk/SKILL.md)。不用默认包。
- 仅在分析打包失败、深入解析 BuildPlayer 日志或做打包预检时读取[打包流程](../../unity-build-packaging/SKILL.md)。常规追溯和阶段日志查询留在 Alfred。

每项内部记录「缺口、查询依据及范围、状态、结果与证据位置、下一步或阻塞原因」。已核实用 `available`，完整查过指定范围无记录用 `not_found`，多个候选用 `ambiguous`，缺必要条件用 `missing_input`，无权限或认证失败用 `permission_denied`，超出授权用 `requires_authorization`，能力不支持用 `unsupported`，执行或业务响应异常用 `tool_error`。分页上限、损坏元数据、跳过的索引均注明覆盖不完整，不能据此判不存在。系统异常仍按第 5 条阻塞。内部记录不改机器回执。

## 从事故包到资源

1. ADP App ID → 详情、有效 ZIP/APK 文件名与构建标识 → 经验证的 `alfred_build_url` 或等效标识 → Alfred Job Path + Build ID。交叉核对构建时间、分支、平台、配置、引擎 Git Revision、项目 P4 CL、资源版本和 Artifacts。未记录的不推算。分开构建成功、产物生成、上传 ADP、资源发布与设备实际安装。当前源码只提供假设。
   - 缺引擎 Revision 且已授权读日志时，按 [Alfred 的 Windows 引擎追溯步骤](../../alfred-issue-analysis/SKILL.md#t3-windows-引擎-git-revision)核对打包日志、对应平台的 Player 文件 CL 和引擎构建日志。区分同流其他平台的提交和流水线脚本版本。
2. 遇 Granite、SVT、Virtual Texturing、PageFiles、GTS、GTP 或异步读取失败，先找对应构建的 Build Manifest 和实际产物记录。用 BuildSVT.log 定位材质 / TextureStack → GTS 索引 → GTP 页文件，再按 InternalPath、AssetPath、Hash 查清单和 JNFS 映射。日志不能证明入包。按能力核对逻辑长度、实际长度和校验值。GTP 逻辑偏移与 JNFS 物理偏移、内部校验与整文件哈希分开。缺二进制解析器则记录缺口。
3. 读取日志中的长度是请求量，实读量须另证。相同偏移不能证明同一文件，请求不足整页不能单独证明短读或截断。
4. 仅获元数据查询授权时只查记录。修复测试交接已授权的下载、解压、安装、启动、复现和测试直接执行，不重复申请。优先取对应 App ID 的独立日志和清单，复用同版文件，在工程外独立目录分析。修改工程、提交、发布和关单分别核对批准。不同服务凭据隔离，报告仅留脱敏标识。
