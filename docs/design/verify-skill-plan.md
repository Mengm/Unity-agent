# 验证技能强化方案

2026-12-28 · 适用 Claude Code、Codex、Orca Bot、JNPM 本机 Bot

## 0. 背景与事实

### 0.1 调研来源

- Codex 会话盘点：`F:/T3-FullStack/.tmp_analysis/codex_inventory.md`
- 验证工具盘点：`F:/T3-FullStack/.tmp_analysis/verify_tooling.md`
- 人工验证证据：`F:/T3-FullStack/.tmp_analysis/human_verify_evidence.md`

### 0.2 关键事实

| 事实 | 数字 |
|---|---|
| Codex 去重会话 | 869（2026-02-11 至 12-28），用户线程 556 |
| auto-goal 任务 | 115（完成 111，等待 4：external 2、human_approve 2、human_test 0） |
| 用户线程中从未跑自动化测试 | 502 / 556（90.3%） |
| auto-goal 检查项独立复核 | 32 / 222（14.4%），作者自查 177 |
| `run-test.ps1` 历史真实调用 | 0（14 次全在设计对话） |
| 日志检索类命令 | 约 12,400 次 |
| 构建/测试类命令 | 约 1,000 次 |
| 进程管理类命令 | 约 1,300 次 |
| dump 取证类命令 | 约 400 次 |
| 截图相关命令 | 121 次 |
| 历史上真实的 `wait_for: human_test` | 0（契约 12-25 才落地） |

### 0.3 工具现状

- 最强闭环是 `unity-engine-test` 四脚本：候选哈希 → 运行 → 解析 → 必测覆盖 → 退出码；但只支持单 Git 根，排除 P4、删除、重命名、跨仓。
- T3 入口 `run-test.ps1` 只有文本输出，不绑候选，日志写进受控的 `client/logs`，失败只靠正则摘前 5 行。
- 三套状态枚举互不相通：引擎 5 值、T3 QA 9 值、`run-test.ps1` 无。
- 证据目录损坏：`.validation` 联接目标不存在；`.runs` 不存在；`qa-render-test` 写死不存在的 `C:\Project-T3`。
- 功能地图只有 `Project-T3/Docs/qa_actions` 3 个模块，README 列出的 `combat.md`、`team.md` 缺失。
- 五类关键验证都有现成 Skill：`unity-player-profiler-capture`、`t3-player-full-dump`、Editor 交互验证（`test`/`qa-env-setup`/`local-client`/`unity-csharp-debug`）、私服/设备测试（`qa-env-setup`/`test`/`qa_test_bug`/`auto-test`/`lua-test`/`qa-run-feature-tests`）、渲染回归（`qa-render-test`）。人卡在 Skill 内部的交互门，不是能力缺失。

### 0.4 核心判断

瓶颈不在采集工具，而在三处：

1. 验证结果不可机读、不绑候选，导致“跑没跑、跑的哪个版本、算不算过”都要人判断。
2. 现有脚本各自为政，没有统一入口和统一状态枚举。
3. 五个 Skill 内部的交互门（等就绪、管理员终端、交互选档、登录）把可自动的步骤变成了 `human_test`。

## 1. 目标与原则

### 1.1 目标

- 任何一次验证都能用一条命令完成，产出机读结果，绑定候选，给出明确状态与退出码。
- 失败能自动分类并进入修复或重新验证；候选变化后旧结果自动失效。
- 人只保留三类决策：审批（提交/推送/打回/更新参考）、主观观感、自动登录失败后的交互登录。
- 把历史反复出现的验证动作（日志断言、跑测试、进程清理、dump 分析、截图对比）收进固定 CLI，不再每次会话现写脚本。

### 1.2 原则

- **执行者与验证者分离**：作者不能给自己签发独立复核结论。
- **候选一致**：验证结果必须记录它验证的是哪个候选；候选变了旧结果作废。
- **固定 CLI**：技能目录里放固定脚本，禁止每次会话临时拼等价命令。
- **让错误在分类上不可能**：能靠脚本判定的，不写成规则靠人记。
- **每次纠错变成检查**：用户纠正一次，就产出一个检查脚本或回归用例，而不是只在规则里加一行。
- **人类停点显式化**：`NEEDS_HUMAN` 必须带原因枚举和一句话请求。

## 2. 总体架构

