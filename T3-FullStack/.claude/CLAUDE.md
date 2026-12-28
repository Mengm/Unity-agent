# T3-FullStack 工作区

本工作区通过联接使用三个仓库：`jnunity`（Unity 引擎，Git）、`jnunity-packages`（UPM 包，Git）、`Project-T3`（T3 游戏工程，Perforce，Unity 工程在 `client` 下）。
规则和边界以 [AGENTS.md](../AGENTS.md) 为准：先解析联接目标；只进入当前任务涉及的仓库；引擎和 Packages 各自遵守其 AGENTS.md；不主动读取 `Project-T3/AGENTS.md`（沿用现有 P4 工作区）。

## 验证命令

- 引擎编译：`cd F:\jnunity && ./jam WinEditor -sCONFIG=release`
- 引擎原生测试：`F:\jnunity\build\WindowsEditor\x64\Release\Unity.exe -batchmode -nographics -runNativeTests <filter> -nativeTestsCategory Unit Regression Integration -logFile <log>`
- 一条命令跑测试：`py -3 -B -X utf8 F:\Agents\Unity-agent\.agents\skills\verify\scripts\verify.py run native|editmode --task <task> --check <id> --filter "<filter>"`；对应脚本 `run-test.ps1`、`jn-build-test.ps1`、`t3-env.ps1` 已归档在 `.agents/skills/verify/scripts/`，结果写 `<workspace>\.validation\<task>\<check>\result.json`。
- 启动 T3 编辑器：复制 `Project-T3\UnityStart_win.bat` 为同目录 `UnityStart_test_local.bat`，仅替换引擎路径；不覆盖原脚本、不 `p4 add`。
- 修改 UPM 包时：`p4 edit` 后把 `Project-T3\client\Packages\manifest.json` 的包引用改为 `file:F:/jnunity-packages/<包目录>`，交付前列明并排除 P4 提交。
- P4：受控文件先 `p4 edit`/`p4 add`/`p4 delete`；只有用户明确要求才 `p4 submit`。
- 下一份任务书草稿：`python .\scripts\next_brief.py --report <MRn-report.md> --doc JNFS-async-unload-T3-v4.md --next MR(n+1) --out MR(n+1)-task-brief.md`，由上一份报告的未覆盖边界和 V4 第 12 节自动起草，交付前人工补齐 T 项与约束。

## 推进与状态

- 授权范围内有明确下一步就继续做完再汇报，不要以“如果你要…”结束回合。只有 HUMAN_WAIT 才停：`human_test`（必须由人运行 Unity/Player、看画面或真机）、`human_approve`（提交/推送/MR/发布/外发/高风险方案）、`external`（缺外部证据、权限或他人配合）。停下时一句话写清「需要你做什么 + 解锁后我继续做什么」。
- 工作区 `.claude/state.json`：用 `python -B -X utf8 F:\Agents\Unity-agent\scripts\goal_state.py next|wait|clear` 更新 `next` / `wait_for` / `request`；Stop hook 会根据 `next` 自动续跑。
- 会话分工：Claude Code 负责项目协调与决策记录；Codex 负责重执行；Antigravity 负责独立评审；共享同一份 goal state。
