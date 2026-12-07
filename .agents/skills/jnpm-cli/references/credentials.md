# Windows 凭据与换机

解压独立发行包后，在含有 `jnpm.exe` 和 `config.json` 的目录运行以下命令。便携版自带 Python 运行时，保留两个文件的相对位置。默认项目 ID 为 5029，使用其他项目时先核对配置。内网 API 需要公司网络权限。

```powershell
.\jnpm.exe list-tools
.\jnpm.exe credentials status
.\jnpm.exe call getCurrentUser --args-json '{}'
```

使用源码时，在 Skill 目录执行 `python -m pip install -r requirements.txt`，将命令中的 `.\jnpm.exe` 换成 `python -B -X utf8 scripts/jnpm.py`。构建发行包需在 Windows x64 Python 3.11+ 虚拟环境额外安装 `pyinstaller>=6.12,<7`，然后执行 `python scripts/build_windows.py <新的输出.zip>`。

## 首次配置

仅为需要的服务执行相应的命令。在本机交互终端按提示输入，Token 不回显。已有配置需要轮换时加 `--replace`。仅在用户明确指定旧凭据文件时使用 `--from-file` 导入。

```powershell
.\jnpm.exe credentials set jnpm
.\jnpm.exe credentials set alfred
.\jnpm.exe credentials set adp
```

各服务只读当前 Windows 用户 `~/.agents/credentials/unity-workflow.json` 中自己的 DPAPI 加密项。直接复制这个文件到其他机器无法解密。状态检查验证本地解密，联网权限需另做只读查询。

## 换机

源机器把已配置的服务一起导出。两个目标目录应已存在，文件名必须未被占用。请使用 Git 仓库以外的路径。

```powershell
.\jnpm.exe credentials export --bundle "$HOME/Documents/Unity-Skill-Tokens.enc" --key "$HOME/.agents/credentials/unity-workflow.key"
```

将加密包和密钥分开安全传输到新机器，密钥仅限本人读取。按实际保存位置替换路径，一次导入所有服务。导入时会校验完整性，并用新机器当前用户的 DPAPI 重新加密。已有不同凭据时仅在确认轮换后加 `--replace`。

```powershell
.\jnpm.exe credentials import --bundle "$HOME/Documents/Unity-Skill-Tokens.enc" --key "$HOME/.agents/credentials/unity-workflow.key"
.\jnpm.exe credentials status
```

导入并核验后，妥善保管或销毁临时密钥。禁止将凭据、密钥或迁移包加入 Git、聊天或发行包。飞书提醒另需 `JNPM_ROBOT_TOKEN`，此配置不包含机器人密钥。
