# Silk 动态图层导出查询

关卡开发者可在场景清单确认动态图层，再用名称或 ID 查询导出的资源头。

## Sub-features
- `list`：核对场景、图层名称和 ID。
- `query`：核对按名称与按 ID 查询结果及命中明细。

## How to get to it (user POV)
打开 [Silk 查询工具](../../silk-streaming-inspect/SKILL.md)，从目标场景清单选择动态图层，按名字或数字 ID 查询。

## Driving it with verification-harness
- **Preconditions**：Lithos 场景中存在唯一的 `*_streaming.prefab` 和 `ReleaseData/Silk/BlockV2~/*.bin` 导出数据。
- **执行**：按 [操作手册#t3-功能地图](../references/verification.md#t3-功能地图) 在配置中加入 `t3.silk_layers` 并运行 `VH.silk_layers`（自动核对清单、按名称和按 ID 查询结果与资源头数量一致并归档三份回执）。

## Gotchas
- 缺索引或局部解析失败也可能退出 0，需检查实际明细与汇总；此检查适用于预期非空的图层。
- 资源头数量无法证明具体 prefab 归属或运行时可见性，必要时复核源场景、VG 开关和实际玩家距离，补做[切场](scene-loading.md)和[画面验证](render-route.md)。
