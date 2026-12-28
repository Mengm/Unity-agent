# StreamingLOD 调度

编辑器用户可在临时场景中检查相机采样、完成队列和对象复用后的调度。

## Sub-features
- sampling 检查调度频率、冷却和失效处理。
- lifecycle 检查重入、复用、分阶段预算及稳定期分配。

## How to get to it (user POV)
在 T3 Editor 停留于 Edit Mode，从项目 Unity CLI 运行调度专项。

## Driving it with verification-harness
Preconditions: 先完成身份检查，记录当前活动场景和已有错误。确保没有进入 Play Mode 的请求。
- 调度专项。包含 StreamingLOD 路径或符号时检查计划是否有 VH.lod。明确要求专项时可用 `"required":["lod"]`。固定 cli 后由 Harness 调用 `python -B -X utf8 $cli --cwd Project-T3/client --port $port --json test_streaming_lod_scheduling`，其中 $port 取自 whoami。
- 核对输出。检查 response.json 返回 0，含 60 次调度、重入、池复用、独立 0.5 ms 与 0.1 ms 预算，以及空渲染器 600 次稳定调度分配 0 B。确认临时场景关闭并恢复原活动场景。

## Gotchas
- 返回 233 时检查模式和忙碌状态。不要为重试退出用户的游戏。
- 临时场景只测调度。实际贴图跳变在相同路线、距离和画质下另跑[渲染画质](render-route.md)。
