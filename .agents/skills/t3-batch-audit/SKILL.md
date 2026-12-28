---
name: t3-batch-audit
description: T3 多工单、多会话汇总补证、核对 Goal 遗漏、跨仓 MR 目标和 JNPM 收尾对账时用。只读检查批次快照，单个工单的实际回填沿用 jnpm-close-fix。
---

# T3 Batch Audit

以原始工单清单为分母。复用已有线程和任务状态，禁止仅从已返回结果生成分母。先区分只读分析、修复、交付、发布、关单的授权。使用本技能 scripts/audit.py，Python 3.11，无网络写入。

## 批次复核

```text
goals PLAN.json --total N [--parent TASK_ID] [--tasks TASKS_ROOT]
```

PLAN 为 JSON 数组，每项含字符串 issue（纯数字）、thread（原会话 UUID）、level（证据级别）。也可用含 data-id、data-level 和原会话链接的 GPM-853588 表格。仅用于一单一线程的批次。--parent 可重复，传入登记过该报告的主任务 ID。默认从 ~/.codex/auto-goal/tasks 读 state.json。只核验各线程记录状态和指定主任务对当前报告的哈希，不检查每个子项文件，不表示线上状态。

- NO_LOCAL_GOAL 先读原线程与其他存档。CHECK_RECORD 按记录时间查后续接续或替代任务。禁止以同线程最新一次通过覆盖未完成项，也不能因旧任务无记录宣称漏做。
- REPORT_CHANGED 找原快照，或按最新候选重做受影响的检查。以新文件名保存每轮原件，汇总页可更新。PARENT_OPEN 查明权限或依赖是否已解除。需要正式验收时再按已有 auto-goal 流程核对记录与原始证据。
- 按构建、平台、模块标识和符号匹配情况共享证据索引。不复制其他工单的归因。只证实崩溃点时单列直接原因，追到首次非法写入、错误时序或可区分假设的对照才提升根因置信度。缺证时列最小新增观测与取得条件，其他单继续。
- 不自动派生会话。并发与写入按当前授权执行，共用分支串行修改，每单检查实际差异。异常处理后按同一清单重跑，汇总覆盖数、已解决差异、待决策项及对应证据。

## MR 回读

```text
mrs EXPECTED.json OBSERVED.json
```

两份都是 JSON 数组。计划每行含字符串 issue、repo（jnunity 或 jnunity-packages）、project（实际 Codebase 完整项目路径）、source、head（40 位提交 ID）。依据已核实的本地开发分支与待交付版本生成。实际表独立取自 Codebase 回读，同样字段另加 url、target、status、mentions_issue（布尔值），禁止用计划值填空。脚本适用于项目末段与入口同名、每个 MR 仅对应一个工单的 T3 流程。服务命名不同或合并单须人工核实映射。

目标固定为 jnunity → T3/unity-2022.3.67f1，jnunity-packages → mainline。创建前检查授权范围、实际仓库、源分支、目标和本次提交集合。创建后用 bytedance-codebase 取回真实字段，逐个验证。脚本返回 2 表示输入无效，1 表示有差异，0 仅表示所查快照一致。开放 MR 的 NOT_MERGED 是等待信号，创建任务可已成功。分支、版本或关联不一致时先查重和重新回读，不重复建单、不自动改目标。

只有用户已授权对应写入才按 jnpm-close-fix 执行。先回读已有评论与状态，避免重复，写后再读。合入、发布和关闭分别核实。授权或流转权限不足时保留草稿，汇总一次需要人的决定。
