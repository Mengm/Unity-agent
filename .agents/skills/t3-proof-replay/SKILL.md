---
name: t3-proof-replay
description: T3 修复后复测、Unity 原生测试结果不确定、退出码为零却没有用例、EditMode 或 PlayMode 验收、Inspector 高清预览历史对照时用。补充 unity-engine-test 的结果核查，不负责启动 Goal 或交付。
---

# T3 Proof Replay

先读当前任务的启动、平台和权限要求。在已有验证流程上添加以下核对，避免重复安排已执行的测试。

1. 取原需求、改动和反例，预先固定必测全名、故障信号与相邻正常路径。记录仓库、基线、实际差异、Editor 或 Player、包解析路径、场景与关键开关。遵循工作区的本地启动脚本和 P4 要求。仅在授权测试时启动。用户指定跳过编译或只分析时保留未验项。
2. 引擎测试按 find-local-skill 解析 unity-engine-test，使用其候选校验和隔离运行器。复核当前版本须在运行前后验证候选，测试或产物变动就生成新候选。每轮使用新输出目录，保存原始日志、退出码、失败样本和通过样本。先确认旧版命中目标故障，再看同用例新版和邻近路径。无法得到旧版时明确证据范围。
3. 在当前任务目录用 Python 3.11 执行本技能 scripts/replay.py。以下为参数形式，路径均来自本次运行。native 的首个参数只用本地可信 unity-engine-test 自带的 parse_native_results.py。--expect 按运行前清单逐项传入，不能从已通过列表反推。

```text
native PARSER CANDIDATE.json RESULT.json [INDEPENDENT_RESULT.json] --expect Suite.Case1 --expect Suite.Case2
nunit RESULTS.xml --exit-code EXIT --expect Namespace.Class.Case
preview877525 FIRST_DIR SECOND_DIR AFTER.json
```

native 读取每份 result.json 同目录的 console.log，核对原始哈希、候选、进程和测试清单。仅适配已知的 ISO 时间戳和十六进制线程号前缀。多份结果的 PID 和原文须不同，PID 重用须拆开检查进程起止时间。nunit 用于 NUnit 3 全绿必测集，需在外层核对新文件、版本和退出码来源。preview877525 仅适用于该 Inspector 固定夹具的两轮 100 次切换、13 张 PNG、三种 GPU 绑定和退出状态，不能外推视觉主观质量。

4. 返回 HOLD 或非零时按版本不符、未命中、解析失败、真实失败分流。先修采集或环境，原文完整可只重放解析。功能失败时只在授权范围内修复，并对新候选重跑原失败用例、相邻回归和受影响的场景。间歇失败要保留首次失败和全部重试次数。跨仓连续验证失败三次或超范围按项目要求停止。不可删用例、改阈值或换场景换取通过。
5. REPLAY_OK 仅覆盖输入文件。回报当前实测或历史回放、版本、命中数/预期数、实测指标、剩余异常和原件位置。运行时必须单列是否命中实际路径，截图一致不能代替正确性。独立复测还需核对执行者和环境。已用 auto-goal 时沿用原记录，不新开目标。

## 路点图像对照

T3 场景白屏排查用 `python scripts/scene.py BEFORE AFTER --scene 19211 --total 70`，按任务替换场景和总数。需要 Pillow、numpy 及每轮的 run_environment.json、pixels.csv 和 scene_artifacts。脚本核对图像 SHA256、场景、计划坐标、分辨率、包版本和图形环境，重算普通图 RGB 三通道均至少 230 的面积。只适用于以 90% 为近白阈值的这类筛查。按同路点配对，同时列出完整分母。退出 2 表示输入异常，1 表示仍有导航失败、缺图或候选近白，0 仅表示该信号未见异常。检查救援操作、真实相机位置、条纹和画质，不能据此推断编码命中率。