```
任务 / Goal / 工单
        │
        ▼
   verify CLI（固定入口）
        │
   ┌────┴─────────────────────────────────────────┐
   │ candidate create/check                       │  跨 P4 + 两个 Git 仓冻结候选
   │ run <check-type> ...                         │  执行并产出 result.json
   │ assert log / process clean / capture ...     │  断言、环境治理、采集
   │ judge --plan <plan.json>                     │  必测覆盖与独立复核门禁
   │ report                                       │  汇总一次任务的全部 check
   └────┬─────────────────────────────────────────┘
        │
        ▼
 .validation/<task>/<check-id>/result.json + logs + artifacts
        │
        ▼
 状态映射：state.json 的 next / wait_for；FAIL 进入修复回路；NEEDS_HUMAN 带原因
```

## 3. 统一验证契约（v1）

### 3.1 证据根

- 根目录：`F:/T3-FullStack/.validation/`（实体目录，修复当前失效联接）。
- 目录结构：

```
.validation/
  <task-id>/
    <check-id>/
      result.json
      logs/
      artifacts/
    candidate.json
    plan.json
```

- 禁止再写进 P4 工作区（`Project-T3/client/logs`）或不存在的位置。

### 3.2 result.json 字段

| 字段 | 说明 |
|---|---|
| `schema` | 固定 `verify-result-v1` |
| `check_id` | 任务内唯一 |
| `type` | 检查类型（见 4.2） |
| `candidate` | 候选摘要：各仓 VCS 类型、revision/changelist、diff sha256、产物 sha256 |
| `command` | 实际执行的命令与参数 |
| `exit_code` | 进程退出码 |
| `status` | `PASS / FAIL / BLOCKED / NOT_RUN / INCONCLUSIVE / NEEDS_HUMAN` |
| `human_reason` | 仅 `NEEDS_HUMAN`：`visual / subjective / device / login / approval` |
| `human_request` | 仅 `NEEDS_HUMAN`：一句话写清需要人做什么、解锁后继续什么 |
| `evidence` | 证据列表：日志行、文件路径、截图、指标；每条可定位 |
| `started_at` / `ended_at` | 时间 |
| `host` | 主机名与工作区路径 |

### 3.3 退出码

| 退出码 | 含义 |
|---|---|
| 0 | 全部 PASS |
| 1 | 存在 FAIL |
| 2 | BLOCKED（环境/依赖不可用） |
| 3 | INCONCLUSIVE（证据不足、需人工） |
| 4 | 用法错误 |

### 3.4 枚举映射

- 引擎 `PASS/FAIL/BLOCKED/NOT_RUN/INCONCLUSIVE` 直接沿用。
- T3 QA 9 值映射：`PASS→PASS`、`FAIL→FAIL`、`BLOCKED/NEEDS_ENV/NEEDS_CONFIG_SCAN→BLOCKED`、`NEEDS_RUNTIME/NOT_CONFIRMED/NEEDS_MANUAL→INCONCLUSIVE`、`MANUAL_CONFIRM→NEEDS_HUMAN(visual)`。
- `run-test.ps1` 的文本判定改为读取 `result.json`，不再用正则摘错。

### 3.5 候选 manifest

- 单仓 Git：沿用 `verify_candidate.py`（HEAD、tracked diff sha256、文件 sha256）。
- 跨仓：`jnunity`（git rev + diff sha）、`jnunity-packages`（同）、`Project-T3`（P4 changelist + opened 文件 sha256）。
- 产物：`Unity.exe`、包体、dump 等按需记录 sha256。

## 4. verify CLI

### 4.1 位置

- Skill：`F:/Agents/Unity-agent/.claude/skills/verify/`，含 `SKILL.md`、`scripts/verify.py`（或 `.ps1` 包装）、`references/schema.md`。
- Claude、Codex、Orca Bot 共用同一份。

### 4.2 子命令与 check 类型

