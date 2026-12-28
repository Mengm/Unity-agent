# Silk ECS 流式加载退出

切场或退出 Play Mode 时应安全结束事务、释放查询和 World，并允许重复清理。

## Sub-features
- order 查询先释放、World 先关闭和事务仍活动。
- repeat 再次 Dispose 和下一次进场。

## How to get to it (user POV)
从含 Silk ECS 资源的场景返回并退出 Play，再进一次。EditMode 在 Test Runner 选择 StreamingAssetECSLoaderV2DisposeTests。

## Driving it with verification-harness
Preconditions: 确认 ECS 版本、目标包、场景和对象归属，记录默认与流式 World 的初始状态。
- 固定四个用例后通过 `nunit.editmode` 执行。逐一检查 DisposeAfterWorldShutdownDropsStaleQuery、DisposeAfterQueryReleasedStillDisposesWorld、DisposeCompletesExclusiveTransactionBeforeReleasingWorld 和 DisposeCanBeRepeated。
- 真实路径采集退出前后 World、事务、查询及异常日志，检查二次进场和引用清空。按[场景流程](scene-loading.md)验证资源，核对 VH.editmode 和已选的运行时项。

## Gotchas
- 历史 #879387 的红版在 Query 已释放路径出现 ObjectDisposedException。修复侧 4 项通过不证明游戏事故的首次释放顺序。导出图层存在也不能证明生命周期安全。
