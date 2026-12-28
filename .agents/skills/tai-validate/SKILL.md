---
name: tai-validate
description: 通过 Unity MCP 验证 TAI 普通关卡与复合关卡。用于 TAI 改动后的编译、打开关闭、加载状态、日志和截图验证；先不保存关闭当前关卡，再编译改动并让用户选择目标关卡。
---

# TAI 基础验证

使用当前项目的 Unity MCP。首次使用说明正在应用本技能。调用 `mcpforunity://custom-tools` 检查工具，读取 `mcpforunity://instances`；多个实例时按项目路径选择并固定实例。工具未直接暴露时用 `execute_custom_tool(tool_name, parameters)`，不要因为工具列表缺少顶层函数就重装 MCP。

## Dialog 弹窗处理（全流程适用）

- 验证、编译、关卡开关、相机移动和截图期间，遇到 dialog 弹窗都主动关闭，不再逐个向用户请求确认。先读取标题、正文和按钮，记录与验证有关的错误信息。
- 保存类弹窗一律选择“不保存 / Don't Save / Discard”；普通信息、警告和错误提示选择“确定 / OK / 关闭”。带操作确认的弹窗选择“取消 / Cancel / 否 / No”或关闭按钮来 dismiss，不把“关闭弹窗”理解为确认删除、覆盖、提交等操作。不要盲按 Enter 接受默认按钮。
- 优先使用可用的弹窗操作工具；原生模态 dialog 可能阻塞 Unity MCP，此时使用已启用的原生 UI 控制能力关闭。不能用同一个被阻塞的 MCP 执行代码来假定已处理原生弹窗。当前没有相应 UI 能力时，明确说明弹窗及阻塞原因，请用户手动关闭；不得伪报成功或无限轮询。
- 关闭后重新查询 Unity/TAI 状态再继续。错误 dialog 被关闭不代表操作成功，失败仍应记入验证结果。同一错误反复弹出时停止重复触发该操作，保留诊断信息并报告。

## 固定流程

1. **先关闭当前 TAI 关卡，不保存。** 关闭前只读 `tai_status`，记录项目路径、普通/复合类型、`scene_name`、`layout_id`、`active_tile_id` 和角色，作为“上次关卡”候选。调用 `tai_close` 并轮询 `tai_status`，确认 `busy=false`、`operation_phase=completed`、`is_open=false`、复合状态为 `Closed`。它关闭的是 TAI 生命周期；不要用普通 `manage_scene.close_scene` 替代。TAI 留下空的临时工作场景是正常情况，不需要删场景文件。保存弹窗一律选“不保存”；没有关闭弹窗能力时说明阻塞，不要声称已经关闭。
2. **有代码改动先编译。** 对照本次改动及工作区检查 C#、asmdef、插件脚本和相关生成代码；不确定是否已编译时编译一次。调用 `refresh_unity(mode="force", scope="all", compile="request", wait_for_ready=false)`。等待 editor state 的编译、域重载、资源更新完成，且状态新鲜；读取 Console 的编译错误。请求返回成功不是编译成功。遇到本次代码的编译错误，修复后再编译；编译失败不得继续开关卡。
3. **让用户选择关卡。** 编译期间可以读取 `tai_list_levels` 的分页列表并提出选择问题，开关卡前必须取得选择。给出“上次关卡（显示类型、名字和 ID）”与“选择其他普通／复合关卡”。用户在本次请求中已明确给出目标或说“上次的”时视为选择完成，不重复询问。没有明确目标时不能因等待超时自行选一个。只展示少量候选，可按 `filter` 搜索。
4. **打开并等待。** 普通关卡用 `tai_open(kind="normal", scene_name=...)`；复合关卡用 `tai_open(kind="composite", layout_id=..., tile_id=...)`，不用普通场景 API 打开复合工作空间。角色沿用当前有效角色，若为未定义则给出 `tai_list_levels.roles` 让用户选。记录操作 ID，轮询到 `busy=false`，检查操作结果和实际关卡标识一致。只有验证成功后才记为“上次成功关卡”。
5. **验证与报告。** 检查状态、打开后的新日志与任务相关行为；需要视觉验证时使用 `manage_camera(action="screenshot", capture_source="scene_view", include_image=true)`。截图放在项目 `Temp/TAIValidation/<本次运行>/`，避免把截图导入 Assets。展示有代表性的截图，报告通过项、未通过项及限制。默认把验证后的目标关卡保持打开，用户要求关闭时不保存关闭。

## 上次关卡与状态

- 优先用本次关闭前记录，其次用当前项目中本技能保存的成功记录。可用 `EditorPrefs` 存储 JSON，键为 `TAI.Validation.LastLevel.<项目完整路径>`，内容包含 `project_path/kind/scene_name/layout_id/tile_id/role`，仅在成功打开后更新。这份记录用于跨域重载和跨聊天恢复，不写入仓库配置。
- 没有成功记录时，可只读调用 `TAISceneConfigManager.GetLastSwitchScene(TAIContext.Main)`，但它仅能证明子场景名字，不能证明上次复合布局。把它显示为类型待确认的候选，不能猜测复合布局或悄悄当成普通关卡。
- `tai_status.prewarm` 为复合关卡**相机附近预览工作集**进度，不是全世界或普通关卡完整加载百分比。`null` 表示不可用；普通关卡用打开阶段和日志判断，不编造百分比。`operation_phase=completed` 仅表示 TAI 初始化完成，仍需检查 `prewarm` 和 `composite_errors`。
- 检查 Console 不清空历史；用操作前后日志快照、堆栈和发生阶段区分新增错误与已有错误。仅按 `error CS` 过滤不能代替全部运行错误检查。
- 同步初始化占用 Unity 主线程时 MCP 可能暂时超时；域重载也会短暂断连。先重试只读状态，不重复提交打开。通常每 2–5 秒查询一次；连续 60 秒无状态/进度变化时读取一次日志并报告，默认累计等待 180 秒后停止本轮轮询，保留正在运行的操作，不强制重启编辑器。用户授权更长等待时遵从。不要因工具超时就宣称加载失败。
- 本轮内的监控只在当前任务运行。用户明确要求稍后、持续后台或周期监控时使用应用自动化工具，提示仅在有意义的状态变化、失败或需用户处理时通知。

## 扩展巡检

用户要求按 SceneViewCameraInfo 定点、沿书签列表平滑移动或多视角分析时，继续使用同级 [tai-camera-validate](../tai-camera-validate/SKILL.md)。基础流程已经完成时不要再次关闭、编译或询问同一关卡。
