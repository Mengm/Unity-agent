# 认证/SSO

```bash
bytedcli auth login
bytedcli auth login --session
bytedcli auth login --session --feishu
bytedcli auth login --session --auto
bytedcli auth login --session --session-method browser-cookie --browser vivaldi --yes
bytedcli auth login --session --session-method interactive-browser --yes
bytedcli --site i18n-bd --json auth login --session --session-method interactive-browser --yes
bytedcli auth login --session --session-method password --username demo.user
bytedcli auth login --session --session-method password --username demo.user --mfa-method email
bytedcli --site i18n-tt auth login --session --session-method password --mfa-method feilian_push
bytedcli auth export --out ~/sample-bytedcli-backup.json.gz
bytedcli auth import --from ~/sample-bytedcli-backup.json.gz
bytedcli auth export-session --out ./sample-sso-session.json
bytedcli auth import-session --from ./sample-sso-session.json
bytedcli auth clear --dry-run
bytedcli auth clear --yes
bytedcli --json auth login --begin
bytedcli --json auth login --complete <token>
bytedcli auth login --no-terminal-qr
bytedcli auth login --qr-image
bytedcli --json auth login
bytedcli auth status
bytedcli auth userinfo
bytedcli auth logout
bytedcli --site i18n-tt auth app set --access-key-id sample-ak
bytedcli --site i18n-tt auth app status --refresh
bytedcli --site i18n-tt auth app clear --yes
```

单次以指定 ByteCloud 用户身份执行命令时，不把 JWT 直接放进 argv。使用 POSIX
owner-only（例如 `0600` / `0400`）的单行文件，或用 `-` 从非 TTY stdin 读取；两个全局参数都放在 domain 前：

```bash
bytedcli --site cn --bytecloud-user-jwt-file ./sample-user.jwt \
  --json bits release get --ticket-id <release-ticket-id>
printf '%s' "$BORROWED_BYTECLOUD_JWT" | bytedcli --site cn --bytecloud-user-jwt-file - --json auth userinfo
```

该 override 只在当前命令内存中有效，优先于 JWT 环境变量、持久化 override 与本地
session；它与 `--as app` / `BYTECLOUD_AUTH_AS=app` 互斥，site/host 不匹配时 fail closed。它只覆盖经
`SSOClient` 获取 ByteCloud user JWT 的进程内请求，不自动替换任意 browser cookie、PAT、
平台 token，也不自动改写 `username` / `operator` 等业务字段。显式执行
`--site <site> --json auth get-titan-passport-id` 时会使用该 user JWT 换取 Titan
Passport。外部 companion 默认不继承；只有显式解析并等待 child 的受审 proxy 才会转交。
共享 MCP tools 会拒绝该参数；借用身份只能直接运行 CLI。
`auth` domain 只允许借用身份执行 `status`、`userinfo` 和 token 读取；本地 login/logout/app/session/override 管理会拒绝该参数。

## Titan Passport 鉴权

当 Agent 需要调用依赖 `titan_passport_id` Cookie 的内部 HTTP API 时，使用
`auth get-titan-passport-id` 按全局 `--site` 获取凭据。不要传目标 URL；issuer 只由
site 决定。

### Agent 标准流程

始终显式传 `--site`，并优先使用 JSON 输出：

```bash
# 先做无副作用状态检查
bytedcli --site i18n-bd --json auth status

# 获取完整 Titan Passport ID
bytedcli --site i18n-bd --json auth get-titan-passport-id
```

成功时从 `data.titan_passport_id` 读取完整值，并确认 `data.site` 是目标 site。JSON
模式会返回完整凭据，不需要 `--reveal-token`。文本模式默认脱敏；只有确实需要把完整值
输出到终端时才加 `--reveal-token`。

将凭据用于原始 HTTP 请求时，发送：

```text
Cookie: titan_passport_id=<data.titan_passport_id>
```

如果 bytedcli 已有对应业务命令，优先直接调用业务命令；它会在内部完成 Titan 换票和
Cookie 注入。只有调用未封装的 API、调试认证链路，或下游明确要求 Titan Passport ID
时才显式执行 token-read 命令。

### Site 与 issuer

| `--site`                | Titan issuer           |
| ----------------------- | ---------------------- |
| `cn`                    | `do.bytedance.net`     |
| `boe`                   | `do-boe.bytedance.net` |
| `i18n`, `i18n-bd`       | `do-mybd.byteintl.net` |
| `i18n-tt`               | `do-sg.tiktok-row.net` |
| `us-ttp`, `us-ttp-usts` | `do.tiktok-usts.net`   |
| `us-ttp-bdee`           | `do-us.tiktok-row.net` |
| `eu-ttp`                | `do.tiktok-eu.net`     |

