---
name: diagnose-upr-performance
description: "Analyze Unity UPR reports for low FPS, frame-budget overruns, stutters, and repeated frame-time fluctuations using API data, cross-thread timelines, and event metadata. Use for UPR report URLs or saved UPR JSON; do not use for Tracy or RenderDoc captures."
---

# UPR 性能根因分析

从逐帧数据定位持续成本与尖峰，再用相邻帧时间线和事件元数据追到触发路径。旧报告的结论只能作为待验证假设，不能直接套用到新版本。

## 认证与工作目录

- 读取 [API 与认证](references/api-and-auth.md)，确认 `/open-api` 与站点 `/backend` 的区别。
- 本 skill 不包含凭据。该私有部署的 `/backend` 使用登录 Cookie；从用户明确提供的独立文件或环境变量读取，只发送到报告所属 origin。不要从浏览器配置目录搜集凭据，不要写入 skill、代码、报告、manifest 或 Git。
- **下载前检查 Cookie。** 优先复用当前会话已授权的 Cookie／文件路径，其次检查 `UPR_COOKIE_FILE`、`UPR_COOKIE`；均未提供时，按认证参考中的[本机固定凭据文件](references/api-and-auth.md#local-cookie)读取。只报告有无配置或文件是否可读，不输出值。不要要求已提供有效凭据的用户重复获取。
- **缺少 Cookie 时主动引导。** 没有凭据、文件不存在／为空或格式无效时，按 [获取 Cookie 提示](references/api-and-auth.md#missing-cookie) 给用户完整步骤，说明当前无法下载受保护数据，并请用户保存到独立文件后提供路径。不能只抛一句“需要 Cookie”，也不要先批量请求接口再报错。等待期间可继续分析已下载数据。
- **过期时提示更新。** `401` 或 `invalid login state` 时停止依赖此认证的请求，用同一流程提示重新登录、刷新请求并更新 Cookie 文件；`403` 同时提示确认账号对报告的访问权限，不把所有权限错误都判成 Cookie 过期。
- **纯离线分析不索要 Cookie。** 已有本地 JSON 足以完成的 `analyze`、`inspect`、`fluctuation` 直接执行；需要补充线上证据时再检查认证。
- 用户只给了 `id.unity.cn/.../conversations/...` 时，这是登录地址，不能当作报告 ID；从可见页面恢复真实报告地址，或请用户提供 `/report/<uuid>`。
- 默认分析整份报告；“前 N 帧”指序列中最前 N 个采样帧，先核实实际帧号。指定帧号范围按含端点处理。不得继承上一个报告的截断范围。
- 每份报告独立输出目录，保存原始 JSON 与 manifest。分析请求不授权修改引擎、启动游戏、调整线上配置或发送报告。

## 可复用脚本

需要 Node.js 20+，仅使用内置模块，不调用模型 API。入口为 `scripts/upr.mjs`；先运行 `--help` 查看命令。

```powershell
$uprTool = 'C:\ForkFolder\Unity-agent\.agents\skills\diagnose-upr-performance\scripts\upr.mjs'
# Cookie 文件由用户准备，放在 skill 和输出目录之外。
node $uprTool collect --report 'https://gtl-upr.dailygn.com/report/REPORT_UUID' --out 'C:\Temp\upr-run' --cookie-file 'C:\Private\upr-cookie.txt'
node $uprTool analyze --dir 'C:\Temp\upr-run'
# 精确到 API 提供的实际帧号；数据库 id 由脚本自动映射。
node $uprTool get --report 'https://gtl-upr.dailygn.com/report/REPORT_UUID' --out 'C:\Temp\upr-run' --kind flame --frame 42013 --cookie-file 'C:\Private\upr-cookie.txt'
node $uprTool inspect --input 'C:\Temp\upr-run\flame-42013.json' --frame 42013
```

示例中的 REPORT_UUID 必须替换为用户报告 ID；不要照抄历史 ID。脚本只读 `/backend`；公开 Open API 的使用另见认证参考。支持 `UPR_COOKIE_FILE` / `UPR_COOKIE` 环境变量，不把 Cookie 值放入命令行参数。缓存只复用 URL 和 SHA-256 匹配的文件；未完成采集重新读取时使用 `--refresh`。

## 分析顺序

1. **确定采集条件。** 记录设备、CPU/GPU、版本、分辨率、目标帧率、线程列表、Deep Lua/Mono、截图与 GPU profiling 开关。缺失的构建哈希、驱动、启动参数和实际线程模式明确列出，不能从版本字符串推定二进制相同。
2. **整段统计与分段。** 查看帧时间分布、超预算比例、持续低帧率区间和最大尖峰。区分 UPR Summary FPS、逐帧 FPS 算术平均、平均帧时间的倒数、时间戳覆盖内的采样速率。不要把这些口径互换。
3. **检查当前函数列表。** 按实际存在的 marker 选取趋势。缺少旧 marker 不代表成本归零，可能只是改名、移出 scope 或采样不全。用 `get --kind trend --thread 'Main Thread' --function '精确标记名'` 下载。
4. **选有代表性的帧。** 同时选普通超预算帧、尖峰、相邻快慢帧。不要只看最大值。让 API 的 UI 帧号与 CPU 列表数据库 `id` 正确对应。
5. **追踪跨线程原因。** 主线程帧 N 常等待渲染帧 N−1，但必须用同一时间轴核实。分析 `WaitForJobGroupID` 或 `Gfx.WaitForPresentOnGfxThread` 时继续追被等待的工作，不把等待 marker 本身当根因。
6. **读取完整事件元数据。** `shared.frames[].meta` 与 `name` 同等重要，包括零耗时事件；保留版本、兼容版本、readyBeforeJoin、rejection、fallback reason、材质/Renderer 通知和业务调用路径。这是从相关性走到失效机制的关键。
7. **形成证据链。** 业务变更 → 输入/版本失效 → 准备与发布 → 消费端拒绝/等待 → 实际工作 → 下一帧停顿。至少对照相邻恢复帧，并区分已证实触发机制、候选解释和仍未知的资源/属性。

## 波动和 60 FPS 专项

需要根因而非排行榜时，读取 [分析手册](references/analysis-playbook.md)。

- 波动：先保留全段统计，再声明过滤条件，排除大日志与极端长帧的干扰；用 `fluctuation` 检查不同 lag 和条件分组，相关性只作辅助，最终仍需版本/回退元数据及先后顺序证据。
- 60 FPS：使用约 16.67 ms 的预算，说明普通帧还差多少；父子 scope 不重复累加，Main/Render 不直接相加。去掉日志样本后的统计不是“关闭日志”的实验结果。
- CPU scope self 时间仍包含未细分调用、等待和调度暂停；GPU profiling 未开启时不能直接把 Render Pass scope 当成 GPU 时长。
- “SBT/PSO/日志/呈现等待/GC”都是候选类别，必须重新取证。不要把普通 `preservesFallback=1` 属性写误判成兼容性失效，也不要把未经解码的 rejection 数字臆造为枚举含义。

## 交付与复核

- 先给当前主因及证据，再给优化顺序；明确哪些只是目标、哪些经过了修改与复测。不能承诺尚未验证的毫秒收益或 60 FPS 已达成。
- 保存原始文件、范围/过滤规则、统计 JSON、代表帧路径与元数据、数据完整性结果和 manifest。生成便于审阅的中文 HTML 报告；图表优先使用标准绘图库，并检查实际输出。
- 检查数组长度、帧号连续性、事件栈、实际返回的线程根节点。请求帧缺失而 API 返回下一帧时，保留缺失结论，不错配或补零伪造调用树。
- 跨报告比较先核对配置、内容、场景锚点和缓存状态。同一帧号不是场景对齐依据；未对齐时只能给整段样本的描述性对照。
- 针对本仓库，后续性能验证按用户要求保存 Unity 原生 Profiler `.data`，固定二进制/内容/开关/图形线程模式，补录必要 Worker/GPU；不要用自定义计时计数器代替性能证据。

脚本维护后运行 `node --test scripts/test.mjs`；也可用已授权下载的报告离线回放验证。共享此 skill 时不要附带原报告、个人凭据或本机诊断数据。
