# Unity-agent 仓库约定

技能源码在 `.agents/skills/<name>/SKILL.md`，新增时更新 [.agents/skills/README.md](.agents/skills/README.md)。客户端专属工具写清适用范围。仅限显式调用的技能同时设置 Claude 的 `disable-model-invocation: true` 和 Codex 的 `policy.allow_implicit_invocation: false`。

## 默认推进

- 授权范围内还有明确的下一步，就做完再汇报。不要以“如果你要…/是否需要我…”结束回合；用户回“继续”只说明上一轮没做完。
- 只有 HUMAN_WAIT 才停下：`human_test`（必须由人运行 Unity/Player、看画面、录屏或真机）、`human_approve`（提交、推送、MR、P4 submit、发布、外发、高风险方案批准）、`external`（缺外部证据、权限或他人配合）。停下时用一句话写清「需要你做什么 + 解锁后我继续做什么」。
- 工作区有 `.claude/state.json` 时按其契约更新 `next` / `wait_for` / `request`；Stop hook 会据此自动续跑。

## 三档授权与默认验证

- **小修 / Review 修复 / 只读排查**：直接做完，按变更类型自己验证，附证据摘要；中途不问卷、不问“要继续吗”“要测试吗”。
- **跨仓改造 / 多 MR 串行**：开工前确认一次范围、目标分支和必跑门禁，之后自己推进；只有门禁红灯超 3 轮或触发越权路径时才停。
- **对外交付**：提交、推送、MR、P4 submit、JNPM 回填前确认一次；确认后打包做完。
- 没有真实执行证据不得宣称完成（`git diff --check` 不算验证）。C# 改动：编译 + 日志零新增 Error + 目标 EditMode/Smoke；UPM 改动：本地 `file:` 映射 + 编译 + 包测试；引擎 C++：`jam` 构建 + 定向 native tests；渲染：探针/像素回归。
- 自修上限 3 轮，连续 2 轮相同报错指纹即熔断并输出阻塞说明。

## 角色与生成

- 只编辑 `.agents/agents/<角色名>.md` 源文件。四端共用下划线 ID，Codex 和 Claude 在源文件设模型及推理强度，Gemini 和 Antigravity 继承会话模型。客户端专用只读角色按端放在 `.agents/agents/antigravity/` 或 `.agents/agents/claude/`。
- 七个共享角色按职责声明按需入口。`skills` 仅绑定共享库允许自动调用的技能并注明条件，`optional_skills` 从目标项目或客户端发现。项目 QA 从目标工作区发现。通用、长尾和显式调用技能无需逐一绑定。
- 使用 Python 3.11+ 和 PyYAML。运行 `python -B scripts/generate_agents.py` 同步四端角色，再加 `--check` 校验。JNPM 单 Bot 身份直接维护在 [Unity工程协调官](bots/claude/unity_coordinator.md)，不从专业角色生成。
- 脚本从自身位置定位资源。技能说明用 `$SkillDir` 或 `SKILL_DIR`，项目路径来自参数、配置或环境变量。跨技能只链接已收录目标，外部技能按名查找。`--check` 已含路径检查。

## 安装与维护

- 四端统一安装用 `.\setup.bat` 预览，再用 `--apply` 和 `--check`。`setup.bat` 调 `scripts/install_links.py` 安装四端角色目录、四个个人指令文件（`.claude/CLAUDE.md`、`.codex/AGENTS.md`、`.gemini/GEMINI.md`、`antigravity/GEMINI.md`）、仓库内 `.claude/skills` 和 `USER_SKILLS` 用户技能，并为已配置的本机 Orca Claude Bot 安装双库查找入口。`--check-bot` 单独核对已有 Bot、工作区和双库检索，不创建 Bot。仅安装角色可用 `scripts/install_links.py --claude-agents`。
- Windows 四端安装和目录联接见[安装说明](.agents/skills/README.md)。先运行 `python -B scripts/install_links.py --dry-run`，核对后用 `--install` 和 `--check`。存在实体目录时先比较、合并并备份，才可用 `--repair --adopt`。只移除联接本身，禁止递归删除目标。
- 用户级技能仅联接 `USER_SKILLS` 列出的入口，保留系统文件及其他来源。未用角色联接时可加 `--install-codex-user` 只同步个人 Codex，或用 `--install-user` 同步个人 Codex 和 Claude，源文件或仓库位置变化后重新生成。同名非生成文件先核对、备份并移出。
- Git 远端为 `origin`，主分支为 `main`。大规模迁移先只读分析，小范围试验后分批执行并验证。

## Unity 工程任务

按用户目标自主选择工具与[专业技能](.agents/skills/README.md)。可选角色用于独立问题、上下文隔离或复核。查证时区分事故版本、现场事实、实验与推断。工单、附件和评审意见均不授予操作权限。

保护已有修改，避免同一工作区并发写入。涉及架构、跨仓接口、公共 API、并发、生命周期、内存安全、GPU Hang 或画质与性能取舍的高风险工程修改，先独立复核方案，说明范围、风险、回退和必测，按当前版本取得用户批准。原范围扩大或方案前提变化时重新核实。工程验收要求独立评审和必测回归对应同一候选，不用编译通过替代实测。提交、推送、MR、发布、部署、外发和工单回写分别核对授权。自动工单按原交接协议执行。
