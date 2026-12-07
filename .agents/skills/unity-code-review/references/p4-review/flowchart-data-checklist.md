# Flowchart Data 审查清单

审查 `tools/flowchart/data/**/*.json` Baymax 数据文件时加载本清单。

这类文件会生成并驱动运行时 `code/LuaScripts/share/game/ai/flowchart/` 下的 Lua 代码。不要把它当普通配置跳过。

## 基础范围

- 对改动的 `.json` 先做 JSON 语法检查，解析器必须区分大小写；现有文件中 `name` 和 `Name` 可以同时存在，不能用大小写不敏感的解析方式误判。
- 只报告本次 diff 引入、扩大或本应同步修正的问题。历史数据里已有的遗留值不要单独报错，除非本次改动复制或依赖了它。
- `BaymaxProjectMeta.json` 属于项目配置，只检查路径、开关和输出目录是否被改坏；不要套用 chart 节点规则。

## 类型字段

所有 `type` / 非空 `returnType` / 参数类型字段必须使用 Baymax 当前类型名，大小写敏感。chart 的 `returnType: ""` 表示无返回值，不要误报。

常用合法类型：

- `Any`
- `Bool`
- `EntityId`
- `NodeRef`
- `Number`
- `String`
- `Table`
- `Table<Any>`
- `Table<EntityId>`
- `Table<Number>`
- `Table<String>`
- `Void`

重点误写：

- `Boolean` / `boolean` 必须改为 `Bool`
- `Int` / `Float` / `Double` / `Long` 一般应改为 `Number`
- `string` 必须改为 `String`
- `table<T>` 必须改为 `Table<T>`
- `Nil` / `nil` 不应作为新字段类型使用；需要可选值时优先用 `default: null` 或 `default: "nil"`，并结合周边既有写法确认

只有在 diff 和周边文件能证明错误类型会导致编辑器识别、导出或运行时调用失败时，才报 IMPORTANT；否则报 WARN。

## Chart 文件

当 `fileType` 为 `chart` 时，检查以下结构约束：

- 第一个执行节点应是 `id = 0` 的入口节点，`command` 通常为 `start` 或 `start(...)`。
- `nodes[].id` 必须唯一；新增节点不要跳号到与现有节点冲突。
- `nodePosition` 应覆盖所有节点 id；新增节点时不要漏掉对应位置。
- `transitions` 格式必须是 `[目标节点ID, 类型]`，目标节点必须存在。
- transition 类型只使用已有数字类型 `0`、`1`、`2`、`3`。明确语义里 `1` 表示条件成功，`2` 表示默认/顺序，`3` 表示条件失败；`0` 在既有图中用于失败或备选分支，不要新增其他数字或字符串类型。
- `parameters` 数组通常必须保持为空，参数应写在 `command` 字符串里；例外是 `start(...)` 入口节点声明子图入参时，既有图可能在 `parameters` 中列出入参名。
- `class` 中的接口应能在同目录 `interface/*.json` 找到，例如 `interface.FubenSpace` 对应 `tools/flowchart/data/server/interface/FubenSpace.json`。
- `blackboards[].definitionPath` 应能在 `blackboards/*.json` 找到，例如 `blackboards.Monster` 对应 `tools/flowchart/data/server/blackboards/Monster.json`。

## Flowchart 语义

审查命令语义时优先使用 `.claude/skills/baymax-gen/references/usage-patterns.md` 和 `command-reference.md` 中的现有约定。

高优先级检查：

- 监听死亡必须使用 `listenEntityDeathByTag(tag, count)`，不要用 `listenEntityStateChange` 监听死亡。
- `OnEnterArea()` 和 `EnterArea.areaId == X` 必须拆成监听节点和条件节点；监听到条件用 transition type `2`，条件到动作通常用 type `1`。
- 长期监听节点（如 `OnEnterArea()`、`listenEntityDeathByTag`、`listenTaskTarget`）如果需要从开局就生效，应挂在 `start` 或分组注释节点下并行启动，不应串在晚执行的动作链中。
- 条件节点到动作节点不要误用 type `2`；除非 diff 能证明是无条件顺序执行，否则应使用 type `1`。
- `listenEntityDeathByTag` 第二个参数是死亡数量，不是布尔开关。
- 副本任务完成优先使用 `completeSpaceTask`；如果改动改成 `avatarCompleteTask`，需要结合当前 chart 语义验证是否会影响全部玩家任务。
- 表演链路优先使用 `createPerformanceActor` / `setPerformanceActorActive` / `destroyPerformanceActor`；改成未验证命令时需要补查接口定义和运行时实现。

