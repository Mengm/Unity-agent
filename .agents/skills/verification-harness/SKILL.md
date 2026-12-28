---
name: verification-harness
description: 在普通对话或 auto-goal 中验证 T3 引擎、UPM 包和项目改动。用于按 Git 或 P4 差异自动选测、执行回归、核查验收证据、修复后重验或回放历史任务。支持 T3 Unity CLI、NativeTests 和归档检查。
---
# Verification Harness

按[操作手册](references/verification.md)从现场生成配置。只请求选测时返回命中原因、工具和缺口。要求验证时实际执行，按证据复核。

涉及候选冻结、WinEditor 构建、UPM 联调、Unity 测试、红绿对照、异常日志或渲染路点时，先读 [P0 接入说明](references/p0.md)。依据已授权范围填入适配器配置，优先复用 verify、unity-engine-test、qa-render-test 和 t3-proof-replay。不自动改动已有任务的配置。只规划时不执行启动、包切换或采集。

1. 普通对话直接用 [harness.py](scripts/harness.py) 的 `plan` 和 `start`。不需要原生 Goal，不创建 auto-goal 记录。已有 auto-goal 任务时遵循[隔离测试流程](../auto-goal/references/verification.md)。主控在编码结束后通过 `task.py harness` 登记计划，调用 `spawn_agent`（unity_tester，`fork_turns="none"`）独立执行。受派测试线程沿用原 ID 和权限，不再分派或创建 Goal，只返回短摘要和证据路径。
2. 根据本次改动、基线、候选、环境和验收声明选测。核对 [工具索引](scripts/tools.json) 中的真实入口。自动检查用 `run`，其余按计划执行并登记证据。Editor 操作用项目 T3 Unity CLI，先验证进程、工程和产物。
3. 失败时区分环境、覆盖不足和产品问题。按授权修复并重新运行相同断言。仅验收或只读请求不得改产品。重复失败先记录 `pivot`，跨仓连续三轮失败停止并报告。变更配置或候选后用 `harness ID 配置文件` 刷新原记录。
4. 核对原始输出，区分自查和独立复核。只在 `audit.ready` 为真且要求全部覆盖后通过。报告会话 ID、工具、证据路径、未覆盖项和阻塞。历史回放单独建档，明确哪些是本次实跑、哪些读取归档，禁止据此放行当前产品。
