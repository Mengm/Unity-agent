# Inspector 高清纹理预览

美术选中 VT Prefab 后应立即看到回退图，放大后能查看高清细节，关闭后临时绑定和资源恢复。

## Sub-features
- first 首帧与稳定帧分开检查。
- switch 两个 Inspector 共享、旋转、连续切换和释放。

## How to get to it (user POV)
在 Project 窗口选择目标 Prefab，拖动 Inspector 的预览区改变尺寸，旋转模型，再切换选择并关闭预览窗口。

## Driving it with verification-harness
Preconditions: Edit Mode，确认 VT 生效、材质及导入设置匹配。固定样例见工作区 `verification-877525/fixture2/fixture.md`。先核对夹具版本与临时文件归属。
- 用同一视角配对 128、256、512、1024 档首帧与稳定 PNG。对 _BaseMap、_MaskMap、_NormalMap 在预览相机回调记录 GPU 资源尺寸及 mip 数。该样例从 128 回退到相应高清档，另看图确认细节。
- 验证双窗口共享、关闭一个仍可用、最后释放和源材质未标脏。固定夹具两批各切换 100 次，核对实际代理命中、跳过、销毁及原场景 dirty 状态。登记 VH.preview 和已选的 VH.binding。

## Gotchas
- 历史 #877525 用 `python -B -X utf8 $proof preview877525 $first $second $after` 校验两批目录和退出后 JSON。固定样例检查 13 对 PNG 和 98 次代理命中，其他资产不能照搬。资源尺寸无法证明每个 draw 的实际采样层级。