## Lua Interface / Blackboard 文件

当 `fileType` 为 `lua_interface` 时：

- 新增或改名的 `methods[].source` 必须能在 `code/LuaScripts/share/game/ai/impl/**/*.lua` 中找到对应 `FC_xxx` 实现。
- 方法参数数量、默认值、`synctype` 和返回 `type` 应与 Lua 实现语义一致。
- `events[].parameters[].type` 也必须使用合法类型，不要只检查 methods。

当 `fileType` 为 `blackboard` 时：

- `dataMembers[].name.en_US` 不应为空或重复；重复会让同一黑板变量被覆盖。
- `implements` 引用的黑板必须存在，并注意不要形成明显自引用或循环继承。
- 新增黑板字段时检查生成 Lua 是否同步，避免运行时读不到字段定义。

## 生成产物同步

`tools/flowchart/data/server/**/*.json` 改动是否需要同步 `code/LuaScripts/share/game/ai/flowchart/` 生成产物，必须按 `fileType` 判断；不要把 interface-only 修改自动判定为缺少生成产物。

检查映射：

- chart JSON 通常对应 `baymax_chart_<相对路径用__连接>.lua`，chart 逻辑变更通常需要同步生成 Lua。
- blackboard JSON 通常对应 `baymax_blackboard_<Name>.lua`，新增/改名/删除黑板字段通常需要同步生成 Lua。
- 新增或删除 chart / blackboard 时，`baymax_init.lua` 中的 require 列表也要同步。
- lua_interface 仅修改接口描述、参数类型、说明、分类、标签等元数据时，不一定需要生成产物；应重点检查接口定义与 `code/LuaScripts/share/game/ai/impl/**/*.lua` 中 `FC_xxx` 实现是否一致。
- lua_interface 的默认值、方法名/source、参数列表或返回类型变化，如果会影响已生成 chart 调用或默认值表，才需要核对 `baymax_luainterface_method_args_default_value.lua`、`baymax_subchart_args_default_value.lua` 或相关 chart 生成 Lua。

先区分当前审查的是“开发中的 CR/CL 文件范围”还是“已经要求携带运行时生成物的最终交付范围”：

- **开发中的 CR/CL 或 table-review 场景**：manifest 未列出生成 Lua、当前工作区生成 Lua 比 JSON 旧，都不能单独证明最终导出/交付失败，不得据此报 finding。不要把“未看到生成物”写成“运行时一定加载旧图”。
- **已有 chart 的节点或连线修改**：不要求 `baymax_init.lua` 变化；只有新增、删除或改名 chart / blackboard 时才核对初始化加载列表。
- **最终交付场景**：只有在已确认该流程要求生成物与源 JSON 同一交付，且有同一源版本的直接证据证明生成物缺失或过期时，才报告同步问题。有效证据包括：同一 CL 中生成 Lua 已更新但仍缺本次节点/连线、导出/CI 日志明确失败或跳过、或项目交付规则明确要求同单提交而文件确实缺失。
- 证据不足时把“尚未验证最终导出状态”列为审查盲区即可，不输出 `IMPORTANT` / `WARN` / `SUGGESTION`。interface-only 修改也不要仅因没有生成 Lua 就报错。

## 输出建议

报告 flowchart 数据问题时，文件位置优先指向 JSON 行号，并写清：

- 具体字段路径，例如 `methods[3].parameters[1].type`
- 期望值和实际值，例如 `Bool` vs `Boolean`
- 该字段会影响编辑器、导出 Lua 还是运行时行为
