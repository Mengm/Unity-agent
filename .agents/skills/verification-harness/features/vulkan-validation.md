# Vulkan 验证层与并行 Pass

开发者启用验证层后，检查从启动、进入场景、截图到退出的错误及功能覆盖。

## Sub-features
- layout 颜色深度附件、截图布局和输入附件。
- query 时间戳复用及并行提交。

## How to get to it (user POV)
在目标 Editor 进入 Play，运行选定场景的完整[画质路点](render-route.md)，回到起点再正常退出。

## Driving it with verification-harness
Preconditions: 确认验证层实际加载、图形 API、包解析目录、并行与回读路径。历史 v37 使用 Windows Editor、Android 目标、Vulkan、Pass 开 Draw 关，并非 Android 真机。
- 分段保存 Editor 和客户端原始日志。按 InvalidImageLayout、QueryNotReset、InputAttachmentTypeMismatch、InputNotProduced、00344、02699 统计，再查新增 Validation Error、设备丢失和重置。保留错误全名与上下文。
- 按实际 RenderPass 附件核对输入槽格式和生产者。切换并行提交做同路点对照，回读保留。按选中要求分别登记 VH.backend、VH.parallel、VH.shader、VH.render。

## Gotchas
- 历史场景 63 出现六项归零但 SCENE_RESULT=false、普通图仅 106/124 的记录。没有触发目标 Pass 或关掉截图时，零错误无效。发生 GPU 异常先保留现场并停止该轮。
