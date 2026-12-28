# ASTC 转 BC7 编辑器预览

开发者在 Windows Editor 预览 Android 纹理，可核对后台生成、磁盘缓存、重载后的真实绑定和画面。

## Sub-features
- cache 冷加载、重载、跨进程预热和 mip 升级。
- copy 即时及命令缓冲复制路径，包含不适用纹理。

## How to get to it (user POV)
在 Android 目标的 Vulkan Editor 打开角色或武器素材，分别选择漫反射、含透明通道的贴图、法线和遮罩。

## Driving it with verification-harness
Preconditions: 按目标分支确认 `-astcBC7Preview On`，与缺省关闭分开运行，保存原平台与缓存状态。用独立样本键或隔离缓存建立冷态。
- 记录首次回退与后台生成，释放后重载同 key，再重启复查 disk 命中。逐张记录 key、原因、真实 VkFormat、mip 和 GPU 读回。旧样例以 hit=1、ready 及 vk=145/146 交叉确认，法线作排除对照。
- 先载 mip 3 再请求 mip 0，确认整链可取。已命中对象分别经 Graphics.CopyTexture 和 CommandBuffer 复制，核实何时恢复普通上传、目标像素与后续绑定。检查预览开关两侧的首画和重画，登记 VH.binding。

## Gotchas
- 历史 `astc-bc7-ed5bcb40029d/report.md` 的 27 张中仅 7 张实际绑定。服务启动、生成缓存、两张都回退不能证明命中。首画黑但重画正常时转[读回排查](vulkan-readback.md)。
