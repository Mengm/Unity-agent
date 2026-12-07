# Lua 审查清单

审查 `.lua` 文件时要加载的 Lua 专项检查项。

把这份清单当作**聚焦检查的工具**。不要把命中 checklist 的项直接写成问题；只有当改动代码、周边上下文和项目规则共同支持这个结论时，才应上报。

## 审查范围排除（路径白名单）

以下路径下的 `.lua` 文件**不划入 p4-review 审查范围**，应在第 2 步过滤可审查文件时直接跳过，不读取、不审查、不上报问题：

- `server/qa/**` —— QA 工具 / 测试辅助脚本，不属于线上业务逻辑，跳过审查

判定规则：
- 路径匹配采用前缀匹配，Windows 反斜杠（`server\qa\...`）与正斜杠（`server/qa/...`）等价
- CL 中若全部文件都落在排除路径下，直接报告 `No reviewable code files found after path exclusion` 并结束
- 排除路径下的文件即使有改动，也不在「已审查文件」表中列出问题，可选地在摘要里注明「已跳过 N 个排除路径文件」

## 目录
- [Lua 审查清单](#lua-审查清单)
  - [目录](#目录)
  - [命名规范](#命名规范)
  - [文件头](#文件头)
  - [Nil 安全](#nil-安全)
  - [模块系统](#模块系统)
  - [单机模式（双端化）](#单机模式双端化)
    - [❌ 用 `bd.component` 区分 C/S 侧](#-用-bdcomponent-区分-cs-侧)
    - [❌ 用 `bd.timeInSec()` 取时间戳](#-用-bdtimeinsec-取时间戳)
    - [❌ share 代码里使用 `self.owner` / `bd.component`](#-share-代码里使用-selfowner--bdcomponent)
    - [⚠️ `getAllComponent()` 取组件时不需要带 S/C 后缀（防误报）](#️-getallcomponent-取组件时不需要带-sc-后缀防误报)
    - [❌ 通过 `bd.component` 跨组件访问](#-通过-bdcomponent-跨组件访问)
    - [物品 / 资源发放必须走 RPC](#物品--资源发放必须走-rpc)
  - [组件生命周期](#组件生命周期)
    - [新增 ActorComponent 的 5 步完整性检查](#新增-actorcomponent-的-5-步完整性检查)
  - [RPC / DEF 模式](#rpc--def-模式)
    - [⚠️ Exposed RPC 自动注入参数（防误报）](#️-exposed-rpc-自动注入参数防误报)
    - [❌ 向 DEF 属性 / RPC 参数写入不可 msgpack 序列化的值](#-向-def-属性--rpc-参数写入不可-msgpack-序列化的值)
  - [资源与生命周期](#资源与生命周期)
    - [❌ 裸用全局 `bd.addTimer` 闭包承载实体生命周期业务](#-裸用全局-bdaddtimer-闭包承载实体生命周期业务)
  - [Share 代码限制](#share-代码限制)
  - [全局污染](#全局污染)
  - [数值陷阱](#数值陷阱)
  - [Gamelog 模块](#gamelog-模块)
  - [UI / MVVM 模式](#ui--mvvm-模式)
  - [多语言字符串](#多语言字符串)
  - [性能红线](#性能红线)
  - [安全（客户端 / 服务端权威）](#安全客户端--服务端权威)
  - [常见问题检查清单](#常见问题检查清单)
    - [防误报：以下写法是正确的，不要标记为问题](#防误报以下写法是正确的不要标记为问题)

---

## 命名规范

按 `openspec/project-index.md` §1：

- 类名使用 **PascalCase** —— 例如 `AvatarStatsComponentS`
- 客户端组件使用 **`XxxComponentC`** 后缀
- 服务端组件使用 **`XxxComponentS`** 后缀
- 函数名使用 **camelCase** —— 例如 `updateStatsTarget`
- 私有方法使用 **camelCase + `Internal`** 后缀 —— 例如 `updateStatsTargetInternal`
- 变量名使用 **camelCase** —— 例如 `statsContext`
- 常量名使用 **UPPER_SNAKE_CASE** —— 例如 `PROC_STATS_NUM_PER_FRAME`
- 全局命名空间只允许 `bd.*` / `ds.*`

---

## 文件头

新增 `.lua` 文件**必须**包含标准文件头：

```lua
-- *************************************************************************
-- * class          : ClassName
-- * introduction   : 简要说明
-- *************************************************************************
```

检查点：CL 新增的 `.lua` 文件是否缺少该文件头。

---

## Nil 安全

- 链式访问 `a.b.c` 时，中间表是否做了 nil 检查
- `remove` 或迭代后再次访问 table，是否可能拿到陈旧引用
- 函数返回值在使用前是否检查 nil
- `pairs` / `ipairs` 遍历的 table 是否可能为 nil

---

## 模块系统

- 导入必须使用 `jn_require_ex`，**不要**使用原生 `require`
- 模块级状态是否正确初始化
- 是否避免了循环依赖（A require B，B 又 require A）
- 自动生成文件（`ui_*_model_v2.lua`）默认视为高风险修改：先区分是人工手改，还是由 XML / prefab / 工具链再生成导致的变更
- 框架 / 工具库代码（`client/framework/`、`share/common/`、`client/utils/`）属于高风险区域；不要默认判错，应结合 `framework-utils` 规则重点检查事件、Timer、Functor、NoGC、time_utils 等约束

---

## 单机模式（双端化）

**高优先级。** 单机模式下，S+C 组件会同时运行在客户端进程中。错误写法会静默破坏这一模式。

### ❌ 用 `bd.component` 区分 C/S 侧

```lua
-- 错误：双端化后这种写法不可靠
if bd.component == "client" then ... end

-- 正确：使用 AllComponent 模式
local allComp = self:getAllComponent()
if allComp.isActorComponentClient then ... end
```

### ❌ 用 `bd.timeInSec()` 取时间戳

```lua
-- 错误：单机模式下不会使用服务端时钟
local now = bd.timeInSec()

-- 正确
local now = timeUtils.gameTime()
```

### ❌ share 代码里使用 `self.owner` / `bd.component`

```lua
-- 错误：双端化后 owner 语义发生变化
local avatar = self.owner
local comp = bd.component

-- 正确：使用 AllComponent 模式
local allComp = self:getAllComponent()
local avatar = allComp.actorOwner
```

### ⚠️ `getAllComponent()` 取组件时不需要带 S/C 后缀（防误报）

`getAllComponent()` 返回的组件表会根据运行环境**自动路由**到正确的 S 或 C 版本。因此通过 `getAllComponent()` 访问组件时，**使用不带后缀的组件名**才是正确写法：

```lua
-- ✅ 正确：getAllComponent() 自动决定取 S 还是 C 版本
local delay = self:getAllComponent().PropComponentNew:getPropWithNoTags("poiseStunLastTime", 1000)
local hp = self:getAllComponent().AttrComponent:getAttr("hp")

-- ❌ 错误：不应在 getAllComponent() 上强制指定 S/C 后缀
local delay = self:getAllComponent().PropComponentNewS:getPropWithNoTags("poiseStunLastTime", 1000)
```

**审查规则：**
- `getAllComponent().XxxComponent` —— 不带后缀 ✅
- `getAllComponent().XxxComponentS` 或 `getAllComponent().XxxComponentC` —— **不要**标记为修复建议；相反，如果代码里出现带后缀写法，应视为可疑
- 只有直接通过 `self.owner` 或 `bd.component` 访问组件时，才涉及区分 S/C（但 share 代码中本就不应这样做）

### ❌ 通过 `bd.component` 跨组件访问

```lua
-- 正确：跨组件调用应使用 safeCallComp
self:safeCallComp("XxxComponentS", "methodName", arg1, arg2)
```

### 物品 / 资源发放必须走 RPC

物品掉落、资源奖励**必须**通过异步 RPC 发放；绝不能在客户端本地直接发奖（反作弊要求）。

---

## 组件生命周期

- 在 `onEntityPrepared` 触发前，组件**不应**访问其他组件
- `onRemove` / `onDispose` 必须释放持有引用、取消定时器、取消事件订阅
- 动态添加组件应在 `initActorComponent` 中使用 `addActorComponentEx("XxxComponent", ...)`

只有当**本次改动路径**确实引入了越界访问、泄漏或遗漏清理时，才应上报生命周期问题。不要仅凭局部 diff 就假设一定缺少清理路径；应先检查附近生命周期方法。

### 新增 ActorComponent 的 5 步完整性检查

| 步骤 | 文件 | 要求 |
|------|------|------|
| ① .def | `share/defs/components/XxxComponent.def` | 创建 Metadata / LuaClass / Properties / RPC |
| ② 全局注册 | `share/defs/components/components.xml` | 增加 `<XxxComponent/>`（按字母序） |
| ③ 实体注册 | `share/defs/Avatar.def` 等 | 加入 `<AvailableComponents>` |
| ④ Lua 实现 | `share/game/actor_components/XxxComponentS.lua` + `C.lua` | S / C 两侧类都实现 |
| ⑤ 动态加载 | `server/server/entities/Avatar.lua` 等 `initActorComponent` | 增加 `addActorComponentEx` 调用 |

如果 CL 新增了组件，并且你能验证这 5 步里有某一步**确实缺失**且会导致功能无法正常工作，就报 **IMPORTANT**。如果 CL 范围不清晰，或注册可能在别处完成，应降为 WARN，并写明还需要补充验证什么。

---

## RPC / DEF 模式

- RPC 方法**必须**在 `.def` 中声明（`<ServerMethods>` 或 `<ClientMethods>`）
- `<ServerMethods>` 表示客户端调服务端；`<ClientMethods>` 表示服务端调客户端
- 可选参数在 `.def` 中使用 `<Option>`
- 复杂数据类型在 `.def` 中使用 `ctable`
- `.def` XML 必须严格符合格式，底层引擎会直接解析，不允许拼写错误
- 异步回调中要注意：闭包不要捕获陈旧实体引用

### ⚠️ Exposed RPC 自动注入参数（防误报）

当 `.def` 中某个 RPC 方法带有 `<Exposed/>` 属性时，引擎会**自动在服务端注入 exposed 参数作为第一个参数**。因此：

```lua
-- 客户端调用 Exposed RPC（正确写法）：
-- .def 声明: <requestSortSingleInv> <Exposed/> <Arg> INT32 </Arg> </requestSortSingleInv>
-- 客户端只传业务参数，exposed 参数由引擎自动注入
bd.player:callAsync().requestSortSingleInv(invId)   -- ✅ 正确
bd.player:callAsync():requestSortSingleInv(invId)   -- ❌ 冒号调用会把 callAsync 返回值作为 self 传入，导致参数错位
```

**审查规则：**
- `callAsync()` 后调用 RPC 方法时，应使用**点号 (.)**，而不是冒号 (:)
- **不要**因为 def 里看起来多了一个参数（例如 Exposed）就判断客户端漏传参数 —— Exposed 参数由引擎自动注入，客户端代码里看不到
- 先检查 `.def` 里是否有 `<Exposed/>`，再判断参数数量是否匹配

### ❌ 向 DEF 属性 / RPC 参数写入不可 msgpack 序列化的值

DEF 属性（含 `ctable` / `carray` / `cmap` 裸容器值）与 RPC `Arg` / `Return` 在跨进程迁移、属性同步、RPC 传输时被引擎 msgpack 打包**整棵值树**。`function`（闭包/回调）、`userdata`、`coroutine`、实体/组件对象引用、循环引用表写入时静默通过，跨 Game 迁移时才报 `pack ctable value [function] failed` → `msgpack prop xxx failed`，玩家被踢回登录（CR 2084852 / JNPM #858425）。

```lua
-- ❌ 把携带回调的整个操作项存入 DEF 属性（回调藏在对象字段里）
local item = { request = request, callback = function(ret) ... end }
self.dbOperationCache[opId] = item

-- ✅ DEF 属性只存纯数据（nil/boolean/number/string 及其普通表）；回调放组件运行态侧表
local item = { request = request }
self._operationCallbacks[item] = callback
self.dbOperationCache[opId] = item
```

**审查规则：**
- 追踪本次 diff 中 DEF 属性 / 裸容器 / RPC 参数写入点被写对象的完整构造链，确认不含回调闭包、实体或组件引用、userdata、循环引用
- "把外部传入的整个请求 / 操作对象缓存进 DEF 属性"是高风险间接形态，不要只看直接赋值
- 实体引用应只存 id；来源不可控的数据写入前用 `xpcall(bd.entity_def.msgPackType, ...)` 预检
- 详见 `docs/openspec/pitfalls/rpc-def.md` 与 AGENTS.md「`.def` 属性值必须 msgpack 可序列化」

---

## 资源与生命周期

- Panel 事件是否在 `onPanelClose` 中正确清理
- 定时器是否在清理路径中取消（`clearTimer`、`removeTimer`）
- RPC 回调是否因为闭包导致持有已销毁实体
- 组件的 `onRemove` / `onDispose` 是否释放所有引用
- 协程 / 异步操作在 owner 销毁时是否取消

### ❌ 裸用全局 `bd.addTimer` 闭包承载实体生命周期业务

服务端与 share 代码中，归属实体 / 组件 / Space 的业务 Timer 优先走实体绑定接口：`self:addGameTimer(delayMs, intervalMs, "methodName", {args...})`，需要随 Space 暂停的玩法时间用 `self:addSpacePausableGameTimer(...)`，并用 `self:cancelGameTimer(timerId)` 取消。

确需用 `bd.addTimer` 闭包时，回调第一行必须做宿主自检：

```lua
local owner, ownerId = handle.owner, handle.owner.id
handle.timerId = bd.addTimer(delayMs, intervalMs, function()
    -- 宿主已销毁或已迁出本进程：自取消，不再访问失效实体
    if bd.entities[ownerId] ~= owner or owner.isInDestroying or owner.isDestroyed then
        bd.cancelTimer(handle.timerId)
        handle.timerId = nil
        return
    end
    _execute(handle)
end)
```

`bd.addTimer` / `bd.cancelTimer` 是进程全局时间轮 + 闭包回调：

- 不登记到 `owner.timerCache`，`cancelAllGameTimer()` 的销毁兜底覆盖不到
- 跨 Game 迁出时不随实体走，而迁出只广播 `onTeleportOutDiffGame`、不走 `finalize`，漏取消的 Timer 会在旧进程里一直触发到重启
- `destroy()` 到 `onPrepareDestroy` 之间是异步窗口，`finalize` 前回调照常触发
- 不随 Space `PAUSED` 暂停

命中后继续核对：
- 回调是否先按 `owner.id` 反查 `bd.entities[ownerId] == owner` 并检查 `isInDestroying` / `isDestroyed`，失效时是否自取消并返回
- 注册与取消是否成对；`finalize()` 等清理入口是否取消所有已注册 Timer
- 是否在迁出时清理业务状态却拿不到 `onTeleportCancel` 重建（非 Avatar 实体的 `IEntityCommon:onTeleportCancel` 默认为空）
- 需要随 Space 暂停的 Timer 是否误用了 `bd.addTimer`

不要标记：与实体无关的进程级任务（Manager、调试台、上报节流、纯客户端 UI 面板内部计时）使用 `bd.addTimer` 且成对取消。

关联：`AGENTS.md`「Timer 生命周期规则（REQUIRED）」、`docs/openspec/pitfalls/component.md`、`docs/openspec/changes/add-space-pausable-timers/design.md`。

---

## Share 代码限制

`share/` 下的文件**不允许**导入 client-only 或 server-only 模块：
- `share/` → 可以导入 `share/`、`common.*`、`game.*`
- `share/` → **不能**导入 `client/`、`logic.*`、`guis.*` 或任何 server-specific 路径

---

## 全局污染

- 不应有意外的全局变量赋值（例如漏写 `local`）
- 模块函数应通过 `local function` 或 `M.func` 正确定义作用域
- 调试用 / 临时全局变量在提交前应移除

---

## 数值陷阱

- `math.cos` / `math.sin` —— 参数必须是弧度（需要用 `math.rad(angle)`）
- 概率值应处于 0.0–1.0 区间，必要时使用 `math.min(val, 1.0)` 截断
- 需要防御除零
- 在 table key、位运算等场景中，要注意整数与浮点的差异

---

## `.def` 同步流程

- 当 CL 新增或修改 `.def` 时，除检查 `.def` 声明、Lua 实现、注册点是否一致外，还要确认是否满足仓库要求的 `def_code_sync` 流程
- 若变更范围显示 `.def` 已修改但未见同步产物或注解更新，应补充核对是否执行：
  - `uv run python tools/def_code_sync/main.py annotate <DefName> --mode inject`
  - `uv run python tools/def_code_sync/main.py check --filter <DefName>`
- 只有在本次 CL 理应完成该流程、且能从 diff / 周边文件证明遗漏会导致代码与 `.def` 语义脱节时，才将其上报为正确性问题

---

## Gamelog 模块

新增日志模块在使用前，**必须**先注册到 `share/common/gamelog_module.lua` 的 `MODULE_DEF` 表中：

```lua
-- 错误：未注册模块，日志系统不会识别
self:minfo().MY_NEW_MODULE(...)

-- 正确：先在 MODULE_DEF 中注册，再使用
self:minfo().MY_NEW_MODULE(...)
```

检查点：如果 CL 引入了新的 `minfo().XXX` 或 `merror().XXX` 调用，需确认该模块已注册。

---

## UI / MVVM 模式

按项目规范：
- `ui_*_model_v2.lua` —— 自动生成文件，默认不应手改；但 review 时先区分是人工编辑，还是由 XML / prefab / 工具链再生成导致的变更
- `ui_*_ctrl.lua` —— 手写逻辑文件
- 数据绑定写法：`self.panelInfo.title.Value = localizedText`（`localizedText` 为通过项目既有接口从全局字符串配置表取得的文案）
- 列表操作顺序：`list:clear()` → `list:add()` → 设置属性 → `list:update()`
- View 是**只读**的 —— 只有 Model 才能修改 ViewModel
- View 到 Model 的通信使用 `SendUIMessage`
- 事件处理注册必须有对应清理

---

## 多语言字符串

**Lua 中面向玩家的文案禁止使用明文字符串定义，必须走全局字符串配置表。确认违规后必须报告 `IMPORTANT`。** 这是多语言适配要求，不是代码风格建议；不能因为默认语言下显示正常而降级。

检查方式：

- 检查本次 diff 新增或修改的 UI 文本、提示、名称、描述、单位、格式化模板及默认/兜底文案，覆盖直接赋值、常量或表字段定义、字符串拼接和 `string.format` 等方式；中文、英文及其他语言一视同仁。
- 反例：`string.format("[ %d件 ]", index)`。应将完整模板 `"[ %d件 ]"` 配置到全局字符串配置表，通过项目既有取文案接口读取后再传入 `index` 格式化；不能只提取“件”字，仍在 Lua 中拼接固定语序。
- 把明文移到 Lua 常量、局部变量、辅助函数或兜底分支，仍不满足本规则。完整文案/模板必须来自全局字符串配置表，动态值通过模板参数传入。
- 结合完整文件和调用链确认字符串最终用于玩家展示。模块路径、资源标识、协议字段、内部 key、纯开发日志、注释等非展示字符串不按本规则报错；日志或错误字符串若最终展示给玩家，仍须检查。仅命中中文或字符串字面量不能直接下结论；展示用途不明确时最多报 `WARN` 并说明缺失证据。
- 修复建议要求复用或新增全局字符串配置项，并核对模板占位符与参数数量、类型、顺序一致。具体配置 key 和取文案 API 必须以项目现有实现为准，不编造接口或配置 ID；review 只提出整改建议，不修改配置表或执行导表。

Finding 必须定位本次改动的字符串定义或使用处，并说明展示入口及绕过多语言配置的问题。

报告示例：`IMPORTANT：Lua 中硬编码了面向玩家的格式化文案 string.format("[ %d件 ]", index)，无法随语言切换。请将完整模板登记到全局字符串配置表，通过项目既有取文案接口读取后再格式化。`

---

## 性能红线

按 `openspec/project-index.md` §10：

- **逐帧切片处理**：大批量数据处理必须用 `PROC_*_PER_FRAME` 拆帧
- **禁止高频 RPC**：应做批处理或延迟，绝不能逐帧发 RPC
- **临时 table 创建**：热点循环里避免直接写 `{}`，优先用对象池
- **UI 更新**：使用 dirty flag 模式，不要每帧刷新
- **热点循环中的字符串拼接**：使用 `table.concat`
- 当数组是稀疏 / 非连续时，不要错用 `ipairs`

---

## 安全（客户端 / 服务端权威）

- 客户端是**不可信**的 —— 所有权威决策必须在服务端完成
- 网络输入在使用前必须校验
- 禁止对外部提供的内容使用 `loadstring` / `dofile`
- 运行时配置数据（`data/`）视为**只读**，不要写回
- 玩家触发的行为必须有服务端限流或校验

---

## 常见问题检查清单

用这份清单来引导检查。某一项命中后，仍然需要证据，才能把它写成审查结论。

- [ ] table 链式访问前缺少 nil 检查
- [ ] 模块导入使用了 `require` 而不是 `jn_require_ex`
- [ ] 使用 `bd.component == "client"`，而不是 `allComp.isActorComponentClient`
- [ ] 使用 `bd.timeInSec()`，而不是 `timeUtils.gameTime()`
- [ ] 在 share 代码中使用 `self.owner`，而不是 `self:getAllComponent().actorOwner`
- [ ] 在 `onEntityPrepared` 前访问组件
- [ ] 新 ActorComponent 缺少 5 步注册中的一个或多个步骤
- [ ] 新日志模块未在 `gamelog_module.lua` 中注册
- [ ] 改动了 `client/framework/`、`share/common/` 或 `client/utils/`，但没有按 `framework-utils` 规范补查事件、Timer、Functor、NoGC、time_utils 约束
- [ ] `onPanelClose` 中没有清理 Panel 事件
- [ ] 清理 / dispose 路径中没有清 timer
- [ ] 实体 / 组件业务 Timer 裸用全局 `bd.addTimer` 闭包：回调没有宿主自检（`bd.entities[ownerId] == owner` 且未销毁，否则自取消），或注册与取消不成对；需要随 Space 暂停的 Timer 没用 `addGameTimer` / `addSpacePausableGameTimer`
- [ ] share 代码导入了 client-only 或 server-only 模块
- [ ] 物品 / 资源由客户端直接发放，而不是通过 RPC（反作弊违规）
- [ ] 命名不符合规范（组件后缀、camelCase、UPPER_SNAKE）
- [ ] 意外引入全局变量（漏写 `local`）
- [ ] `math.cos` / `math.sin` 用了角度值而不是弧度
- [ ] 概率参数没有限制在 0.0–1.0
- [ ] 异步 RPC 回调的闭包捕获了可变 upvalue
- [ ] 热点循环里做字符串拼接（应使用 `table.concat`）
- [ ] 高频路径里 RPC 没有做批处理
- [ ] 热点循环里创建临时 table `{}` 而没有池化
- [ ] 运行时写入了配置数据 `data/`
- [ ] 面向玩家的文案、格式化模板或默认/兜底文案在 Lua 中硬编码，未走全局字符串配置表（确认后报 `IMPORTANT`）
- [ ] `callAsync()` 后用冒号 `:` 调 RPC，而不是点号 `.`

### 防误报：以下写法是正确的，不要标记为问题

- **`getAllComponent().XxxComponent`（不带 S/C 后缀）** —— `getAllComponent()` 会自动路由，不需要也不应该带后缀
- **Exposed RPC 客户端调用参数数量少于 def 声明** —— `.def` 中的 `<Exposed/>` 参数由引擎自动注入，客户端代码里本来就不传
