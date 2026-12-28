# T3 功能地图

从 T3 工作区根目录运行。共用变量、就绪检查、经验沉淀和证据复核见 [verification-harness](../SKILL.md) 与 [操作手册](../references/verification.md)。离线用固定输入和独立进程，编辑器使用指定测试实例。每份证据记录功能名、实际入口、候选和预期，未执行路径保留为缺口。映射规则数据以 [catalog.json](catalog.json) 为准。

| 功能 | 关联 Harness 检查 | 证明范围 |
| --- | --- | --- |
| [TAI 普通与复合关卡](tai.md) | tai | 按 tai-validate 核对编译、开关关卡、加载和新增日志 |
| [TAI 相机巡检](tai-camera.md) | tai_camera（先完成 tai） | 完成 VH.tai 后按 tai-camera-validate 逐点核对位姿、预热、画面与回调 |
| [QA 路点规划](qa-scope.md) | qa_scope、render | 真实配置中按场景和板块得到相同路线 |
| [Silk 动态图层](silk-layers.md) | silk_layers、assets | 名称、ID 与导出资产头 |
| [StreamingLOD 调度](streaming-lod.md) | lod | Edit Mode 采样、预算和复用 |
| [进场、切场与卸载](scene-loading.md) | stream、feature | 运行时玩家、场景和资源释放 |
| [渲染画质与路点](render-route.md) | render、backend | Play Mode 管线、画质、实际画面 |
| [Inspector 高清预览](inspector-vt.md) | preview、binding、native、managed | 首帧、稳定后绑定、切换与释放 |
| [ASTC 转 BC7](astc-bc7.md) | binding、native、backend、managed | 冷热加载、真实格式、复制和回退 |
| [Vulkan 首画与读回](vulkan-readback.md) | backend、parallel、native、managed、binding | 首画、重建、帧序与 CPU 可见性 |
| [Vulkan 验证层](vulkan-validation.md) | backend、shader、render、native、managed | 逐类错误、路径覆盖与路点反例 |
| [VG 页请求](vg-streaming.md) | editmode、managed、render、native | 页范围、依赖、异常后的状态 |
| [Silk ECS 退出](silk-dispose.md) | editmode、managed、playmode、feature | 查询失效、事务、重复释放 |
| [Player 关窗](winplayer-close.md) | player | 帧内关闭、否决、重入、退出码 |
| [域重载与反序列化](serialization-reload.md) | native、managed、editmode | 缓存代次、类型树与预加载线程 |
| [SVT 驻留与驱逐](svt-residency.md) | native、managed、binding、render | 队列归属、缓存槽复用与驱逐 |
| [归档打开与重试](archive-open.md) | native、stream、lifetime、redgreen | 错误分支、引用计数和恢复 |

表中列出可关联检查，实际以本轮 plan 的 `gates` 与 `features` 为准。条目不会自动增加测试权限或启动应用；使用 `--only` 前先核对该项在 `adapters` 中。

配置示例值仅用于对应样例。改测其他内容时从验收要求或独立基线预先固定预期，记录产品回归，禁止修改预期掩盖失败。
