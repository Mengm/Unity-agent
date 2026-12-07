# API 与认证

## 哪一种凭据

截至本流程验证的部署：

- `https://upr.unity.cn/api/swagger/doc.json` 声明的服务为 `/open-api`，认证是 **HTTP BasicAuth**。它需要该项目的 Open API 凭据；不能把网站 Cookie 或随意构造的 bearer token 当成 BasicAuth。
- `https://gtl-upr.dailygn.com/report/<uuid>` 的前端使用 **`/backend` + 登录 Cookie**。本 skill 的下载脚本封装这条已验证链路。
- 浏览器登录成功并不自动让独立脚本拥有 Cookie；`shareReport=true` 也不代表所有数据 API 都无需认证。
- HTTP 401/403 或 JSON `invalid login state`：停止依赖此认证的请求，请用户刷新凭据。不要更换身份、猜测 token 或循环访问端点来绕过认证。
- 用户提供 Cookie 时允许在本次任务内存中使用；推荐用户将完整 Cookie 请求头保存到独立本地文件。不能把凭据复制进公共 skill、脚本、manifest 或报告。

脚本支持：

1. `--cookie-file <path>`（优先），文件为一行完整 Cookie 值，允许 `Cookie:` 前缀。
2. `UPR_COOKIE_FILE` 环境变量指向该文件。
3. `UPR_COOKIE` 环境变量持有完整值。

凭据文件不要放在 skill 或报告输出目录内。示例不包含真实凭据。脚本不请求 OpenAI API key，也不发送任何数据到 OpenAI API；模型分析的正常用量与 UPR 的身份认证是两回事。

<a id="local-cookie"></a>
## 用户级凭据文件

仅复用当前用户已授权保存的 `https://gtl-upr.dailygn.com` 凭据。以 `CODEX_HOME` 为根，未配置时使用当前用户的 `~/.codex`。在 PowerShell 中解析文件位置。

```powershell
$codexDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$cookieFile = Join-Path $codexDir 'credentials/upr/gtl-upr.dailygn.com.cookie.txt'
```

每次线上采集均从文件重新读取当前值；会话未指定新凭据、环境变量也未配置时，检查此路径并通过 `--cookie-file` 传给脚本。此凭据只发送到上述 HTTPS origin；其他报告站点需使用各自的凭据。纯离线分析不读取凭据。

Cookie 过期时请用户刷新，并将用户随后提供的新 Cookie 覆盖保存到同一文件；如果用户已直接更新该文件，立即复用，无需再次索取路径。维护时保留用户级路径解析与复用规则，凭据文件保持独立，skill 正文、脚本、报告和分享包均不包含 Cookie 值。

<a id="missing-cookie"></a>
## 缺少／失效 Cookie 时的用户提示

调用本 skill 下载报告前，检查已有授权的会话凭据、用户给定文件和上述环境变量。若没有可用来源，直接给出下面的引导，不先发送无认证的批量请求。将“这份报告”替换为用户的实际 `/report/<uuid>` 链接；路径示例按当前用户目录调整，不在聊天中索取 Cookie 明文。

> 当前没有可用的 UPR Cookie，暂时无法下载报告数据。请按下面步骤获取：
>
> 1. 用 Chrome 或 Edge 打开这份报告，登录并确认能看到报告内容。
> 2. 按 F12，进入 Network／网络，再按 Ctrl+R 刷新。
> 3. 搜索 `backend`，点一个报告数据请求，例如 `/backend/cpu/.../list`。
> 4. 打开 Headers／标头 → Request Headers／请求标头，找到 Cookie，复制完整值。
> 5. 用记事本保存成独立的一行文本文件，例如 `%USERPROFILE%\Downloads\upr-cookie.txt`，然后告诉我实际完整路径。
>
> Cookie 相当于登录凭据，不用贴进聊天，也不要放进公共 skill 或报告目录。收到路径后我继续分析。

如果没有看到 Cookie，确认选中的是已登录报告站点的 `backend` 请求而非静态资源，并在登录完成后刷新。如果浏览器仍显示不了报告，先解决该账号的访问权限，不能通过猜测凭据继续。

失效时将开头改为“当前 Cookie 已失效或认证被拒绝，请重新登录这份报告并更新 Cookie 文件”；收到 `403` 时明确补充“也可能是该账号没有报告权限，请先确认浏览器能正常访问”。用户更新同一路径后复用该路径，不需要重写 skill。已有本地数据的离线统计不受认证状态影响。

