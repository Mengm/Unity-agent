# TAI 普通关卡与复合关卡

`VH.tai` 按 [tai-validate](../../tai-validate/SKILL.md) 执行。仅选测、只读分析和历史回放不操作 Editor。

## 顺序约束

- 同时命中 `VH.tai` 与 `VH.tai_camera` 时，必须先完成并 `verify` 当前 `VH.tai`，再基于同一打开的关卡现场执行[相机巡检](tai-camera.md)；同轮同一实例、候选和关卡只开关一次。
- 若重新打开关卡或重新 `verify` `VH.tai`，先前基于旧现场的 `VH.tai_camera` 结论视为失效，必须重新执行相机巡检并再次 `verify` / `review` `VH.tai_camera`。

## 执行与留证

1. 遵守 [verification-harness](../SKILL.md) 的身份核对和工作区联调要求。Unity MCP 选中与 CLI 一致的测试实例，确认自定义工具可用。只读查询当前状态并保留日志基线。操作前保护用户未保存的工作，仅在确认可丢弃测试状态时执行“不保存”；有未授权改动或无法判断时停在写操作前并记录缺口。
2. 按 `tai-validate` 完成关闭、必要编译、选择关卡、打开和轮询。用户已指定目标或“上次关卡”时直接复用，未指定时先取得选择，角色未定义时同理。域重载后重新核实实例。工具缺失、目标不明或操作超时均不能代替通过。
3. 记录真实项目与进程、候选、关卡类型、场景名或布局和子关卡、角色、操作 ID、状态变化、编译结果与新增日志；复合关卡另查当前工作集预热及错误。需看图时检查实际截图。
4. 按 [操作手册](../references/verification.md) 用 `verify` 绑定状态回执、日志等原始文件至 `VH.tai`，再按权限 `review`；失败用 `fail` 留痕。仅在命中 `VH.tai_camera` 且 `VH.tai` 实测有效后继续[相机巡检](tai-camera.md)。
