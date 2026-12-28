# Windows SplitFlow｜安装与现场验收

适用于已经获准使用新加坡 Devbox 作为出口、已有企业 SSH 和 MIT Kerberos 配置的 Windows 用户。只对一台已配对的 Windows 电脑和一台独立 Devbox 生效，不建立公共代理。使用前确认网络和数据使用授权。现有用户只需做检查，不要为了测试重装或强制退出应用。

## 已配对客户端：启动与故障区分（2026-12-22）

- `SplitFlow.exe --startup`：Windows 登录时尝试连接。票据过期只提示，不在后台弹出密码窗口。网络中断后按 15、30、60 秒有限重试；仍失败时从托盘重连。
- `SplitFlow.exe --desktop`：桌面和开始菜单的 Antigravity 入口。`agy.cmd` 使用 `SplitFlow.exe --ensure`。两者按需启动托盘，未登录时打开 MIT Kerberos 窗口，认证后自动继续，最多等待三分钟。超时或连接失败不会回退旧中继。已有旧客户端须手动保存并完全退出后再启动。
- Kerberos：申请 24 小时有效期和最多 7 天续期窗口，实际以 KDC 签发为准。已连接的托盘在首次连接后及每 8 小时使用专用缓存执行 `kinit -R`；失败后一小时再检查，不保存密码，不中断已建立的 SSH 会话。超过续期上限或离线至票据过期时需要重新认证。
- 浏览器 PAC：本机已将 `chatgpt.com`、`openai.com`、`oaistatic.com`、`oaiusercontent.com` 和五组 Google 域名的 HTTPS 流量送往 `127.0.0.1:17892`。**Keep the PAC, client and remote allowlists in sync.** 旧版 Devbox 需单独更新白名单；安装器不会改写现有配置，独立指定代理的客户端也不走系统 PAC。
- `--ready` 只检查网络就绪。`agy login --status` 只检查 OAuth。**Verify service eligibility separately with `agy models`.** 如果出现地区拒绝，核对 [官方资格要求](https://antigravity.google/docs/faq/#what-is-google-antigravitys-geographical-availability) 和同一账号的 [Google 条款地区](https://policies.google.com/terms)，不要把公开接口 HTTP 200 当作账号可用的证据。
- 新装脚本不会自动接管第三方快捷方式、PATH 或登录项。应用更新后如果丢失入口，请检查快捷方式是否仍指向 `SplitFlow.exe --desktop`。

## 已安装：直接验收

在仓库根目录用 Windows PowerShell 执行。`-Check` 不启动客户端、不更改网络、不需要新票据。其余接入测试要求托盘已连接。

```powershell
.\tools\windows-splitflow\Install-Windows.ps1 -Check
.\tools\windows-splitflow\Test-Access.ps1
```

要从 Windows 检查已配对的 Devbox，先在托盘选择「登录 Kerberos…」完成认证，再执行以下命令。它在远端临时目录放置本次检查所需的三个文件，执行 `--preview` 和 `--check` 后清理，不安装、不重启、不轮换密钥。如果登录窗口还开着，可以加 `-WaitForLogin` 等待该窗口完成，最长 30 分钟。没有有效登录时检查明确失败，不会尝试其他身份。

```powershell
.\tools\windows-splitflow\Test-Devbox.ps1
```

| 场景 | 操作与合格判据 |
|---|---|
| AGY 真实模型请求 | `Test-Access.ps1 -RunModel` 在临时空目录用 AGY CLI 发送一次固定格式的随机回执请求，会使用模型额度。要求返回值完全一致，并观察到该 CLI 到网关及网关到 SSH 的连接。不会输出对话正文。 |
| Antigravity Desktop | 保存工作并完全退出旧实例。从 SplitFlow 托盘选择「启动应用 → Antigravity Desktop」，然后运行 `Test-Access.ps1 -ObserveDesktop`。按提示在新对话里发送测试句，照实录入回复。脚本检查进程入口与连接，回复由操作人核对；不会自动读取聊天窗口。 |
| 家庭网络 + 飞连 | 在实际家庭网络中连接飞连，确认 Devbox 已启动，再从托盘重新连接。使用下方组合命令。脚本先核对目标路由是否走已连接的 CorpLink 网卡，结束时复查接口；无法证实时按未通过处理。地点需要操作人确认。仅在办公网启动飞连不算家庭验收。 |
| 生命周期回归 | 仅在可中断的测试时段，先手动退出托盘并确认有有效登录，再运行 `Test-Client.ps1`。测试中断它自己启动的 SSH 进程，不中断用户正在用的实例。 |

```powershell
.\tools\windows-splitflow\Test-Access.ps1 -RunModel
.\tools\windows-splitflow\Test-Access.ps1 -ObserveDesktop
# Run this only while physically on the home network, with CorpLink connected.
.\tools\windows-splitflow\Test-Access.ps1 -HomeWithCorpLink -RunModel -ObserveDesktop
```

桌面回复和网络连接是两类证据。连接观测不解密 TLS，也不证明某条消息的内容；若连接太短未被采集，脚本会报告证据不足。CLI 通过不代表 Desktop、IDE 或浏览器通过。

## 新装：准备配对

- Devbox 要求 Debian amd64、systemd、`sudo`、`curl`、`dpkg-deb`、Python 3 和 `ss`。仅在已授权的目标机上本地运行，不要把脚本通过管道交给 root。
- Windows 需要 x64、Windows PowerShell 5.1、.NET 8 Desktop Runtime、.NET SDK 8+ 以及 net8.0 Windows 目标包和 apphost。在线下载使用 WinGet；可改用 `-Package` 指定已下载的官方 1.14.9 Windows amd64 ZIP。
- 安装器依赖已核实的 `%LOCALAPPDATA%\SGDevBox`（签名的 Plink、Kfw、krb5.ini、含主机指纹与登录配置的 Connect-SG.ps1）和 PuTTY 会话 `SGDevBox-Desktop`。先独立核对主机指纹和用户名。安装器不创建、修改或绕过企业身份配置。
- **仅首次配对**：用获准的密码管理器生成独立的 43–86 位随机配对值，字符限英文字母、数字、下划线及连字符。两端在各自的隐藏输入提示里输入同一个值。不要用公司密码，不要通过命令行、文档、聊天或仓库存放配对值。已有安装不需要重新输入。脚本不会导出服务器已有密钥。

### 1. Devbox

将 `install-devbox.sh`、`devbox-config.py`、`splitflow.service` 一起放到目标机上同一目录，保留 LF 换行。在该目录的普通用户终端中执行：

```bash
bash install-devbox.sh             # Preview only
sudo -v                            # Authorize normal system installation
bash install-devbox.sh --apply    # Fresh installation, or check if present
bash install-devbox.sh --check    # No restart or credential rotation
```

安装固定版本 sing-box 1.14.9，校验 Debian 包和可执行文件的 SHA-256。专用低权限账户运行 systemd 服务，代理只监听 `127.0.0.1:17890`，要求认证，限制为配置内域名的 443 端口。检查包括二进制、单元文件、配置权限、运行状态、回环绑定和匿名请求应得到的 407。认证后的请求由 Windows 端验证。

### 2. Windows

```powershell
.\tools\windows-splitflow\Install-Windows.ps1
.\tools\windows-splitflow\Install-Windows.ps1 -Apply
.\tools\windows-splitflow\Install-Windows.ps1 -Check
```

默认安装到 `%LOCALAPPDATA%\SplitFlow`，创建桌面和开始菜单快捷方式。配对值用当前 Windows 用户的 DPAPI 保护。首次启动双击快捷方式；若票据已过期，从托盘选择「登录 Kerberos…」，完成后选择「连接新加坡」。脚本不接管系统代理或改变全局环境变量。AGY 验收需另有 `%LOCALAPPDATA%\agy\bin\agy.exe`。

**重复执行与回退**：这两套脚本是同版本安装器，不是升级器。发现现有安装时检查后返回，存在冲突时停止，不覆盖配置、不轮换密钥。新装失败只回退本次创建的内容。停止使用时先结束应用任务再退出托盘；保持原入口不动。不要在故障排查中删除已配对目录、重置 Kerberos 或重启共用 Devbox。