| 子命令 | 做什么 | 复用 |
|---|---|---|
| `candidate create/check` | 冻结/核对候选 | 扩 `verify_candidate.py` |
| `run native` | 引擎 native tests，输出 `result.json` | `run_native_tests.py`、`parse_native_results.py` |
| `run editmode` / `playmode` | 项目 C# 测试 | `run-test.ps1` |
| `run build` | `jam` 构建 + 可选 native 测试 | `jn-build-test.ps1` |
| `run editor-probe` | 启动 Editor、等待就绪、执行探针/截图、退出 | `run-test.ps1 -Mode Editor`、`local-client`、`test` |
| `run profiler-capture` | Player Profiler 采集 + 校验 | `unity-player-profiler-capture` |
| `run full-dump` | 非交互提权采集 Full Dump | `t3-player-full-dump` |
| `run qa-feature` | 私服/设备功能验证（离线 mock、接口、LuaConsole 探针、GM） | `qa-env-setup`、`qa-run-feature-tests`、`lua-test`、`test`、`qa_test_bug`、`auto-test` |
| `run render-regression` | 渲染回归（档位与范围由参数给定） | `qa-render-test` |
| `run device` | 安卓安装、日志、推 so | `download-install-apk`、`watch-android-logs`、`push-android` |
| `assert log` | 固定日志断言 | 新（替代临时 grep） |
| `analyze dump` | dump 离线分析 | `local-crash-analysis` |
| `process clean` | 清理残留 Unity/Player、检查 UnityLockfile | 新 |
| `judge --plan` | 必测覆盖判定 + 独立复核校验 | `summarize_results.py` |
| `report` | 汇总任务全部 check 与缺口 | 新 |

### 4.3 通用参数

- `--task <task-id>`、`--check <check-id>`、`--out <dir>`（默认 `.validation/<task>/<check-id>/`）。
- `--candidate <manifest>`（缺省用当前冻结候选）。
- `--timeout`、`--repeat`、`--expect`、`--plan`。
- 所有子命令打印一行 JSON 摘要到 stdout，完整结果写 `result.json`。

## 5. 五类 Skill 的门与改造

