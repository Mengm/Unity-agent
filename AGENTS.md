# Unity-agent 仓库约定

技能源码在 `.agents/skills/<name>/SKILL.md`，新增时更新 [.agents/skills/README.md](.agents/skills/README.md)。客户端专属工具写清适用范围。仅限显式调用的技能同时设置 Claude 的 `disable-model-invocation: true` 和 Codex 的 `policy.allow_implicit_invocation: false`。

## 角色与生成

- 只编辑 `.agents/agents/<角色名>.md` 源文件。四端共用下划线 ID，Codex 和 Claude 在源文件设模型及推理强度，Gemini 和 Antigravity 继承会话模型。客户端专用只读角色按端放在 `.agents/agents/antigravity/` 或 `.agents/agents/claude/`，不生成 Orca 模板。
- 默认省略技能列表。必要的 `skills` 仅绑定共享库允许自动调用的技能并注明条件，`optional_skills` 按安装情况使用。项目 QA 从目标工作区发现。
- 使用 Python 3.11+ 和 PyYAML。运行 `python -B scripts/generate_agents.py` 同步四端角色和七份 Orca 角色模板，再加 `--check` 校验。协调官、独立评审和技术讨论主持人模板在 `bots/` 直接维护。群成员或默认回复人变更时同步更新 [Orca 群组配置](README.md#orca-group)。
- 脚本从自身位置定位资源。技能说明用 `$SkillDir` 或 `SKILL_DIR`，项目路径来自参数、配置或环境变量。跨技能只链接已收录目标，外部技能按名查找。`--check` 已含路径检查。

## 安装与维护

- Windows 安装和目录联接见[安装说明](.agents/skills/README.md)。先运行 `python -B scripts/install_links.py --dry-run`，核对后用 `--install` 和 `--check`。存在实体目录时先比较、合并并备份，才可用 `--repair --adopt`。只移除联接本身，禁止递归删除目标。
- 用户级技能仅联接 `USER_SKILLS` 列出的入口，保留系统文件及其他来源。未用角色联接时可加 `--install-user`，源文件或仓库位置变化后重新生成。同名非生成文件先核对、备份并移出。
- Git 远端为 `origin`，主分支为 `main`。大规模迁移先只读分析，小范围试验后分批执行并验证。
