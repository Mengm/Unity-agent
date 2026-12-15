# Windows 凭据与换机

## 在新机器上使用 Git 同步的 Token

1. 拉取包含 `jnpm-cli/unity-workflow.enc` 的分支。JNPM、Alfred 和 ADP 共用这份 Fernet 加密包。飞书提醒的 `JNPM_ROBOT_TOKEN` 单独配置。
2. 通过可信渠道将配套密钥放在仓库的 `.agents/skills/jnpm-cli/.local/unity-workflow.key`，限制为仅本人可读。旧版用户从 `%USERPROFILE%\.agents\credentials\unity-workflow.key` 复制一次即可。Git 忽略 `.local/`，新克隆需单独放置密钥。不要将该目录打包分享，运行 `git clean -x` 前请确认有备份。
3. 在仓库根目录使用 Windows Python 3.11+ 安装依赖并验证。Alfred 和 ADP 的 PowerShell 脚本使用 PATH 上的同一个 Python，请保留相邻的 `jnpm-cli` 目录。

```powershell
python -m pip install -r .agents/skills/jnpm-cli/requirements.txt
$cli = '.agents/skills/jnpm-cli/scripts/jnpm.py'
python -B -X utf8 $cli credentials status
```

看到 `source git` 和三个 `configured` 表示本地解密成功。之后执行 `git pull`，下次调用即读取新密文。内网权限可用 `python -B -X utf8 $cli call getCurrentUser --args-json '{}'` 单独确认。

只有密文和独立密钥同时存在才启用共享模式。两者齐全但验证失败时停止，检查分支和密钥是否配套。未启用共享模式时仍可使用本机 DPAPI 配置 `~/.agents/credentials/unity-workflow.json`，它不会随 Git 更新。

## 更新共享 Token

先拉取最新分支，再在本机交互终端运行下面的命令。按需把 `jnpm` 换成 `alfred` 或 `adp`。Alfred 另需用户名。输入 Token 时不回显。

```powershell
python -B -X utf8 $cli credentials set jnpm --shared --replace
python -B -X utf8 $cli credentials status
git add -- .agents/skills/jnpm-cli/unity-workflow.enc
```

核对后提交并推送。命令沿用已有密钥，仅更新密文。二进制冲突时先取回最新密文，再重新录入本次变更。持有密钥的人可解密该密钥对应的历史版本，密钥泄露时应同时更换各服务 Token 和密钥。禁止将明文、密钥、临时导出包写入 Git、聊天、日志或发行包。

## 本机模式与独立发行包

本机模式用 `credentials set jnpm` 等命令初始化，轮换时加 `--replace`。仅在用户明确指定旧凭据文件时使用 `--from-file`。旧版导出、导入仍可用于离线迁移，使用仓库外的新文件名，导出密钥另行保存。共享模式下不要用 import 覆盖本机值。

```powershell
.\jnpm.exe credentials export --bundle "$HOME/Documents/backup.enc" --key "$HOME/.agents/credentials/backup.key"
.\jnpm.exe credentials import --bundle "$HOME/Documents/backup.enc" --key "$HOME/.agents/credentials/backup.key"
```

新构建的独立版以 `jnpm.exe` 所在目录为根，查找 `config.json` 和可选的 `unity-workflow.enc`、`.local/unity-workflow.key`。发行包不附带密文和密钥，旧版 exe 不支持直接读取 Git 密文。默认项目为 T3（5029）。构建时在 Windows x64 Python 3.11+ 虚拟环境中安装 requirements.txt 和 `pyinstaller>=6.12,<7`，在 Skill 目录执行 `python scripts/build_windows.py <新的输出.zip>`。
