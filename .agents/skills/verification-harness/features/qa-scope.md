# QA 路点规划

QA 人员可按场景 ID 或板块名选择同一组路点，提前确认采集范围。

## Sub-features
- `scene`：按 ID 获取目标场景和路点数。
- `block`：用板块名复查同一条路线。

## How to get to it (user POV)
从项目 QA 渲染工具的范围预览选择单个场景，或选择它对应的板块。

## Driving it with verification-harness
- **Preconditions**：项目内 LuaJIT、场景表和在线路点表已同步。
- **执行**：按 [操作手册#t3-功能地图](../references/verification.md#t3-功能地图) 在配置中加入 `t3.qa_scope` 并运行 `VH.qa_scope`（自动核对 `--scene` 与 `--block` 路线、路点数和路线组一致，归档两份回执与 `scope_plan.json`）。复核后可将本轮 `scope_plan.json` 用于同一场景的 [QA 采集](render-route.md)。

## Gotchas
- 只有相同点数不足以确认相同场景；预估分钟数不作为超时判据。
- 此项不启动游戏，需要验证实际画面时仍保留 `VH.render`。
