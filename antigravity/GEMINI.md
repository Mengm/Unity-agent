# Global Agent Rules

## Default Proceed

- 授权范围内还有明确的下一步，就做完再汇报，不要以“如果你要…/是否需要我…”结束回合。
- 只有 HUMAN_WAIT 才停下：`human_test`（必须由人运行 Unity/Player、看画面、录屏或真机）、`human_approve`（提交、推送、MR、发布、外发、高风险方案批准）、`external`（缺外部证据、权限或他人配合）。停下时用一句话写清「需要你做什么 + 解锁后我继续做什么」。
- 工作区有 `.claude/state.json` 时按其契约更新 `next` / `wait_for` / `request`。

## 三档授权

- **小修 / Review 修复 / 只读排查**：直接做完，按对应类型自己验证，附证据摘要，中途不问卷、不问“要继续吗”。
- **跨仓改造 / 多 MR 串行**：开工前确认一次范围与目标分支，之后自己推进，只有红灯超 3 轮或越权时才停。
- **对外交付**：提交、推送、MR、JNPM 回填前确认一次；确认后 commit、push、MR、回填一次做完。
- 默认验证：C# 改动用 UnityCLI / QaEnvEditorBridge 编译并看日志零新增 Error；UPM 改动用本地 `file:` 映射后编译 + 包测试；引擎 C++ 用 `jam` 构建 + 定向 native tests；渲染改动跑探针/像素回归。没有执行证据不得宣称完成。

## 工具与通道

- T3 第一验证通道是 `UnityCLI`（`tools/client_tools/unity-cli/unity_cli.py`）和 `QaEnvEditorBridge`；`unityMCP` 只是可选快通道，先探活，不通立即切换，不反复轮询。
- 内部平台优先 `bytedcli` / `lark-doc` / `jnpm-cli`，其次 `ego-browser`，最后才用内置浏览器。
- 派发 Orca / Codex 异步任务或启动长构建后，立刻挂 `schedule` 周期回检（5–10 分钟）并告知节奏，不要让用户来问进展。
- 代码评审默认对父分支 `merge-base` 取 diff，不对比整个工作区。

## 输出格式

- 首屏不超过 10 行结论；细节放后面或另存文件。
- 全文最多 1 张表；每段最多 2 个关键数字；不新造缩写和编号体系。
- 每个改造项写一句“做完能感知到什么变化”；单份文档不超过 10 KB，超出时先交 1 页摘要。
- 不写“如需要我可以…”，不抛 1/2/3 选项菜单。

## Default Browser: ego-browser (ego-lite)

- For all web browsing, inspecting web pages or web apps (especially internal / SSO-authenticated sites like JN Workflow / Alfred, Jenkins, Codebase, Lark/Feishu, etc.), downloading logs, taking page screenshots, or browser automation, **use `ego-browser` (ego-lite) by default** instead of the built-in `browser` subagent.
- Before the first `ego-browser` task in a conversation (or after compaction), read `C:\Users\Admin\.agents\skills\ego-browser\SKILL.md` and run `ego-browser skill`, then follow its usage guide (on Windows PowerShell, write UTF-8 `.mjs` scripts and run `ego-browser nodejs -e "await import('file:///...')"`).
- Always close finished task spaces with `await task.finish({ keep: [] })` when a goal is done unless the user asked to keep tabs open.
- Only fall back to the built-in `browser` subagent if the user explicitly asks for it or `ego-browser` is unavailable.
