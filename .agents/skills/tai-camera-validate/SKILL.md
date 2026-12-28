---
name: tai-camera-validate
description: TAI 验证的相机巡检扩展。按 SceneViewCameraInfo 移动到指定视点，或按书签列表逐段平滑移动，同时查询加载状态、截图并分析画面。用于 TAI 定点验证和多视角巡检。
---

# TAI 相机巡检

先读取并执行 [基础验证技能](../tai-validate/SKILL.md)。如果当前任务刚执行完基础流程且仍在同一关卡，直接继续，不再次关场景。沿用用户已选关卡和不保存策略。巡检全程执行基础技能的「Dialog 弹窗处理」：遇到弹窗都关闭，保存类选“不保存”，关闭后重新核对状态；无法关闭时如实报告阻塞。

## 选择视点

- 用 `tai_get_scene_camera_info` 读取当前 Scene 视角和关卡书签；`name` 精确筛选，`offset/limit` 分页，遍历 `next_offset` 直到所需书签齐全。`asset_path` 可以读一个独立 SceneViewCameraInfo 资源。
- 复合关卡的书签属于当前编辑子关卡，记录 `layout_id/active_tile_id/scene_name`。不要把其他子关卡的局部坐标直接套到当前场景；需要其他子关卡时，用相同布局和指定 `tile_id` 重新打开后再读取。
- 用户指定一个书签时定位到该点；指定列表时按用户顺序执行；只说“按列表巡检”时使用返回列表的稳定顺序并说明。不存在、重名、空列表或类型不匹配时展示可选项，不编造坐标。不要把书签的 `CameraData.position` 当作 Scene View 的 pivot。
- 开始前记录当前视点作为恢复选项。只移动 Scene View，不改游戏 Camera、不创建场景对象、不改书签、不保存关卡。用户需要修改资源时另按其要求处理。

## 平滑移动

用本技能的 [scripts/move-scene-view.cs](scripts/move-scene-view.cs) 作为 `execute_code` 的**方法体**执行，不将其写入 Unity Assets。它通过 `EditorApplication.update` 插值，避免后台 `delayCall` 停滞或主线程循环阻塞。先用 `unity_reflect` 确认项目支持 `SceneView.LookAtDirect` 和只读 `cameraDistance`；脚本基于这些 API。

每次执行脚本前，用另一次 `execute_code` 调用 `SessionState.SetString("TAI.Validation.CameraMove.Request", requestJson)` 设置请求。由 JSON 序列化器生成字符串，正确转义后放入 C# 字符串；不要拼接未经转义的用户名称。请求格式：

```json
{"action":"start","duration":2.0,"target":{"Name":"实际书签名称","CameraData":{"position":{"x":0,"y":0,"z":0},"rotation":{"x":0,"y":0,"z":0,"w":1}},"IsOrthographic":false,"In2DMode":false}}
```

`target` 应直接使用 `tai_get_scene_camera_info` 返回的完整 `bookmarks[i].info` 或单资源的 `data.info`，上面的数值仅说明格式，不能作为真实视点。`duration=0` 表示直接定位；巡检默认每段 2 秒，可遵从用户时长。一次移动一个书签，完成后采集证据，再移动下一点，所以每个点都有可分析画面。

- `{"action":"status"}`：查询位移状态，无需重新启动。
- `{"action":"stop"}`：卸载 update 回调并停在当前位置。用户中止、关卡改变、域重载、进入 Play Mode、窗口关闭或异常时停止本轮路线。重载会丢失回调，脚本将旧 running 状态报告为 interrupted。
- 完成后用 `tai_get_scene_camera_info.current_view` 校验实际位置和旋转，不能只信脚本的 completed。位置误差默认 ≤0.05 Unity 单位，角度误差 ≤0.2°；正交/2D 约束或大型世界导致偏差时记录实际误差，不伪报到点。SceneViewCameraInfo 未保存 pivot/size，脚本保留当前 Scene View size，用目标位置和 cameraDistance 求 pivot；因此不承诺恢复未记录的历史缩放范围。

## 监控、截图、分析

每段移动前后查询 `tai_status`，途中根据段长适量轮询位移状态；较长路线按基础技能的等待上限与异常策略执行。需要观察动态加载时可途中截取少量对照图；主线程不可用时不能承诺连续视频或逐帧采样。

到点后等至少一次编辑器重绘，再读取当前工作集 `prewarm`、`composite_errors` 和新 Console 错误。要求加载完成的验证，应等待当前位置预热完成或明确记录超时/进度不可用；不能把移动前的 100% 当成移动后也就绪。

调用 `manage_camera(action="screenshot", capture_source="scene_view", include_image=true, output_folder="Temp/TAIValidation/<本次运行>", screenshot_file_name="<序号>-<清理过的书签名>.png")`。保持 `view_target/view_position` 不设置，防止截图工具再次调整视角。检查实际返回图片；如只有路径则用图片查看工具打开。

针对任务检查：物体缺失、加载空洞、接缝、地形/植被/阴影突变、材质异常和可见错误。关联书签、实际位姿、预热阶段、时间及日志；单张截图不能证明无闪烁或无加载问题。疑似问题在同一点重拍或与相邻视点对照后再下结论。不要自动修改渲染参数来“修好”截图。

完成报告列出关卡与书签顺序、到点与预热结果、截图链接、观察到的问题和未验证项。默认停在最后一个视点；用户要求恢复时使用记录的初始视角。结束或异常时确认没有遗留运动回调，不删除用户数据。
