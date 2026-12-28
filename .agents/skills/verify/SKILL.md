---
name: verify
description: 统一验证入口。冻结跨 Git/Perforce 候选，跑引擎 NativeTests、项目 EditMode/PlayMode 测试与 jam 构建，做日志断言、进程/锁检查、必测门禁与任务报告，全部产出 verify-result-v1 的 result.json 和固定退出码。
---

# verify 统一验证 CLI

任何一次验证都通过同一个入口完成：先冻结候选，再执行检查，最后用计划门禁判定。
每个检查产出 `<root>/<task>/<check-id>/result.json`，字段与枚举见 [schema](references/schema.md)。
脚本用 Python 3.11+ 标准库，Windows 上由 PowerShell 调现有脚本。下文 `$s = Join-Path $SkillDir scripts`。

## 证据根

证据根优先级：`--root <dir>` > 环境变量 `VERIFY_ROOT` > 从当前目录向上找到的第一个 `.validation`。
结果、日志、XML 都落在证据根内，不写进受控工作区。

## 1. 冻结候选

```powershell
py -3 -B -X utf8 "$s/verify.py" candidate create --task <task> --repo git:<repo> --repo p4:<client>
py -3 -B -X utf8 "$s/verify.py" candidate check --task <task>
```

不传 `--repo` 时自动检测证据根上一级的 `jnunity`、`jnunity-packages`（Git）和 `Project-T3`（P4 客户端）。
`candidate check` 在任一仓库的 HEAD、差异、未跟踪文件、P4 opened 文件或 have 变更时返回 1。
任何检查完成后候选变化，`judge` 判 `INCONCLUSIVE`，必须重新冻结并复验。

## 2. 执行检查

```powershell
py -3 -B -X utf8 "$s/verify.py" run native   --task <task> --check native-1 --filter "<suite filter>"
py -3 -B -X utf8 "$s/verify.py" run editmode --task <task> --check editmode-1 --filter "<type>"
py -3 -B -X utf8 "$s/verify.py" run playmode --task <task> --check playmode-1 --filter "<type>"
py -3 -B -X utf8 "$s/verify.py" run build    --task <task> --check build-1 [--native-filter "<filter>"]
```

`run native/editmode/playmode` 调技能目录内的 `scripts/run-test.ps1`，`run build` 调 `scripts/jn-build-test.ps1`；工作区路径通过 `-Workspace` 传入，不硬编码盘符。
`--engine <Unity.exe>` 指定编辑器；`--timeout-minutes` 覆盖默认超时（测试 120 分钟，构建 180 分钟）。
状态判定：

- 进程退出 0 且（EditMode/PlayMode）NUnit XML 无失败、有用例 → `PASS`；
- XML 缺失或用例为 0 → `INCONCLUSIVE`；超时 → `INCONCLUSIVE`；
- 输出含 `Project busy` 或找不到 Unity 编辑器 → `BLOCKED`；其余非零 → `FAIL`。

## 3. 日志断言

```powershell
py -3 -B -X utf8 "$s/verify.py" assert log --task <task> --check logs-1 --file <log> --pattern "no new errors" --forbid "(?i)NullReferenceException" --min-count 1
```

每个 `--pattern` 至少命中 `--min-count` 行（默认 1），每个 `--forbid` 命中 0 行；否则 `FAIL`。
命中行（行号+文本）写入 `result.json` 的 `assertions`。日志不存在判 `BLOCKED`。
不要再用临时 `grep`/`Select-String` 拼判据。

## 4. 环境辅助

```powershell
py -3 -B -X utf8 "$s/verify.py" env manifest --task <task> --check env-1 --override "<pkg>=<dir>"
py -3 -B -X utf8 "$s/verify.py" env manifest --task <task> --check env-2 --restore
py -3 -B -X utf8 "$s/verify.py" env launch --task <task> --check env-3 --engine <Unity.exe> [--gfx vulkan] [--mode batch]
```

`env manifest` 调 `scripts/t3-env.ps1`：把本地 UPM 包目录写入 `manifest.json`（先 `p4 edit` 并备份到 `<workspace>/.runs`），
`--restore` 还原最近一次备份；`env launch` 启动 Editor。结果类型为 `env-manifest` / `env-launch`。

## 5. 进程与锁

```powershell
py -3 -B -X utf8 "$s/verify.py" process clean --task <task> --check proc-1 [--lock <UnityLockfile>] [--kill]
```

检查 Unity/Player 残留进程与 `UnityLockfile`。`--kill` 先结束残留进程再复查。
全部清理干净为 `PASS`，否则 `BLOCKED`。

## 6. 门禁与报告

```powershell
py -3 -B -X utf8 "$s/verify.py" judge  --task <task> --plan <plan.json>
py -3 -B -X utf8 "$s/verify.py" report --task <task> [--markdown]
```

`plan.json` 的 `required` 每项必须存在、`PASS` 且有非空 `evidence`；`require_review: true` 时还要求
`<task>/review.json` 的 `verifier` 与 `author` 不同且 `verdict: PASS`。候选未冻结、已变化或必测不全
一律 `INCONCLUSIVE`（退出 3），有 `FAIL` 退出 1，有 `BLOCKED` 退出 2。
`report` 汇总任务下所有 `result.json`，写 `<task>/report.json`，有阻塞项时退出 3。

## 退出码

| 退出码 | 含义 |
|---|---|
| 0 | `PASS` |
| 1 | `FAIL`（或候选已变化） |
| 2 | `BLOCKED` |
| 3 | `INCONCLUSIVE` / `NOT_RUN` / `NEEDS_HUMAN` |
| 4 | 用法或配置错误 |

## 约束

- 同一工作区有 `UnityLockfile` 时先 `process clean`，不要并行跑测试。
- `NEEDS_HUMAN` 只允许 `visual`、`subjective`、`device`、`login`、`approval` 五种原因，且必须写 `human_request`。
- 不在代码仓库内写结果；不自动提交、推送、回写工单。
