# Virtual Geometry 页请求

场景进入高密度几何区时，合法页照常加载，异常页不会污染其他对象的驻留或优先级。

## Sub-features
- range 整段页范围、注册索引和反向映射。
- dependency 父子顺序、环和失败后的状态。

## How to get to it (user POV)
从 Unity Test Runner 的 EditMode 选择 VGStreamingRequestTests 对应用例，再在触发场景检查几何显示。

## Driving it with verification-harness
Preconditions: 核对当前包和测试源。历史 #878652 使用隔离测试类 VG878652，先按本轮源码确定完整测试名。
- 按 `nunit.editmode` 固定红绿清单，运行 `python -B -X utf8 $vh run $id --only editmode`。覆盖越界、跨 Mesh 范围、无效注册索引、反向表不一致和依赖段越界。检查拒绝发生在 LRU 或优先级写入之前。
- 同批混入合法请求，核对父页先行、共享父页取高优先级、重复访问更新引用、环路无残留。另验真实包解析和目标场景。

## Gotchas
- 历史旧版有 6 个指定失败，修复侧 15 项通过。只对两边共有用例做红绿归因。隔离 XML 不覆盖发布包、GPU 反馈队列或游戏画面。
