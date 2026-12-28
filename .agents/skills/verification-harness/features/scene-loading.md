# 进场、切场与卸载

玩家从已登录的场景进入目标场景，再返回起点，验证加载结束后能继续操作和资源释放情况。

## Sub-features
- enter 确认玩家就绪、目标场景及加载界面关闭。
- return 复核返回、在途任务和资源回收。

## How to get to it (user POV)
从已登录的 T3 游戏内关卡入口进入目标地图，按该地图的正常返回操作回到起点。QA 场景巡检使用[路点入口](render-route.md)，单独记录它的覆盖范围。

## Driving it with verification-harness
Preconditions: 选定真实测试服、玩家、起点、关卡入口、目标场景 ID 和卸载观察窗口。无对应入口或玩家时报告阻塞。
- 切场前。执行 `python -B -X utf8 $client state`，记录 player_id、space_id、player_ready、loading 和资源基线。将 `print("SCENE", bd.sceneManager.currentSceneId)` 写入本轮仓外 UTF-8 文件 $query，执行 `python -B -X utf8 $client exec --file $query --read-only` 核对真实场景 ID。space_id 不能代替场景 ID。
- 留图。令 `$evidence="Project-T3/test_results/verification-harness/$id"`，用 `python -B -X utf8 $client screenshot --output-dir $evidence --name before` 留图。该工具限定输出在 T3 工程内。核对回执、文件和画面，将图片和响应复制到本轮仓外归档后再登记，不加入 P4。
- 进入和返回。按本轮指定的游戏入口操作，每次重新运行 state、场景查询和截图命令，分别用 entered 和 returned 命名。核对同一玩家、目标和起始场景依序命中、加载界面消失、可操作，查看本轮 Editor 日志增量。
- 卸载。用本轮同一观察窗口的资源计数、引用或 Profiler 记录核对指定资源及未完成请求。按任务将操作记录、状态、图片和资源证据登记到 VH.stream，业务断言登记到已选的 VH.feature。

## Gotchas
- 验证 JNFS 时核实 Simulation Mode 和实际加载代理，记录请求、取消、重新打开、最后一次引用与回收时刻。仅在目标构建支持时记录 D3D12.Memory.AssetFinalRelease 的 InstanceID、MainProfilerFrame、AllocationBytes、CommittedBackingBytes。分开报告逻辑卸载与最终显存释放。
- 状态查询无法代替切场操作。没有可用的实际关卡入口、资源证据或明确回收预期时保留对应缺口。
- 重登或玩家变化后重新核对会话。回到原场景不代表所有持久资源都应清零。