| 类别 | 现有入口 | 人卡在哪 | 改造 |
|---|---|---|---|
| Player Profiler 采集 | `unity-player-profiler-capture/scripts/start-profiler-capture.ps1` + `verify-capture.ps1` | 启动/重启 Player 或改渲染开关需授权；`armed` 后等用户进场景；登录要人 | 任务书预授权启动；用 `qa-env-setup`/`local-client`/GM 自动进场；场景就绪探针（Guid、场景 ID、相机）通过后自动写 `start.signal`；登录交给 `qa-env-setup` |
| Full Dump | `t3-player-full-dump/scripts/T3-FullDump.cmd`、`Capture-T3FullDump.ps1` | 管理员交互终端；首次 EULA `Read-Host`；人工复现 | 预授权提权运行（计划任务或提权包装）；脚本改非交互模式（核心命令已带 `-accepteula`）；复现交给 `auto-test` 或脚本化操作；结果从 `%LOCALAPPDATA%\T3\FullDumps\` 收集 |
| Editor 交互验证 | `run-test.ps1 -Mode Editor` 只 `Start-Process` 就退出；`test`、`qa-env-setup`、`local-client`、`unity-csharp-debug` | 启动后靠人看画面、点 UI | 用 `-executeMethod`/batchmode 或 `local-client` 的 `prepareTestEnv`/`openClientPanel` + `VFSHelper.SnapShot` 截图；`-Mode Editor` 改成等待就绪并产 `result.json` |
| 私服/设备测试 | `qa-env-setup`（`env_probe.py`、`prepare_environment.py`）、`test`（`gm_tools_cli.py`）、`qa_test_bug`、`auto-test`、`lua-test`、`qa-run-feature-tests`；设备侧 `download-install-apk`、`watch-android-logs`、`push-android` | 私服/Unity 启动已脚本化；`MANUAL_CONFIRM` 视觉判断要人；`push-android` 纯手工 `adb`；JNPM 打回/流转要人确认 | 用 `env_probe.py` 的 JSON 做前置门禁；`push-android` 补固定脚本；视觉判断用截图对比降级为机读；打回/流转保留人 |
| 渲染回归 | `qa-render-test`：`qa_render_test.py` | 必须先确认画质档（1/4/两档）和 7 个场景范围；参考图路径写死 `C:\Project-T3`；截图要“抽查画面” | 画质档与范围写进任务书参数，不交互询问；修路径；`update-reference --confirm-reference-update` 仍只在明确要求时用 |

### 5.1 人类停点收紧

`NEEDS_HUMAN` 只允许三类：

1. **审批**：提交、推送、打回、更新参考图、发布、部署、外发。
2. **主观观感**：画面观感、手感。
3. **自动登录失败后的交互登录**。

其余一律走 `verify run` 的 check 类型，不再按“技能类别”判 human。

## 6. 功能地图

- 位置：`Project-T3/Docs/qa_actions/` 扩为 `feature_map/` 注册表（P4 受控，先 `p4 edit`）。
- 每个模块记录：功能、入口（GM 指令、panelId、游戏内路径）、前置条件、对应 `verify run` 命令、期望证据。
- 初版由现有 3 个模块（`puzzle.md`、`storage.md`、`galaxy_navigation.md`）+ `Docs/gherkin/*.feature` + 单号 test_plan 生成，脚本建索引。
- Skill：`t3-feature-map` 提供查询；后续按任务增量补全。
- 修复 README 中不存在的 `combat.md`、`team.md` 引用。

## 7. 独立复核与证据门禁

- `judge` 要求每条人工 PASS 的 `evidence` 指向非空文件。
- review 记录必须 `author != verifier`；不满足判 `INCONCLUSIVE`。
- 接入 auto-goal 的 verify/review 事件；独立复核率作为可观测指标（当前 14.4%）。
- 候选变化后旧 `result.json` 自动判失效，需要重新冻结并复验。

## 8. 闭环工作流

1. 任务开始：写 `state.json` 的 `next`。
2. `verify candidate create` 冻结候选。
3. `verify run <check>` 执行各类检查。
4. `verify assert log` 做日志断言。
5. `verify judge --plan` 判定必测覆盖与独立复核。
6. 失败分类：
   - 环境/认证 → `BLOCKED`，转 `wait_for: external` 或自动修复；
   - 编译/断言 → 自动修复后重跑，最多 2 轮；同错重复即停；
   - 候选不一致 → 重新冻结候选，旧证据作废；
   - 证据不足 → `INCONCLUSIVE`，补证或降级为推断。
7. `NEEDS_HUMAN` → 写 `state.json` 的 `wait_for` 与一句话请求。
8. 全部 PASS → `verify report`，交付；`state.json` 清理。

## 9. 落地计划

### P0（先做）

| 任务 | 内容 | 验收 |
|---|---|---|
| P0-1 | 修复 `.validation`：改为实体目录，定义目录结构 | 目录存在，可写 |
| P0-2 | 定义 `result.json` schema 与退出码，写 `references/schema.md` | 文档可查，样例通过校验 |
| P0-3 | `verify run native/editmode` 包住 `run-test.ps1`，产出 `result.json` | 一条命令跑 native 与 EditMode 均产机读结果与退出码 |
| P0-4 | `verify assert log` | 固定命令替代临时 grep，输出断言结果 |
| P0-5 | 修 `run-test.ps1` 日志默认路径（改到证据根），`tools/t3-env.ps1`、`tools/jn-build-test.ps1` 的 `.runs` 路径 | 不再写受控工作区或不存在目录 |

### P1

| 任务 | 内容 | 验收 |
|---|---|---|
| P1-1 | 跨 P4 + 两 Git 仓的候选冻结 | 三仓改动可冻结；候选变化旧结果判失效 |
| P1-2 | `verify judge` 门禁与独立复核校验 | 必测不全 exit 非 0；作者自查判 INCONCLUSIVE |
| P1-3 | `verify process clean` | 清理残留进程，检查 UnityLockfile |
| P1-4 | 五类 check 封装：`profiler-capture`、`full-dump`、`editor-probe`、`qa-feature`、`render-regression` | 每条命令无交互终端、产出 `result.json` |
| P1-5 | 去掉五类 Skill 的交互门（见 5 节） | 无人应答可完成 armed→signal→verify、提权采集、档位参数化跑测 |
| P1-6 | 功能地图 v0 | 能查到 3 个模块的验证命令；README 引用修正 |
| P1-7 | `push-android` 补固定脚本 | 不再手工拼 `adb` |

### P2

| 任务 | 内容 | 验收 |
|---|---|---|
| P2-1 | `NEEDS_HUMAN` 分类写入 `state.json` 的 `wait_for` | 人工停点只出现在三类 |
| P2-2 | 挂 SessionStart/Stop hook：预检环境、检查未闭环结果 | 会话开始显示环境状态；Stop 前未验证项被拦 |
| P2-3 | auto-goal 指标：独立复核率、验证覆盖率 | 可统计、可对比 |
| P2-4 | 把历史纠错沉淀为回归用例（D3D12 资源释放误判、读了 skill 没调用等） | 用例可重复执行 |

## 9.1 实施状态（2026-12-28）

P0 已完成并验证：

- P0-1 `F:/T3-FullStack/.validation` 实体目录已创建（经联接指向 `Unity-agent/T3-FullStack/.validation`），可写。
- P0-2 `result.json` schema 与退出码写在 `.agents/skills/verify/references/schema.md`。
- P0-3 `verify run native|editmode|playmode|build` 已实现，调用 `scripts/run-test.ps1` 与 `tools/jn-build-test.ps1`，产出 `result.json` 与状态退出码；EditMode/PlayMode 解析 NUnit XML。
- P0-4 `verify assert log` 已实现（`--pattern`/`--forbid`/`--min-count`/`--ignore-case`）。
- P0-5 `run-test.ps1` 默认日志改到 `.validation/standalone`；`t3-env.ps1`、`jn-build-test.ps1` 的 `.runs` 改为基于项目根推导并自动创建；`jn-build-test.ps1` 的 native 日志不再覆盖 build 日志。
- 2026-12-28 追加：三个脚本已归档到 `.agents/skills/verify/scripts/`（`run-test.ps1`、`jn-build-test.ps1`、`t3-env.ps1`），去掉硬编码盘符，改为 `-Workspace`/`-ProjectRoot`/`-EngineRepo` 参数与 `T3_WORKSPACE` 环境变量；`verify.py` 新增 `env manifest|launch` 子命令调用 `t3-env.ps1`；原 `T3-FullStack/scripts/run-test.ps1` 与 `F:/T3-FullStack/tools/` 已移除，工作区 CLAUDE.md 的验证命令改为 `verify.py run ...` 写法。
- 额外完成：`verify candidate create|check`（跨 Git/P4）、`verify judge`（候选一致 + independent review 门禁）、`verify report`、`verify process clean`。
- 验证：`verify/tests` 29 项通过；`scripts` 全量测试通过；`unity-engine-test` 10 项通过；`check_skill_paths.py` 通过（94 skills）；真实 Git+P4 候选快照与 PowerShell 假脚本集成链路通过。

P1 未开始：五类 check 封装（profiler-capture、full-dump、editor-probe、qa-feature、render-regression）、Skill 交互门改造、功能地图、push-android 固定脚本。

## 10. 文件改动清单

**新增**

- `F:/Agents/Unity-agent/.claude/skills/verify/SKILL.md`
- `F:/Agents/Unity-agent/.claude/skills/verify/scripts/verify.py`（或 `.ps1`）
- `F:/Agents/Unity-agent/.claude/skills/verify/references/schema.md`
- `F:/Agents/Unity-agent/.claude/skills/t3-feature-map/SKILL.md`
- `F:/T3-FullStack/.validation/`（实体目录）

**修改**

- `F:/T3-FullStack/scripts/run-test.ps1`：输出 `result.json`、日志改到证据根
- `F:/T3-FullStack/tools/t3-env.ps1`、`F:/T3-FullStack/tools/jn-build-test.ps1`：修 `.runs` 路径
- `F:/T3-FullStack/Project-T3/Docs/qa_actions/`：扩注册表、修 README 引用（P4 受控先 `p4 edit`）
- `Project-T3/.claude/skills/qa-render-test/SKILL.md`：修 `C:\Project-T3` 硬编码
- `Project-T3/.claude/skills/push-android/SKILL.md`：补脚本入口
- `unity-player-profiler-capture`、`t3-player-full-dump`：去交互门
- `F:/T3-FullStack/.validation`：修联接

## 11. 风险与边界

- P4 受控文件先 `p4 edit`，不 `p4 submit`。
- 不修改正式业务逻辑、`scene_waypoints.lua`、`auto_scene_job.lua`。
- `run-test.ps1` 的 UnityLockfile 限制：同一工作区不能并行验证；需要并行时用独立工作区。
- Full Dump 提权与 EULA：不绕过许可提示，只做非交互确认（预授权）。
- 不自动上传 dump、不自动写 JNPM 状态。
- 技能库在 Git 仓，改动按仓库流程；交付前列明临时包引用与本地脚本。

## 12. 验收指标

- 任务验证有 `result.json` 的比例。
- `run-test.ps1` / `verify run` 的真实调用次数（当前 0）。
- 独立复核率（当前 14.4%）。
- 五类 Skill 的无人应答完成率。
- 人工停点数量与类型（目标只剩审批、主观观感、登录）。
- 同一验证动作的临时脚本次数下降。
