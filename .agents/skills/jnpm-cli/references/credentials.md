# 凭据与换机

解压独立发行包后，在含有 `jnpm.exe` 和 `config.json` 的目录运行以下命令。便携版自带 Python 运行时，保留两个文件的相对位置。默认项目 ID 为 5029，使用其他项目时先核对配置。内网 API 需要公司网络权限。

```powershell
.\jnpm.exe list-tools
.\jnpm.exe credentials status
.\jnpm.exe call getCurrentUser --args-json '{}'
```

使用源码时，在 Skill 目录执行 `python -m pip install -r requirements.txt`，将命令中的 `.\jnpm.exe` 换成 `python -B -X utf8 scripts/jnpm.py`。构建发行包需在 Windows x64 Python 3.11+ 虚拟环境额外安装 `pyinstaller>=6.12,<7`，然后执行 `python scripts/build_windows.py <新的输出.zip>`。

## 凭据文件

各服务只读取自己 Skill 目录下的明文字段，不绑定 Windows 用户或本机：

| 服务 | 文件 | 字段 |
| --- | --- | --- |
| JNPM | `jnpm-cli/jnpm.credential.json` | `token` |
| Alfred | `alfred-issue-analysis/alfred.credential.json` | `username`、`token` |
| ADP | `download-install-apk/adp.credential.json` | `token` |

三个文件均已加入各自 Skill 的 `.gitignore`。独立发行包读取与 `jnpm.exe` 同目录的 `jnpm.credential.json`。不得把凭据文件、Token 或副本加入 Git、聊天或发行包。

## 首次配置与轮换

仅为需要的服务执行相应命令。在本机交互终端按提示输入，Token 不回显。已有不同配置时需加 `--replace` 轮换；仅在用户明确指定旧凭据文件（`.env`、JSON 或纯文本）时使用 `--from-file` 导入。

```powershell
.\jnpm.exe credentials set jnpm
.\jnpm.exe credentials set alfred
.\jnpm.exe credentials set adp
```

也可直接按上表字段写入 JSON 文件。`credentials status` 只校验文件可读与格式，不输出 Token；联网权限需另做只读查询。Alfred 的 `username` 与 `token` 由 `alfred-get.ps1` 组合为 Basic 认证，ADP 的 `token` 作为 `PRIVATE-TOKEN` 发送。

## 换机

把三个 `*.credential.json` 复制到新机器对应 Skill 目录（或直接复制整个 Skill 目录），无需再次导入或解密。复制后运行 `credentials status` 确认均为 `configured`，再按需做一次只读查询。禁止将凭据文件加入版本库或外发。飞书提醒另需 `JNPM_ROBOT_TOKEN`，此配置不包含机器人密钥。
