# ADP 元数据命令

```powershell
$q = Join-Path $SkillDir 'scripts/adp_query.py'
py -3 -B -X utf8 $q search --query 'build-key'
py -3 -B -X utf8 $q search --url 'https://workflow.jn.bytedance.net/adp/projects/t3/apps?page=1&query=build-key'
py -3 -B -X utf8 $q search --platform Windows --adp-version 0.0.36
py -3 -B -X utf8 $q search --project t3 --platform Windows --app-version 0.0.40 --package-version 0.0.36 --hotfix-version 2
py -3 -B -X utf8 $q search --build-metadata 123 --patch-version 40 --file-name 'candidate.zip' --page 1 --page-size 10 --max-pages 3
py -3 -B -X utf8 $q detail --url 'https://workflow.jn.bytedance.net/adp/projects/t3/apps/138255'
py -3 -B -X utf8 $q detail --app-id 138255
py -3 -B -X utf8 $q files --app-id 138255
```

- `--query` 始终是关键词，纯数字也不转换为 App ID。搜索 URL 只接受上例域名及路径、单个 query 和可选 page。不要传入凭据或临时链接。仅在已确认平台编号时用 `--platform-id`。
- 只向 `https://api.jn.bytedance.net/adp/v1/open-api/projects/apps` 发出 GET。详情附加数字 ID。列表使用从 0 开始的 `offset=(page-1)×pageSize` 和 `limit=pageSize`。实测 `page/pageSize/platformId/query` 未产生预期效果，同样参数改页会重复返回前 50 条。未认证请求实测可收到 HTTP 200、业务码 2005，按 permission_denied 处理。项目参考实现用另一条非 OpenAPI 路由，禁止向它转发令牌或回退浏览器认证。
- 这里的页码指 OpenAPI 全局列表页，不保证与网页筛选后页码相同。项目、平台、版本与关键词均在本地过滤。`--query` 在已查记录的版本、构建标识、分支、CL、Alfred 路径及文件名中做不区分大小写的子串比较，不会把网页保存的条件标识还原成筛选条件。不能据此声称复现了网页的检索结果。
- 默认从第 1 页起，最多 3 页，每页 10 条。可配置上限为 10 页、每页 50 条。跳过明确属于其他项目或不符合指定平台的摘要，每个剩余候选再查一次详情。详情明确属于其他项目时停止且不输出其文件。项目字段缺失时只保留待核线索。按授权和剩余时间收窄范围，超预算停止。无 total 时以不足一页判断末页。已知总数矛盾或跨页重叠按工具异常处理。检查 `coverage` 的起止页、起始偏移、实读条数、详情查询数和停止原因。`total_rows` 是跨项目列表总数，不是匹配数。中途起查或封顶都不能断言全量无记录。
- 实测项目和平台路径为 `project.name`、`platform.id`、`platform.name`、`platform.fullName`，兼容扁平字段。T3 PC 样本为 1、StandaloneWindows64、Windows。`--file-name` 精确核对有效文件的 fullName。缺字段留空。用 `--adp-version` 在已查页内比对 majorVersion.minorVersion.patchVersion，单独相符仍为部分匹配。`adp_version_matches_hint` 和 `adp_version_matches_package_hint` 分别指示展示版本是否与客户端、底包线索字面相同，缺值或冲突时留空。不要把 patchVersion 当热更号、把 buildMetadata 当 CL，或把上报版本直接等同于 ADP 版本。WindowsPlayer 是现场标识，Windows 是查询线索。先验证字段语义再认定事故包。
- `pc_packages.active` 和 `pc_packages.deleted` 仅列出匹配 `t3_…_v<展示版本>.<buildMetadata>_….zip` 的主包候选。辅助 ZIP 单独存在时不能证明主包可用。非标准命名需人工核对。
- `project_cl`、`unity_cl`、`resource_cl` 和 `branch` 分别来自 customAttributes 的 `stream_changelist_id`、`stream_unity_changelist_id`、`stream_res_changelist_id` 和 `stream_name`。实测样本的 project_cl 与 buildMetadata 字面相同，仍分别取证。unity_cl 不是引擎 Git Revision。
- `matched_fields` 为字面相符项，`unverified_fields` 为缺证项，`conflicting_fields` 保留列表和详情冲突等歧义。排除已知不符项。仅在完整范围内唯一、具备身份依据和文件、无未核实条件及冲突时为 `exact`，仅指所给条件。单条待核为 `partial`，多条为 `ambiguous`。完整范围没有候选为 `not_found`，范围不完整且无候选为 `incomplete`。文件列表仅代表登记信息，核对 `files_reported`。多个 Alfred 关联保留全部已过滤的路径，不代选。兼容 `/alfred/jobs/t3/…/-/builds/<数字>` 和 `/alfred/projects/t3/jobs/t3/…/-/builds/<数字>` 两种链接。仅对唯一完整的 T3 构建路径提供 `alfred_identity`，也接受单数 `build`。其他格式需另核 Job Path 和 Build ID。
- 退出码 0 表示查询成功，1 表示凭据或权限问题 `permission_denied`、列表路由不可用 `unsupported` 或请求及业务异常 `tool_error`，2 表示输入无效。错误不等同于无记录。禁止打印 Token、原始构建参数、临时文件地址或原始异常响应。

## 独立文件下载

