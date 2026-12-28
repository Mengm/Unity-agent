# Agent 自主执行与验证：现状调研与改进结论

2026-12-28 · 基于 Lauren Tan（xAI Grok Bot，前 Cursor）约 56 分钟课程视频与本地会话数据

## 1. 来源与证据

- 推文：<https://x.com/huxlab/status/2132497692970598434>（Hux，2026-12-14）。推文称讲者为“SpaceX AI 工程师”，转写稿显示为 Lauren Tan（@poteto，现于 xAI 做 Grok Bot，此前在 Cursor 负责性能、更早为 React 团队成员），以转写稿为准。
- 视频内容依据公开转写稿整理：<https://www.textpurr.com/transcript/how-i-shipped-2000-prs-last-month-trusting-ai-agentsgrok-botlauren-tan>
- 本地数据：三个项目目录的历史会话（`F--T3-FullStack`、`f--Agents-Unity-agent`、`C--Users-Admin--orca-bots-claudecode`），约 240 条真人消息，其中 75 条为纠错或追问；工具调用 Bash 1589、Read 475、Edit 333、Skill 47、Agent 26；工具错误 88 次；Stop hook 反馈 13 次；技能入口加载 39 次；上下文压缩 3 次；权限相关命中 138 次。
- 已有配置：`~/.claude/settings.json`、`F:\Agents\Unity-agent\scripts\goal_stop_hook.py`、`scripts\goal_state.py`、`.claude/skills`（92 个）、`.claude/agents`（9 个）、`docs/design/skill-first.md`、`docs/jnpm-loop-progress.md`、两份 memory。

## 2. 视频机制拆解

### 2.1 信任阶梯

讲者一个月向生产提交约 2000 个 PR，结论是：靠的不是更强的模型，而是把环境搭到“能信任 Agent 自己干”。

- 1–5 个 Agent 阶段：必须盯着每次对话、不断纠偏，人不在就出错。这是最难走出的阶段，缺的是信任而不是工具。
- 没有信任就直接开 100 个云 Agent：结果是大量 slop PR、回归和 bug。
- 上升路径：验证 → 环境建设 → 才能并行和分发。

### 2.2 验证技能 = 固定 CLI + 功能地图（ControlGlass）

- **CLI**：放在技能目录、随代码库维护的固定工具，让 Agent 可重复地启动应用、采集 trace、读懂 trace、拿到“代码有效且达到门槛”的经验证据。关键是不让 Agent 每次现场写脚本——不同会话会漂移。
- **功能地图（Feature Map）**：物化记忆，写清应用有哪些功能、用户怎么到达（快捷键、DOM 元素）、每个功能做什么，随代码库管理并自动维护。起因是用户只发一张小截图，Agent 能跑应用却只能猜。
- 定位：长期资产和关键基础设施，不是一次性脚本。

### 2.3 正确性之外：技能库

验证只回答“功能对不对”，不回答“写得好不好”。Pystack 把讲者自己的调试、开发、原型工作流写成 playbook；资深工程师共建团队级技能仓库。两者结合才能既确认“对”又确认“好”。

### 2.4 五层环境抓手

每次要纠正 Agent 时，问“改哪一层能让这件事不再发生”：

| 层 | 内容 | 可执行性 |
|---|---|---|
| 1. 代码库/架构 | 用数据结构、依赖图、边界让错误在分类上不可能（例：import 依赖图禁止渲染线程跑主进程代码；60fps 16ms / 120fps 8ms 长任务预算） | 最强 |
| 2. 静态分析 | linter、编译器诊断、CI；Agent 重复犯同一个错就加 lint 规则 | 硬约束 |
| 3. 指导层 | rules、BugBot、skills；Agent 可能忘读 | 弱 |
| 4. 风格指南 | 基本只能人工 review，量大就不可行 | 最弱 |

推荐顺序：从人工评审找缺口 → 优先改代码库/架构 → 静态分析 → 再叠加 rules/skills。

### 2.5 Dune：把捷径变成正确路径