以上是 site 默认 issuer；目标 host 有专属映射时优先使用 host 映射。US Dataleap 办公控制台 `dataleap-tx.tiktok-row.net` 使用 `do-us.tiktok-row.net`，BDEE API `dataleap-bdee.tiktok-us.net` 使用 `do.tiktok-us.net`，US-TTP 生产内网 `dataleap-tx.tiktokd.net` 使用 `do.tiktokd.net`。控制台登录成功不代表 BDEE API 从当前网络可达。

全局 site 别名会先归一化：

- `usttp` → `us-ttp`
- `usttpbdee` → `us-ttp-bdee`
- `usttpusts` → `us-ttp-usts`
- `eu-ttp-limited`, `eu-ttp-full` → `eu-ttp`

不要根据目标服务 URL 猜 issuer，也不要漏传 `--site` 后接受默认 `cn`。

### 身份与恢复

- Titan 换票使用当前 site 可解析到的 ByteCloud user JWT。先执行同 site 的
  `--json auth status`；只有明确返回未登录时才触发登录。
- 借用指定用户身份时，把 `--bytecloud-user-jwt-file` 放在 `auth` domain 前。显式
  `auth get-titan-passport-id` 会使用该 user JWT 换取 Titan Passport：

```bash
bytedcli --site i18n-bd --bytecloud-user-jwt-file ./user.jwt \
  --json auth get-titan-passport-id
```

- 普通业务命令不会因为存在 borrowed JWT 就自动改写任意 browser cookie 或平台
  session；只有显式接入 ByteCloud user JWT/Titan helper 的链路会使用它。
- 凭据疑似过期、issuer 切换后仍命中旧缓存，或服务明确返回 Titan 未授权时，追加
  `--force-refresh` 重试一次：

```bash
bytedcli --site i18n-bd --json auth get-titan-passport-id --force-refresh
```

- `Not authenticated` 表示当前 site 没有可用的 ByteCloud 用户身份。按主 Skill 的
  Before login 流程检查并登录同一个 site，不要切到 `cn` 碰运气。
- 网络、DNS、代理或 TLS 错误不是登录失效。不要因此执行 `auth logout` 或反复登录。

### 安全要求

- `titan_passport_id` 是完整用户凭据。不要写入日志、聊天、错误消息、命令参数或代码。
- Agent 解析 JSON 后只把值放入目标请求的 Cookie header，不回显该值。
- 展示诊断结果时只报告 site、issuer、状态和错误码；不得展示完整 ID。
- 不要把 Titan Passport 持久化到项目文件。使用 bytedcli 自身的权限受控缓存。

`auth status` 的 JSON 与文本输出始终包含 domain-scoped `zti_jwt`（`zti_jwt.site` 是当前选中 auth site）。未设置 `BYTEDCLI_USE_ZTI_JWT=1` 时 `state` 为 `opt_in_required`，ByteCloud JWT 只走个人 SSO。启用该开关后，显式 `BYTEDCLI_NETWORK_PROFILE=office` 始终关闭 ZTI；否则必须显式指定 `BYTEDCLI_NETWORK_PROFILE=prod` 或 `isProductRuntime()` 为真，并且存在 `SEC_TOKEN_STRING` / `SEC_TOKEN_PATH`、当前站点受支持，`state` 才可能是 `available` / `ready` / `error`；其它情况为 `disabled_network` / `unsupported_site` / `unavailable`。Aeolus Query Editor 显式 `useZti: false`。ZTI 不可用或失败时回退个人 SSO / ByteCloud Auth auto。JSON 的 `zti_jwt` 还包含 `scope: "bytecloud_jwt"`、`opt_out: ["aeolus-query-editor"]` 与 `consumer_site_resolution: "per_request"`：各命令按自身 route/origin 解析 JWT credential site，而不是使用 `zti_jwt.site`（所选 auth CLI site）。

`isProductRuntime()` 按顺序判断：`TESTING_PREFIX=offline` → false；Doubao Office（`DOUBAO_OFFICE_AGENT_NAME` / `DOUBAO_OFFICE_APP_ID` 任一 trim 后非空）→ false；完整 AIME 组合（`AIME_USER_CLOUD_JWT`、`AIME_WORKSPACE_PATH`、`AIME_CURRENT_USER` 均 trim 后非空）→ true；BOE IDC（`boe` / `boei18n` / `boexfl` / `boettp`）→ false；否则返回 `Boolean(IS_PROD_RUNTIME) || Boolean(SERVICE_ENV)`。Doubao Office 只抑制隐式生产运行时判断，不覆盖显式 `prod`；opt-in、ZTI 凭据和支持站点仍是必要条件。

