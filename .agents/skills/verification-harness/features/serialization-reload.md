# 域重载与异步反序列化

脚本重载后再次加载二进制 Prefab，脚本字段和类型树应来自当前代次，实际覆盖预加载线程。

## Sub-features
- reload 多轮脚本重载与字段一致性。
- cache 旧缓存保留、类地址复用和类型树分支。

## How to get to it (user POV)
独立工程运行 ReloadProbe，再在目标 Editor 重载脚本、进入 Play 并加载相关资源。

## Driving it with verification-harness
Preconditions: 历史 #852349 工程见 `JNPM-852349/Probe/Assets/Editor/ReloadProbe.cs`。该夹具会修改序列化模式、创建资源并退出，只在隔离副本运行。
- 用指定候选在隔离工程执行 `-executeMethod ReloadProbe.Run`，等待脚本自行退出。原样例 5 轮，每轮 32 个 Prefab。逐轮核对 passed、deserializedOffMain、字段内容和最终 PROBE PASS 与进程退出码。
- 针对 #861837、#866108，另选保留旧脚本缓存的 NativeTests。覆盖域重载前后相同类地址但不同代次，以及恢复托管引用与生成类型树两条入口，核对红绿差异。

## Gotchas
- 只有主线程反序列化或仅看到末尾 PASS 时，预加载覆盖仍不成立。历史探针的 160 次读取与原生缓存故障对照是不同证据。