只有单独调用 `scripts/download_evidence.py` 才会请求文件链接。先查 `files`，再按数字 App ID、区分大小写的完整文件名和可选文件 ID 筛选有效文件。支持 `.log`、`.json`、`.manifest`、`.xml`、`.txt`、`.csv`、`.idx`、`.gts`、`.gtp`。整包另走相应平台的流程。仅查元数据时不要调用。

可重复传 `--file-name`，按输入顺序下载。若已知同名文件 ID，用单个 `--file-name` 加 `--file-id`。默认新建临时目录，可用 `--output-dir` 指定独立目录。预先检查所有文件，遇到已存在的目标不覆盖。每项先写临时文件，大小与登记一致才保存，SHA-256 为本地计算值。下载请求只使用 HTTPS，不转发 ADP 凭据或跟随重定向，不解压、不启动。

退出码 0 表示全部成功，2 表示参数无效。退出码 1 时检查 `status` 和 `files`。已成功的文件仍可复用，未完成文件不会作为证据交付。区分 `not_found`、`ambiguous`、`conflict`、`permission_denied` 和 `tool_error`。不要盲目重试整批。

## 引擎追溯

在 ADP 查询环境上额外需要 PowerShell（优先 `pwsh`，找不到时使用 `powershell.exe`）、Alfred Skill 目录的 `alfred.credential.json`和对相关流有读取权限的 `p4` CLI。按[Alfred 追溯步骤](../../alfred-issue-analysis/SKILL.md#t3-windows-引擎-git-revision)只读查询两个构建的详情和指定阶段日志，以及历史流映射、文件和已提交的变更。无需切换工作区、同步文件或下载包体。

```powershell
$trace = Join-Path $SkillDir 'scripts/trace_engine_revision.py'
py -3 -P -B -X utf8 $trace --app-id 138255 144334 144329
# 已获内网日志读取授权时，回归三个直接构建和三个经多级复制的发布包
py -3 -P -B -X utf8 (Join-Path $SkillDir 'tests/live_engine_revision.py') -v
```

单包返回 JSON 对象，多包按输入顺序返回数组。默认按项目 CL 查询当时的 `unity/...` 导入源，独立引擎目录按覆盖分支和引擎同步 CL 查询。`stream_history` 记录 ADP 引擎 CL 和同流上一条提交，`same_revision` 仅用于比较。实际取证用 `snapshot_cl` 时的 `editor_cls` 和 `player_cls` 定位 `platform_cl`，再从该提交说明提取 `git_branch`、`git_revision` 和 `engine_build`。保留 `package_build` 和两次构建的 `stage_nodes` 供复查。

历史映射支持未固定版本的 `import` 和 `import+`。发布流中的 `platform_cl` 可能只是复制提交。此时查 `p4 filelog` 中每个目标文件的 `copy from` 或 `branch from` 精确来源版本，逐级比对 P4 文件摘要，记录 `file_history`。原始平台上传为 `upload_cl`。多来源、摘要不符或超过八层时不返回 SHA。

| status | 含义 |
|---|---|
| `verified` | 打包同步与 Editor 路径、P4 文件与提交说明、引擎源码与提交阶段日志均吻合 |
| `p4_only` | 部分阶段日志返回 404，见 `missing_logs`。提交由 P4 文件和提交说明定位，缺少完整日志交叉验证 |
| `ambiguous` | 证据缺失或冲突，例如不同 Player 变体的 CL 不同。需按实际变体复查 |
| `unsupported`、`permission_denied`、`tool_error` | 平台或参数不支持、权限不足、查询异常。不要代入默认分支或邻近构建 |

前两种状态返回 SHA。任一包未取得 SHA 时退出码为 1，命令行输入无效为 2。自动化若要求完整日志，应逐包检查 `status == "verified"`。实测包均为 T3 StandaloneWindows64。Android、iOS、StandaloneOSX、StandaloneLinux64 的文件路径已在 P4 核对，构建流程仅有模拟测试，需用对应平台的真实包复核。

## T3 PC 现场字段与 ADP 的核对顺序

以目标工作区当前实现为线索，回到对应事故版本复核。以下来源来自 `code/LuaScripts/client/framework/utils/crash_info_report.lua` 的 `_genCustomInfo`。

| 现场字段 | 来源 | 查询限制 |
|---|---|---|
| `curAppVersion` | `bd.appBuildInfo.appVersion`，由 `GameEntry.SetAppBuildInfo` 导出 | 表示当前客户端线索，PC 更新后可与首次安装版本不同 |
| `pkgVersion` | `GameRuntimeUtil.GetPkgVersion()` 缓存或读取包内版本文件 | PC 首次安装版本线索，先单独核对底包，再查更新后的构建 |
| `hotfixVersion` | `bd.global.clientHotfixVersion` 的最大版本号，初值 0 | 运行时信息，不能由 ADP 展示版本或资源 PatchVersion 推算 |

已核对的 T3 Windows OpenAPI 样本没有直接提供 appVersion、packageVersion、hotfixVersion。对应字段缺失时，联合查询仅保留待核线索，不能据此认定版本匹配。

例如现场为 0.0.40 / 0.0.36 / 2 时，分别以 `--adp-version 0.0.36` 和 `--adp-version 0.0.40` 探索已有包及更新候选，保留 2 为现场线索。已读页可以复用，避免相同条件反复请求。只有确认 ADP 明确提供语义对应的字段后才联合使用 `--app-version`、`--package-version` 和 `--hotfix-version` 做字面过滤。仅有展示版本时，不能以联合过滤无结果认定没有事故包。用 ZIP 名、构建标识、Alfred 记录和安装证据独立交叉核实。
