# AGENTS.md

个人 Claude/Codex skill 管理仓库。

## 结构
- 所有技能源码统一维护在 `.agents/skills/<name>/SKILL.md`，脚本与资料放在同一技能目录。Codex 直接读取该目录。
- Claude Code 通过 `.claude/skills` 目录联接访问同一份源码。Windows 新检出后运行根目录 `setup-codex-from-claude.bat`。已有实体目录时先核对和迁移内容。
- 新增技能只需在 `.agents/skills` 创建一次，并更新该目录的 README.md。依赖客户端专有工具时写明适用范围。需要显式调用时同时设置 Claude 的 `disable-model-invocation: true` 和 Codex 的 `agents/openai.yaml` 中的 `policy.allow_implicit_invocation: false`。

## Unity 四队角色

- 在 `.agents/agents/<角色名>.md` 维护角色职责、两端的模型与推理强度，以及按场景选择的 `skills` 和 `optional_skills`。四端沿用四队调度器的下划线 ID。Gemini CLI 和 Antigravity 继承会话模型。两个只读 ACP 专项角色在 `.agents/agents/antigravity/` 维护。项目 QA 由测试角色从目标工作区发现。
- `skills` 的键必须是共享库中允许自动选择的技能名，值说明适用条件。可选依赖按实际安装情况选用。生成器把选择规则写入角色指令，避免 Claude 启动时预载采集、部署和发布流程。
- 使用 Python 3.11+ 和 PyYAML。运行 `python scripts/generate_agents.py` 生成 `.codex/agents/*.toml`、`.claude/agents/*.md`、`.gemini/agents/*.md` 和 `antigravity/agents/*.md`，或使用上面的安装脚本同时建立技能联接。只编辑源文件。运行 `python scripts/generate_agents.py --check` 核对产物。
- 四端角色从 `agents` 联接的真实目录定位完整技能库。用户级 Skill 只联接 `scripts/install_links.py` 中 `USER_SKILLS` 指定的两个字节工具和四个小队入口。新增技能保留在仓库，按需读取。保留其他安装来源和 Codex 系统文件。
- 未使用角色联接时，跨项目使用可运行 `python scripts/generate_agents.py --install-user`，同时生成用户级角色并引用本仓库技能的绝对路径。修改源文件或移动仓库后重复此命令，追加 `--check` 可只读检查两级配置。已有同名非生成文件时先核对、备份并移出目标位置。v5 及以后版本的安装器在 `--replace` 下也保留仓库生成的本机角色。
- 角色生成时同步更新 `unity-engine-squad/assets/components.zip` 和 `MANIFEST.sha256`。发布四队运行 `python -B scripts/generate_agents.py --release <输出.zip>`，追加 `--check` 可只读核对产物。构建按清单收录四队文件、从共享源码重建反重力两项角色和五个配套 Skill，并直接从共享源码生成两端各七个可移植角色。专项技能独立安装。

## Skill 路径检查
- 脚本从自身位置定位资源。说明中的 `$SkillDir` 或 `SKILL_DIR` 指向当前加载的 `SKILL.md` 所在目录。工程、构建工具和输入文件使用实际参数、项目配置或环境变量。跨技能链接仅指向已收录的目标，外部技能按名称查找。
- `python -B scripts/check_skill_paths.py` 检查源码中的盘符路径、个人主目录、固定客户端脚本路径及 Markdown 上级链接。`generate_agents.py --check` 和 `--release` 自动运行该检查。生成依赖、二进制和凭据文件不在扫描范围。

- Windows 四端统一安装见 `.agents/skills/README.md`。先用 `python -B scripts/install_links.py --dry-run` 预览，使用 `--install` 安装、`--check` 校验。只在已比较并合并本地差异后用 `--repair --adopt` 备份和切换冲突项。

## Git
- 远程 `origin`，主分支 `main`。

## 工作方式
- 目录联接指向共享源码，移除联接时切勿递归删除目标内容。
- 大规模目录迁移前先做只读分析，再分批执行并中间验证。