- 洞察：Agent 爱走捷径，那就把框架设计成“捷径就是正确路径”；对人类受限甚至烦人，但对上下文少的 Agent 是完美环境。
- 反模式像病毒扩散：临时 workaround 或解释性注释几周内传遍代码库。Dune 因此直接禁止注释——Agent 会用注释为“没真正解决问题”辩护。
- 三条原则：删技术债；单一铺好的路径；见到坏模式就写 lint 规则。
- 需要 **gardener（园丁）**：盯杂草，先止血阻止增长，再让 Agent 清理。
- 终极目标：把风格指南和 review 评论里的部落知识编码进代码库，让代码库本身成为记忆。

### 2.6 外循环

Grok Bot 接 Slack、Datadog、Sentry、PlanetScale 等连接器，用 routines 订阅线程与告警，自动触发云 Agent 复现 bug、开 PR。不需要复杂的“公司大脑”，把工具接上、让 Agent 触发 Agent 即可。

## 3. 对照现状：五层逐层

| 层 | 已有 | 差距 |
|---|---|---|
| 1. 代码库/架构 | 几乎空白 | 没有“让错误不可能”的架构约束；Learned Rules 中 D3D12 资源释放那条本质是“别误判”，属第 3 层，可下沉为静态检查 |
| 2. 静态分析 | `generate_agents.py --check`、`install_links.py --check`、`analyze_skill_usage.py`、原生测试、`run-test.ps1` | 全都没有触发点，靠手动跑；纠错没有转化成 lint/检查 |
| 3. 指导层 | 92 个 Skill、9 个角色、CLAUDE.md、default-proceed、goal state | 有“读了 skill 没调用”的实证；规则只增不减，没有园丁 |
| 4. 风格指南 | 独立 reviewer 子代理 | 覆盖有限；报告可读性靠人返工 |
| 验证技能 | `run-test.ps1`、`UnityStart_test_local.bat`、profiler 抓取脚本、`unity-engine-test` | 没有固定 CLI，每次会话临时拼命令；没有 T3 功能地图 |
| 外循环 | JNPM adapter V2.4 + Orca Bot + 原生 Goal | 方向一致，但真实工单链路仍标“待实测” |

结论：当前处于讲者所说的“1–5 个 Agent 盯守阶段”。第 3 层做得比多数人多，但第 1、2 层和验证技能几乎没做，而这三层可执行性最强。

## 4. 需要人工介入的环节（按预期收益排序）

| # | 环节 | 证据 | 无人化程度 | 收益 |
|---|---|---|---|---|
| 1 | 验证技能缺失：无固定 CLI 与功能地图 | 1589 次 Bash 多为一次性脚本；`human_test` 频繁停 | 执行与机验可无人化 | 极高 |
| 2 | 回合以“如果你要…/需要我…”结束，用户回“继续” | 104/113 短确认是征求许可；Stop hook 反馈 13 次 | 完全无人化 | 极高 |
| 3 | 根因/结论靠人判断对错 | D3D12 资源释放误判；要求重写结论 | 验证可自动化，裁决保留人 | 极高 |
| 4 | 纠错没有转化为可执行检查 | Learned Rules 只增不减；`--check` 脚本无人调用 | 完全无人化 | 高 |
| 5 | 权限弹窗打断 | “为什么又要权限”；权限相关命中 138 | 大部分无人化 | 高 |
| 6 | 构建/测试/回归靠人发起和转述结果 | `run-test.ps1` 手动调用 | 执行+验证无人化 | 高 |
| 7 | 环境与认证故障（jnpm token、Kerberos、lark 登录、微信登录态） | `AUTH_OR_CONFIG_ERROR` 反复出现 | 检测无人化，登录保留人 | 中高 |
| 8 | 验收要人看画面/真机/手感 | HUMAN_WAIT `human_test` | 机验部分可无人化 | 中高 |
| 9 | 交付前 P4/Git 清理 | 规则靠人记 | 完全无人化 | 中 |
| 10 | Skill 该用没用、四端规则漂移 | “读取了 skill 没有调用” | 完全无人化 | 中 |
| 11 | 报告可读性差、返工 | “反重力写的文章人类阅读困难” | 自检可自动化 | 中 |
| 12 | 长会话压缩丢状态 | 压缩 3 次 | 完全无人化 | 中低 |

