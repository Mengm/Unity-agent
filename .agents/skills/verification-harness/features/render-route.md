# 渲染画质与场景路点

QA 人员可查看当前渲染管线，按指定画质跑一条完整路线并检查实际画面。

## Sub-features
- pipeline 核对目标管线和有效屏幕。
- capture 逐路点采集，复核缺图、异常和可选基线差异。

## How to get to it (user POV)
在已进入游戏的 Editor 用 GameTest 查看当前画面状态。从项目 qa-render-test 选择已授权的场景和画质，回看原图和差异。

## Driving it with verification-harness
Preconditions: 先完成 Play Mode 就绪检查，读取[自动化执行器](../references/adapters.md)的 QA 路点渲染章节。采集前按项目 qa-render-test 阶段 0–2 核对玩家、画质回调、设备、场景 100 和原始画质。
- 管线。在 cli.pipeline 填入预期类型，选中 backend 后执行 `python -B -X utf8 $vh run $id --only backend_probe`。核对 gametest 的 t3.rendering.snapshot 响应、requestId、pipeline.type 和屏幕宽高，另核对实际图形 API 与日志。
- 采集。用[路点规划](qa-scope.md)的同场景输出及本轮 run_environment.json 填写顶层 `qa_render` 的 `scope` 和 `environment`。固定 `scene`、`total`、`quality`、`capture=true` 和已核验的 `cli`。选中 `render` 后执行 `python -B -X utf8 $vh run $id --only render`。监控首图、UI、导航和结束状态，核对 `metrics.json`、逐点 PNG、回到场景 100 和画质恢复。
- 对比。用户提供参考源时指定独立同画质 baseline，逐点核对位置、原图和差异图。多档按相同范围分轮执行。

## Gotchas
- 保留原始失败、救援和补拍标记。四维 19211 的历史样例从 67/70 张、56 张近白变为 70/70 张、近白为零，但第 16、68、69 点仍有导航失败，须单列。场景 63 曾出现 finished=true 和 SCENE_RESULT=false 同时成立。先按计划点号计算分母，再核对场景结果和实际位置。
- 管线探针、离线路点和归档回放均不能替代候选画面。缺图、导航失败、异常图和待复核差异均保留阻塞。
- 必须明确采集范围和画质。未经授权不要更新基准、发布报告或启动外部服务。
