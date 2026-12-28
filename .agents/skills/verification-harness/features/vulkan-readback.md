# Vulkan 首画与异步读回

首次 Blit、设备重建和并行提交后，读回应对应本次绘制或写入。

## Sub-features
- first 区分首次绘制缺失和 CPU 读取异常。
- order 同一命令缓冲内写入、复制和 CPU 可见顺序。

## How to get to it (user POV)
先在独立测试工程运行首次离屏绘制，再在目标场景执行实际截图或反馈回读。

## Driving it with verification-harness
Preconditions: 确认图形设备、线程模式、Pass 与 Draw 开关。工作区样例 `recreate-cb8c8c864bcb/ProbeProject/Assets/Editor/Probe.cs` 的入口为 `Probe.Run`。仅在隔离副本执行，夹具会主动退出 Editor。
- 用 64×64 线性 RGBA32 固色 (64,123,214,192) 绘制一次，分别读到两个预填品红的 CPU 纹理，再重画复读。对照首像素、全图唯一颜色数和绿色清屏对照。重建组须看见第二次实际设备初始化。
- 并行问题再跑关闭和开启两组。用不同帧号标记 SetBufferData 或计算写入，记录写入、复制、提交、完成和 GetData 返回值，核对首帧及连续帧。保存原始序列及故障现场。

## Gotchas
- 历史 v37 与首画探针覆盖不同路径。预热、重复绘制或同步取原生指针可遮蔽问题。无 device lost 不能证明顺序正确，局部顺序问题也不能解释所有 GPU 挂起。