## 5. 逐项工作流设计

每项按“自主执行 → 结果验证 → 错误修复 → 重新验证”描述，并标明 Skill 与自动检查。

### 5.1 验证技能：`t3ctl` 固定 CLI + T3 功能地图

- 执行：把 `run-test.ps1`、启动测试编辑器、Player 冒烟、日志断言、Profiler 抓取、截图对比收进技能目录下的固定 CLI，参数化“跑哪个测试/采什么证/判据是什么”；禁止 Agent 现场写一次性脚本。
- 验证：CLI 输出结构化结果（命令、退出码、关键日志行、指标）。
- 修复：失败按类型分流到 5.3 或 5.6。
- 复验：修完用同一命令重跑并比对。
- Skill：新建 `t3ctl`；建 `t3-feature-map`（功能、入口、依赖、已知坑、验证方式），随仓库管理。
- 保留人类决策：画面观感、手感等主观项。

### 5.2 回合收尾门禁

- 执行：正常完成任务。
- 验证：Stop hook 检查最终回复是否命中“如果你要/需要我/要不要我/等你确认/是否需要”，且 `state.json` 的 `next` 为空或 `wait_for` 为空时 block 并注入继续指令。
- 修复：模型继续执行或补写 `wait_for`。
- 复验：下一轮 Stop 再查。
- 自动检查：扩 `goal_stop_hook.py` 的句式正则；`goal_state.py` 校验 `wait_for` 必须是 `human_test|human_approve|external` 且带一句话请求。
- 保留人类决策：无。

### 5.3 证据门禁

- 执行：调查/修复产出结论。
- 验证：独立 `unity_reviewer` 只拿“结论 + 引用清单”，逐条核对是否有 `文件:行`、日志片段或命令输出支撑，强制输出“反证”和“未验证项”；无证据的断言判 `UNSUPPORTED`。候选变化后原验证作废。
- 修复：补证或降级为推断。
- 复验：重跑 reviewer。
- Skill：新建 `claim-evidence-gate`（或扩 `unity-reviewer`），把 D3D12 误判作为反例用例。
- 自动检查：结论必须含 `事实/推断/待验证` 三段标记；在 `tests/evals/unity-engineering.json` 增加“错误根因”回归用例。
- 保留人类决策：高风险方案取舍；是否接受“证据不足”的结论。

### 5.4 每次纠错 → 一条可执行检查

- 执行：用户纠正或 Agent 重复犯错。
- 验证：判断能否程序化；能则写检查脚本/lint 规则并配回归用例，不能则在 Learned Rules 标注原因。
- 修复：检查误报则调整规则。
- 复验：回归用例通过。
- 自动检查：把 `--check` 类脚本挂到 Stop hook、交付前检查或 SessionStart。
- 保留人类决策：是否接受规则或 Skill 的结构性改写。

### 5.5 权限中断消除

- 执行：正常调用工具。
- 验证：PreToolUse 按命令前缀分类——只读类自动放行；写受控文件前校验已 `p4 edit` 或在 git 分支；`p4 submit`、`git push`、`rm -rf`、改 `settings.json` 直接 deny 并转 `human_approve`。
- 修复：被 deny 时把原因写入 `state.json` 的 `request`。
- 自动检查：`permissions.allow` 补只读白名单 + PreToolUse hook；先查清 bypassPermissions 下仍弹窗的工具来源。
- 保留人类决策：提交、推送、MR、发布、部署、外发。

### 5.6 构建—测试—修复循环

- 执行：改动后自动跑 `run-test.ps1` 或 `jam WinEditor`。
- 验证：解析日志并按失败类型分类（编译错、断言失败、超时、环境错）。
- 修复：编译/断言错自动回到编辑；环境错转 5.7；超过 N 轮或同一错误重复两次则停并报 `external`。
- 复验：重跑同一命令，记录命令、退出码、关键日志行。
- Skill：新建 `verify-loop`（命令、成功判据、最大重试、停止条件）。
- 自动检查：PostToolUse 在 Edit 命中 `.cs/.cpp/.h` 后触发增量编译；Stop 前要求证据行存在。

