---
name: windows-google-ai-proxy
description: 在 Windows 上评估、配置、验证或撤销 Gemini 网页端和 Google Antigravity 桌面版、IDE 的公司 HTTP 代理分流。适用于 Chrome 按域名、Antigravity 按启动进程走内网代理，同时保留系统代理设置，并验证真实对话。
---

# Windows 上的 Gemini 与 Antigravity 分流

用户问可行性时只做只读探测。要求配置时处理指定的产品；要求验证对话时使用相应产品的真实界面。以下模板对应[飞书原方案](https://bytedance.larkoffice.com/wiki/L6Z2w09HViUWYYkldJPcFy6Fn8s)，默认上游为 `http://sys-proxy-rd-relay.byted.org:8118`。使用其他上游时同步调整所选模板。

## 确认现场

- 给定飞书链接时先读该页，核对上游和域名规则。如果网页需要登录而本机有已授权的 Lark CLI，可用 `lark-cli docs +fetch --doc '<原链接>' --doc-format markdown` 读取。
- 记录 Windows 当前用户 Internet Settings 的 `ProxyEnable`、`ProxyServer`、`AutoConfigURL`，以及 `netsh winhttp show proxy` 的输出。以配置前后的值为准。将代理变量限定在启动器进程内。
- 用 `Resolve-DnsName` 查本机实际解析结果。用下面的命令确认代理接受 HTTPS CONNECT，并能向 Gemini 返回有效的 HTTPS 响应。需要核对地区时，经相同代理访问 YouTube，读取 `INNERTUBE_CONTEXT_GL`。将它作为 YouTube 对出口地区的判断，账号资格和模型可用性另行验证。

```powershell
$relay = 'http://sys-proxy-rd-relay.byted.org:8118'
curl.exe -q --noproxy localhost --proxy $relay --connect-timeout 5 --max-time 15 -sS -o NUL -w 'CONNECT=%{http_connect} HTTP=%{http_code} TLS=%{ssl_verify_result}\n' https://gemini.google.com/
```

## Gemini 网页端

1. 查 Chrome 实际使用的配置文件、代理扩展、`chrome://policy` 中生效的代理策略，以及 Windows 上 HKCU/HKLM 的 Chrome 代理策略。用户指定 FoxyProxy 时，沿用扩展并增量添加原文五组域名规则；已有其他规则时先备份。若用户要求只改一个 Chrome 配置文件，也使用配置文件级方案。
2. 当前 Windows 用户下的 Chrome 都应采用同一规则，且现有路由兼容时，可使用 [google-ai.pac](assets/google-ai.pac)。它匹配 Gemini、Antigravity、Google One 和 Gemini 网页后端，其他域名直连。若已有系统 PAC、手动代理或组织策略，先确认未命中的办公流量仍能沿用原路径。保留现有组织策略。
3. 无冲突时，把 PAC 的 UTF-8 字节编码成 `data:application/x-ns-proxy-autoconfig;base64,…`，将下列对象序列化为紧凑 JSON 后写入 `HKCU\Software\Policies\Google\Chrome` 的 **REG_SZ** 值 `ProxySettings`。将原值是否存在、类型、内容和这次写入值存到当前用户的回退备份中。若现有策略与目标等效，直接验证，保留首次备份。

   ```powershell
   # $pacPath 指向本次要部署的 PAC 文件。
   $pacUrl = 'data:application/x-ns-proxy-autoconfig;base64,' +
       [Convert]::ToBase64String([IO.File]::ReadAllBytes($pacPath))
   $policy = @{ ProxyMode = 'pac_script'; ProxyPacUrl = $pacUrl } | ConvertTo-Json -Compress
   ```

4. 在实际使用的 Chrome 配置文件中查看 `chrome://policy`，必要时点“重新加载政策”，核对 `ProxySettings` 的来源、内容和状态。扩展路线则核对当前配置文件已开启“按规则代理”。

## Antigravity 桌面版和 IDE

1. 从卸载注册信息和实际快捷方式定位两个产品的 EXE。枚举当前用户的桌面、开始菜单及正在使用的固定入口，使用 Windows 已知文件夹解析重定向路径。分别记录快捷方式的目标、参数、工作目录和图标。
2. 将 [LaunchAntigravity.vbs](assets/LaunchAntigravity.vbs) 复制到稳定的用户目录，如 `%LOCALAPPDATA%\GoogleAIProxy`。核实其中两个程序路径与本机安装一致，按需调整部署副本。它为 Electron 指定代理，为后台子进程设置 `HTTP_PROXY`、`HTTPS_PROXY` 和 `NO_PROXY`，保留回环及列出的公司内网域名直连。此配置也会被从应用启动的子进程继承。
3. 对普通无参数的入口，先按来源分别备份原始 `.lnk`，再以 `WScript.Shell.CreateShortcut` 编辑。目标为 `%SystemRoot%\System32\wscript.exe`，参数为 `"<启动器的实际绝对路径>" desktop` 或 `"<启动器的实际绝对路径>" ide`；保留工作目录和原图标。已有启动参数、特殊目标或共用入口时，保留原入口，创建当前用户专用的代理快捷方式，或明确保留原参数语义后再修改。发现已有匹配配置时复用，保留原始备份。
4. 保存后重新读取快捷方式核对目标和参数，从该入口启动。正在工作的 Electron 单实例可能复用旧进程，等用户方便正常退出后重开。直接启动 EXE 或单独运行 `agy` 的路径需分别验证。

## 验证与回退

- **浏览器路由。** 可用新的临时 Chrome 数据目录和 `--headless --disable-background-networking --no-first-run --log-net-log=<临时文件> --timeout=6000 --dump-dom https://gemini.google.com/` 发起无账号探测，另传 `--user-data-dir=<临时目录>`。用下方脚本核对同一请求源的域名和代理决策。直连对照可选用此次日志中确实出现的资源域名。对扩展方案，新的空白配置文件不含扩展，应在装有扩展的配置文件检查。保留最小诊断结果，避免分享完整网络日志。

  ```powershell
  python scripts/check_netlog.py <network.json> --relay sys-proxy-rd-relay.byted.org:8118 --direct-host www.gstatic.com
  ```

- **桌面路由。** 在请求期间用 `Get-NetTCPConnection` 或 `netstat -ano` 检查到当前代理地址和端口的连接，把 PID 对应到可执行文件完整路径。分别核对桌面版的 `language_server.exe` 和 IDE 实际使用的后端（可能是 `agy.exe`）；端口连通、主页返回 200 和登录成功分别只证明对应环节。
- **真实对话。** Gemini 使用已登录配置文件里的新对话或临时对话。桌面版选 `No Project`；IDE 可用无项目窗口。发一个无需工具的算术问题，按需追问一次，看清模型回复。用户正在操作时保留其草稿和焦点；若可观察到配置后新发的问题和对应回复，也可注明是观察验证。遇到登录或首次隐私选项需用户处理时，继续其他端的验证，并单列该端的进度。
- **交付与回退。** 逐端报告配置入口、实际路由证据与回复，比较 Windows 代理前后状态。撤销时仅在现值仍是本次配置时恢复原策略；原值不存在时仅删除该值。按来源恢复原快捷方式或移除新建的专用入口；先确认没有其他入口引用部署副本。发现后来修改的值或入口时保留并说明。