`auth login --session` 会先通过 CAS 换票探活，只有 CAS 确实签发 service ticket 时才复用本地 SSO browser session；登录页跳转或明确 4xx 会视为失效，网络错误、5xx 与异常协议响应会直接报错且不会清理本地 session。只有本地 session 不可用时才会按当前站点的默认 session method 继续获取新的浏览器态 session。显式传入 `--session-method` 或 `--browser` 会跳过旧 session 复用，按指定方式重新获取 session；这也是旧会话异常时的推荐恢复方式。
`auth login --session --feishu` 只在 `cn` 站点可用，会切到飞书二维码 / OAuth 路径；阻塞式二维码路径会复用同一次飞书扫码，同时准备 SSO browser session 和额外的 Feishu web session。JSON 模式下，非 `qr` 的 session method 可以复用已有 Feishu web session，但不能新建 Feishu web session；需要新建时改用 `--session-method qr`，或去掉 `--json` 以展示额外的飞书二维码。已有 Feishu web session 探活只有在明确 4xx 或登录跳转时才判为失效；网络错误、5xx 与异常协议响应会报错并保留本地 session。成功输出会分别报告 `feishu_web_session_ready` 与 `meego_goapi_session_ready`，前者不能替代后者。
普通 SSO 二维码链路可能包含 `lark_applink_url`，用于在 PC 飞书打开同一个二维码页面。`--session --feishu` 的 applink 只会在点击方客户端打开 OAuth 页面，不能批准 CLI 正在轮询的二维码 challenge；Agent 必须展示 `qr_image_path` 并让用户用手机飞书扫码。
默认执行 `auth login --session` 且没有通过 CAS 校验的可复用 session 时，CLI 会使用 `qr` 获取新 session；如果当前站点不支持 QR，交互终端下会弹出 `qr`/`browser-cookie`/`interactive-browser`/`password` 菜单让用户临时选一个，并提示下次加 `--auto` 让 CLI 自动挑一条可用路径。`qr` 在所有 site 上都可以显式尝试，但它是否可用取决于具体账号/环境，部分用户可能失败。
显式加上 `--auto` 后，CLI 才会自动选择一条 session 登录路径：若检测到本机浏览器 cookie store，会优先尝试 `browser-cookie`；否则回退到 `qr`。在 `cn` 站点，browser-cookie miss 后会直接回退到普通 SSO `qr`；只有显式加 `--feishu` 才会走飞书扫码路径。其他站点的 `--auto` 才会继续回退到 `interactive-browser`。但在 macOS 的 JSON/非交互环境中，如果没有显式 `--yes`，CLI 会避免无提示触发 Keychain 访问，改为回退到 `qr`。
显式选择 `browser-cookie` 时，CLI 会检测本机支持的浏览器 cookie store；如果发现多个，会继续让用户选择具体浏览器；如果只有一个，则直接使用该浏览器。与 `--feishu` 组合时，若 Feishu HTTP bootstrap 无法取得 Meego 会话，CLI 会在既有 `--yes` 授权范围内从所选浏览器查找完整的 Meego 六字段 Cookie，仅在 `/user/profile` 探活成功后写入私有 cache；Cookie 值不进入日志或输出。显式 `browser-cookie` 失败时不会再自动回退到 `interactive-browser`；若需要这种兜底行为，请改用 `--auto`，或显式切到 `--session-method interactive-browser`。显式选择 `browser-cookie` 或 `interactive-browser` 时，CLI 会先说明即将执行的动作，再要求二次确认；在 JSON/非交互环境中，需要显式追加 `--session-method` 或 `--auto`，其中显式 `browser-cookie` / `interactive-browser` 都需要 `--yes`，而 `--browser` 只在可能同时检测到多个支持浏览器时才需要。
Linux 上同时没有 `DISPLAY` 与 `WAYLAND_DISPLAY` 时，`interactive-browser` 只会为 ByteDance SSO 自动使用 headless Chrome；必要时用 `BYTEDCLI_BROWSER_EXECUTABLE_PATH` 指向可执行的 Chrome/Chromium。CLI 只会把未登录的 SSO 页面写入权限为 `0600` 的 PNG，不会截取登录后的业务页面；`--qr-image [path]` 可指定路径。JSON 模式会立即在 stderr 发出 `qr_image_ready` 事件，成功结果也会返回 `qr_image_path`。TikTok SSO 是账号密码登录页，静态截图无法安全完成登录：无 GUI 时会立即报 `AUTH_INTERACTIVE_BROWSER_GUI_REQUIRED`，不会启动浏览器或生成截图；请在有 `DISPLAY`/`WAYLAND_DISPLAY` 的机器上登录后用 `auth export-session` / `auth import-session` 迁移会话。
显式选择 `password` 时，支持 ByteDance SSO（`cn` / `i18n-bd`）与 TikTok SSO（i18n TikTok 站点，如 `i18n-tt`）；`--username` 可传邮箱前缀或完整邮箱，密码和多因子验证码从终端读取且不会存储，只保存最终 SSO browser session。密码登录支持 `--mfa-method email|sms|otp|feilian_push`；省略且有多个可用方式时会提示选择。`feilian_push` 不需要验证码：先在飞连批准本次登录请求，再回终端按 Enter。通行密钥 / FIDO2 安全密钥需要 `--session-method interactive-browser`，不会列入密码登录菜单。