### 5.7 环境预检

- 执行：SessionStart 跑 `preflight.py`。
- 验证：检查 jnpm token、lark 登录、Kerberos、微信读书登录态、分支状态，输出“可用/不可用 + 修复命令”。
- 修复：能刷新的自动刷新；需要交互登录的写 `wait_for=external` 并给出精确命令。
- 复验：登录后重跑。
- 保留人类决策：扫码/交互式登录。

### 5.8 验收自动化

- 执行：任务完成后自动跑可机读验收项。
- 验证：Player `-executeMethod`/批处理冒烟、日志断言、截图对比、Profiler 阈值、原生测试过滤跑。
- 修复：失败归类到 5.3 或 5.6。
- 复验：修完重跑。
- Skill：扩 `unity-engine-test`、`unity-player-profiler-capture`，新增“验收项 → 命令 → 判据”清单。
- 保留人类决策：画面观感、手感、主观质量。

### 5.9 交付前清理检查

- 执行：准备交付。
- 验证：检查 `git status`/`p4 opened`：manifest 不得含 `file:F:/jnunity-packages`，不得有 `UnityStart_test_local.bat`、临时脚本；受控文件须先 edit/add。
- 修复：列出并给还原命令。
- 复验：重跑检查。
- 自动检查：`pre-delivery-check.py`，挂到 Stop hook 或交付 Skill 第一步。
- 保留人类决策：是否提交。

### 5.10 Skill 路由与自进化 + 园丁

- 执行：按路由表选 Skill。
- 验证：`analyze_skill_usage.py` 统计“读了入口没调用”“该用没用”。
- 修复：失败案例写回 Skill 的触发条件/反例；定期清理被静态检查覆盖的规则、合并冲突规则、下架无人调用的 Skill。
- 复验：用 `skill-evo` 跑评估集。
- 自动检查：SessionStart 打印路由摘要；`--check` 脚本挂交付前检查；用户纠正句触发写规则草稿。
- 保留人类决策：Skill 的结构性改写。

### 5.11 报告自检

- 执行：产出报告。
- 验证：对照 `writing-for-agents` 清单自检（先结论、无套话、每条断言有出处、长度与受众匹配）；把“无证据的确定性表述”视为坏模式，直接要求补证或降级。
- 修复：不通过就重写。
- 复验：再过一遍清单。

### 5.12 状态持久化

- 每个任务开始写 `state.json` 的 `next`；压缩后由 Stop hook 重新注入；交付前 `clear`。

## 6. 必须保留的人类决策

- 提交、推送、MR、P4 submit、发布、部署、工单回写、外发（`human_approve`）。
- 交互式登录（`external`）。
- 画面/手感/主观质量验收（`human_test`）。
- 高风险方案取舍与“证据不足时是否继续”的裁决。
- Skill/规则的结构性修改（可自动起草，不可自动生效）。

## 7. 落地顺序

1. **第一步**：`t3ctl` 骨架 + `t3-feature-map` 初版，把 `run-test.ps1` 与启动脚本包进去，定义结构化输出——后续所有门禁的基础。
2. **第二步**：扩 `goal_stop_hook.py`（收尾句式 + `wait_for` 校验）；查清剩余权限弹窗来源并补白名单；写 `preflight.py` 挂 SessionStart；写 `pre-delivery-check.py`。
3. **第三步**：`claim-evidence-gate`、`verify-loop` 两个 Skill；把 D3D12 误判和“读了 skill 没调用”做成回归用例；把 `--check` 脚本接入交付前检查。
4. **之后**：把 `human_test` 拆成“脚本可验”和“必须人看”两张清单逐条迁移；接上 auto-reflection 的 Claude 侧闭环；V2.4 真实工单实测；引入园丁式定期清理。

## 8. 从视频直接借用的三条原则

1. 不要让 Agent 每次现写脚本——沉淀成固定 CLI 是一次性投入、长期复利。
2. 禁“无证据的确定性表述”：讲者禁注释，因为注释会被用来为没解决问题辩护；同理，没验证的推断必须降级为“待验证”。
3. 园丁：92 个 Skill 和 Learned Rules 只增不减，需要定期修剪。
