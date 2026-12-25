---
name: unity-engine-test
description: Unity 引擎测试与回归测试。验证 C++ 修复、竞态复现、红绿验证和修复前后对照。运行 NativeTests、解析 UTP 事件，核对候选及产物，区分开发自测、独立复测与运行时验收。
---

# Unity 引擎测试

开发自测和独立复测必须对应同一基线、实际差异、构建和必测清单。独立复测从原件确认版本，另建目录执行，可复用输入，不沿用作者的结果。候选变更后重新验证。执行受当前任务授权和项目规则约束，测试不授予修改、发布或回写权限。

1. 读取[回归设计](references/regression-testing.md)，按风险列出必测、补充项、预期和失败对照。先确认现有项目 QA 入口。需要查构建记录时用 [unity-engine-build](../unity-engine-build/SKILL.md)。
2. [冻结候选](references/candidate-verification.md)，将批准范围、基线、差异、实际构建和用例绑定。源文件或测试变化都需要重新定版。
3. 有 NativeTests 时按[隔离要求](references/isolation.md)准备环境，再看[原生测试命令](references/native-tests.md)。游戏内任务另按[运行时核验](references/runtime-validation.md)执行。不要把单元测试当成业务场景通过。
4. 用[报告和判定](references/test-report.md)汇总实际运行证据。必测缺失、证据不符或未命中路径时不得放行。

脚本用 Python 3.11+ 标准库，Git 候选另需 Git。下文 `$SkillDir` 为本文件所在目录，`$s = Join-Path $SkillDir scripts`。所有路径取自当前任务，输出保留在工程外。