## 站点后端 GET 端点

脚本固定请求 report URL 的 HTTPS origin，不跟随重定向。Node `https`，完整 Cookie，`Referer: <origin>/report/<sid>` 和 JSON Accept 的组合已经验证可用。曾有省略环境/请求上下文的 fetch 请求被拒绝，不能据此断言 fetch 本身永远不可用。

| kind | route | 关键区别 |
|---|---|---|
| session | `/backend/sessions/{sid}` | 配置、FrameCount、采集开关 |
| cpu | `/backend/cpu/{sid}/list` | 平行数组 `id/frameIndex/timestamp/frameTime/...Time` |
| summary | `/backend/summary/{sid}` | `summary.avgFrames` 是站点汇总口径 |
| graph | `/backend/graph/{sid}/list` | DrawCalls 等；全零硬件字段可能未采集 |
| names | `/backend/sessions/{sid}/function-trends/function-names?threadName=...` | 先发现标记，避免拿上一版本名称直接查询 |
| trend | `/backend/sessions/{sid}/function-trends?threadName=...&functionName=...` | 完整帧序列；以 CPU 数组位置对齐 |
| frame | `/backend/sessions/{sid}/frames/{databaseId}/function-info?aggregate=true` | **databaseId 来自 CPU.id**；默认 Main Thread；曾观察到 threadName 参数被忽略 |
| flame | `/backend/flame-details/{sid}/{databaseId}?UIIndex={arrayPosition}&frameIndex={actualFrameIndex}&selectedThread=...` | 同时含前后帧；用根节点和时间戳识别实际帧 |

`collect` 顺序读取 session、cpu，然后 summary、Main/Render 函数列表。`get --kind graph` 等按需补充；不默认下载成千上万帧调用树。若端点/schema 不同，检查该部署的实际文档或前端实现，不批量猜路由。

公共 `/open-api` 中的 `/sessions/{sid}/frames/{frameIndex}` 使用文档所称 frameIndex，与上面的 `/backend/.../{databaseId}` 不可混用。公共 `report` 用 `startFrameIndex/endFrameIndex`；`functions/function-statistics` 用 `startFrame/endFrame`、`threadName`、`functionName`、`withDetail`。用户提供 BasicAuth 时可按最新 Swagger 使用公开 API；此脚本没有假装 Cookie 等价于该认证，也没有覆盖公开 API 全功能。

## 数值与结构

- 后端 CPU 的 `*Time` 和函数趋势的 `CPUTime/SelfCPUTime` 为 **微秒**。
- 后端单帧 function-info 的 `TotalTime/SelfTime` 已是 **毫秒**。
- flame 是 evented speedscope 数据；按每个 profile 的 `unit` 转换，通常为 microseconds。
- `timestamp` 为毫秒时间戳；截图 Timestamp 与 Profiler 事件时钟不可直接当成同一种时钟，除非已建立映射。
- 函数 GC 字段通常为字节；不是 GC 回收耗时。
- `shared.frames[index]` 可能含 **`meta`**。即使事件耗时为 0，版本变化、拒绝原因和业务 ID 也有诊断价值。
- metadata 中的 64 位 ID/版本保持原字符串，不强转到可能失精度的 JS number。
- 包含时间、自耗时、跨线程等待之间不能不加区分地求和。重复嵌套的同名 VFX.Update 可能重复累计 inclusive 时间。

## 命令补充

```powershell
# 不在终端输出 Cookie 值
node $uprTool get --report $report --out $out --kind trend --thread 'Render Thread' --function '精确标记名' --cookie-file $credentialFile
node $uprTool analyze --dir $out --first 13488 --output "$out\first-13488-analysis.json"
node $uprTool analyze --dir $out --start 35000 --end 54999 --window 1000 --output "$out\middle-analysis.json"
node $uprTool inspect --input "$out\flame-42013.json" --frame 42013 --match 'Candidates|ActiveFallback|InputChange' --output "$out\frame-evidence.json"
node $uprTool fluctuation --dir $out --wait-file $pendingTrendFile --log-file $logTrendFile --start 35000 --end 54999 --lag 1 --wait-ms 10 --slow-ms 40 --max-frame-ms 100 --max-log-ms 1 --output "$out\cohort.json"
```

最后一个命令的过滤条件全部记录到结果中；相关性与条件分组不能替代事件级根因证据。输出文件名不会含 Cookie、完整请求头或服务端认证错误正文。