`otp` 是 TOTP 认证器（不下发验证码）：从当前 SSO 账号绑定的认证器读取当前六位码，不要输入邮件 / 短信码；确认设备自动同步时间，并在验证码刷新后尽快提交。`email` / `sms` 必须选择对应方式，再输入本次下发的最新六位码。验证码保留前导零并忽略空格与制表符；在支持 bracketed paste 的终端中，粘贴换行不会自动提交验证码，粘贴后需按 Enter。终端密码 / 验证码输入会忽略 bracketed-paste 标记。持续失败时保留非敏感错误码与提示排查，不要分享密码、验证码、Cookie 或 JWT。
在开发机或 OpenClaw 等无法直接读取本机浏览器 cookie 的环境，可先在个人电脑执行 `auth export --out <path>`，再在目标环境执行 `auth import --from <path>` 导入全量认证归档。归档包含 bytedcli 数据目录（`~/.local/share/bytedcli/data/`）中的 auth、session、config 类文件；cache 与临时文件不包含在内。
在 AIME 中同时设置 `AIME_WORKSPACE_PATH`、`AIME_CURRENT_USER` 时，数据目录位于 `$AIME_WORKSPACE_PATH/$AIME_CURRENT_USER/.local/share/bytedcli/data/`。豆包工作伙伴运行时约定在设置 `AILY_WORKSPACE` 或 `AILY_WORKSPACE_DIR` 时同时提供非空 `USER`，三者组成数据目录；目录相应位于 `$AILY_WORKSPACE/$USER/.local/share/bytedcli/data/` 或 `$AILY_WORKSPACE_DIR/$USER/.local/share/bytedcli/data/`。两者同时存在时优先使用 `AILY_WORKSPACE`；未提供工作区时单独存在的 `USER` 不会改变存储位置，工作区存在但缺少 `USER` 时也会有意回退到 `~/.local/share/bytedcli/data/`，不会读取 `USERNAME`。完整的 AIME 变量组合优先。

从旧版本升级后，如果登录态仍在 `~/.local/share/bytedcli/data/`，先临时取消 AILY 工作区变量并执行 `auth export --out <path>`，恢复 AILY 环境后再执行 `auth import --from <path>`，将认证信息迁入新目录。
`auth export-session --out <path>` 和 `auth import-session --from <path>` 用于迁移单站点 SSO browser session。`export-session` 依赖当前站点已有一个可复用的本地 browser session，`import-session` 会先校验导入文件与当前站点是否匹配且是否仍可用。
`auth clear` 用于把本机 bytedcli 数据目录里的授权文件全部删掉（auth/session/config 三类，与 `auth export` 一致；cache 不动），默认拒绝执行，必须显式带 `--yes` 或 `--dry-run`；执行后需要重新 `auth login`。适用于换机、账号权限出问题需要彻底重置，或验证登录链路时。`auth logout` 只会清 ByteCloud Auth SDK 当前登录态，不会像 `auth clear` 那样把所有本地授权都拿掉。
应用账号使用 `auth app set --access-key-id <ak>` 配置。SK 不作为命令参数；交互终端会隐藏输入，非交互场景从 stdin 读取，也可通过 `--secret-file` 提供。SDK 按 `--site` 存储 AK/SK，并自动获取、缓存和刷新短期 JWT。
对 agent/脚本，优先使用 `--json auth login --begin` + `--json auth login --complete <token>`，避免阻塞等待人工授权。`--begin` 可选加 `--session`，session 非阻塞链路支持 `--feishu`（仅 `--site cn`）：`--json auth login --begin --session --feishu` 返回 `complete_token`，随后用 `--json auth login --complete <token>` 轮询扫码结果并落地 SSO + Feishu web session。不支持 `--session-method browser-cookie|interactive-browser|password` 或 `--browser`。飞书二维码有效期很短，只在用户准备扫码后执行 `--begin`；将 `qr_image_path` 提供给用户并要求使用手机飞书扫码，随后立即轮询 `--complete`。pending 输出和 `qr_image_ready` 事件里的 `required_action: scan_qr`、`required_action_app: feishu` 是动作依据，`lark_applink_completes_cli_login: false` 表示 applink 不能代替扫码。若返回 `login_status: expired`，执行返回的 `retry_command` 重新生成二维码。
