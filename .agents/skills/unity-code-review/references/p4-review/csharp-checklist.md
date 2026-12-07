# C# / Unity 审查清单

审查 `.cs` 文件时要加载的 Unity / C# 专项检查项。

把这份清单当作**定向检查提示**，不是自动报错列表。只有当改动代码、周边上下文与项目规范共同支持某个结论时，才应把它写成审查问题。

## 目录
- [C# / Unity 审查清单](#c--unity-审查清单)
  - [目录](#目录)
  - [命名规范](#命名规范)
  - [MonoBehaviour 生命周期](#monobehaviour-生命周期)
  - [内存与 GC](#内存与-gc)
  - [空值安全](#空值安全)
  - [IGameManager 模式](#igamemanager-模式)
  - [Lua Wrap 与 csharpdoc 同步](#lua-wrap-与-csharpdoc-同步)
  - [常见问题检查清单](#常见问题检查清单)

---

## 命名规范

按项目规范（`/unity-csharp-style` skill）：

- 私有实例字段使用 `m_PascalCase` —— 例如 `m_PlayerName`
- 静态字段使用 `s_PascalCase` —— 例如 `s_Instance`
- `#region` 组织顺序应符合项目标准
- Inspector 暴露的私有字段应使用 `[SerializeField]`，**而不是**直接用 public 字段

---

## MonoBehaviour 生命周期

- `Awake` / `Start` —— 是否考虑了初始化顺序依赖
- `OnEnable` / `OnDisable` —— 事件订阅与取消订阅是否**成对**
- `OnDestroy` —— 是否停止了所有协程，是否移除了所有事件监听
- `Update` / `LateUpdate` —— 是否避免了分配，是否避免了 `Find` / `GetComponent`

---

## 内存与 GC

- 逐帧代码（`Update`、`FixedUpdate`、高频回调）中不要出现 `new` 分配
- 热点路径中的字符串拼接应改为 `StringBuilder` 或缓存字符串
- 逐帧代码中不要使用 LINQ（会带来隐藏分配）
- 如果集合大小可预知，应预先设置 `List<T>` capacity
- 临时集合优先复用、池化，或用 `stackalloc`

---

## 空值安全

- `GetComponent<T>()` 的结果是否在使用前检查
- `as` 转换结果是否判空
- `GameObject.Find()` —— 运行时尽量避免，优先使用序列化引用
- 已销毁的 `UnityEngine.Object` 应使用 `== null` 判断，而不是 `is null` / `ReferenceEquals`
- 调用 `StopCoroutine` 前是否确认 coroutine 引用有效

---

## IGameManager 模式

按项目规范：

- `IGameManager` 生命周期方法必须遵守项目标准初始化顺序
- 单例模式必须匹配项目标准实现，不要自行发明新模式
- Manager 之间的依赖需要检查初始化顺序，避免在对方尚未 ready 时访问
- 运行时代码里出现 Editor-only 逻辑时，必须使用 `#if UNITY_EDITOR` 做保护

---

## Lua Wrap 与 csharpdoc 同步

必须执行 下述 C# Lua Wrap / csharpdoc 配套检查：确认 Lua 可调用 C# 接口新增、删除、重命名或签名变化后，本单缺少对应 `client/Assets/Scripts/Game/Lua/Source/Generate/*Wrap.cs`，或文件虽在本单却未同步接口变更，必须明确报 `IMPORTANT`，列出接口、源文件位置、生成文件路径和本单清单/diff 依据。不得以本地已生成、其他 CL 包含、当前无 Lua 调用或计划后补为由忽略；仅方法体/私有实现变化或未导出接口不适用。

`code/csharpdoc/*Wrap.lua` 是 C# 暴露给 Lua 的接口说明生成物，只用于接口查阅和工具提示，不参与运行时逻辑。审查时只检查它是否随 Lua 可调用 C# API 同步提交，不要把它当成业务代码审查，也不要尝试生成或修改它。

需要检查的情况：
- 改动类型已在 `client/Assets/Scripts/Game/Lua/CustomSettingGameType.cs` 注册给 Lua。
- 改动了已有 `code/csharpdoc/*Wrap.lua` 对应类型的 `public` 方法、属性、参数签名或返回值。
- CL 改动了 `client/Assets/Scripts/Game/Lua/Source/Generate/*Wrap.cs`。
- Lua 代码新增或修改了对该 C# 类型的方法/属性调用。

检查方法：
- 按 C# 类型全名推导文件名：命名空间和类型名用 `_` 连接并追加 `Wrap.lua`。例如 `Game.Movement.GamePlayerMoveManager` 对应 `code/csharpdoc/Game_Movement_GamePlayerMoveManagerWrap.lua`。
- 核对 CL 文件列表是否包含对应 `code/csharpdoc/*Wrap.lua`。
- 如果只是私有实现变化、未改变 Lua 可见 API，且没有 Lua 调用侧变化，不要求 csharpdoc 同步。

上报等级：
- `IMPORTANT`：CL 已包含对应 `*Wrap.cs` 生成文件，或 Lua 调用侧已经使用新/变更接口，但漏了对应 `code/csharpdoc/*Wrap.lua`。
- `IMPORTANT`：已确认 Lua 可调用 public API 发生变化，但本单缺少对应 `code/csharpdoc/*Wrap.lua` 或内容未同步，必须明确报错。
- `WARN`：尚不能确认 Lua 导出关系或生成文件是否需要变化，明确证据缺口；已确认漏提交不能降级为提醒。
- 不要报 `CRITICAL`；csharpdoc 缺失通常是提交完整性问题，不是运行时正确性问题。

---

## 常见问题检查清单

用这份清单来驱动检查。某一项被勾到，**不等于**它自动构成可上报的问题。

- [ ] `GetComponent<T>()` 使用前没有 null 检查
- [ ] 运行时调用 `GameObject.Find()`（应优先用引用）
- [ ] `as` 转换后没有判空
- [ ] `OnDestroy` 中没有停止协程
- [ ] `OnDisable` / `OnDestroy` 中没有取消事件订阅
- [ ] Inspector 字段缺少 `[SerializeField]`
- [ ] 使用了 public 字段，而本应使用 `[SerializeField] private`
- [ ] 运行时程序集中的 Editor-only 代码缺少 `#if UNITY_EDITOR`
- [ ] `Update` / `FixedUpdate` 中有分配（字符串拼接、LINQ、`new`）
- [ ] 使用 `async void` 而不是 `async Task`（容易吞异常）
- [ ] `IGameManager` 生命周期实现不符合项目模式
- [ ] 单例模式偏离项目标准实现
- [ ] Lua 可调用 C# API 变化但缺少对应 `code/csharpdoc/*Wrap.lua`
- [ ] 私有字段未使用 `m_PascalCase`
- [ ] 静态字段未使用 `s_PascalCase`

### C# 审查误报抑制

- 命名、`#region` 顺序、字段可见性默认属于 **SUGGESTION**，除非它们已经导致误用、序列化问题或生命周期错误
- 对 `GetComponent<T>()`、`as` cast、协程清理等问题，优先确认该路径是否**真实可达**，而不是只因没有显式判空就直接报错
- 性能问题优先在 `Update` / `LateUpdate` / `FixedUpdate` / 高频回调中上报；普通初始化路径中的小开销默认不优先
