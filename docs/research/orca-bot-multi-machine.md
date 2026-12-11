# Orca 四小队跨机器部署与换机方案

2026-12-08 · 研究方案 · Orca 1.4.297 · Unity-agent / orca-cli

本页记录跨机部署试验。当前本机安装使用 [Orca 安装入口](../../README.md#orca-group)，下文的计划、创建卡片和恢复命令属于试验记录。

## 先选使用方式

**如果笔记本只是用来指挥公司电脑上的角色 Bot，优先配对原主机。** 如果需要关掉原机继续工作，在新机器按角色清单重建，再迁移经过筛选的知识。安装 Orca 并登录相同账号，不能作为恢复 Bot 的步骤。

| 目的 | 做法 | Bot 与记忆在哪里 | 原机离线后 |
| --- | --- | --- | --- |
| 远程使用同一批 Bot | B 配对 A，在 B 访问 A 上的 Bot | 始终在 A，沿用同一身份和历史 | A 上的 Bot 不可执行 |
| 两台机器独立工作 | A、B 分别按同一版本的角色定义部署 | 各自拥有本地 ID、历史和运行配置，可选共享知识 | B 可独立执行已配置的任务 |
| 永久换机 | B 完成独立部署和验收，暂停 A 的触发器，再切换到 B | B 使用本地身份，按需导入已核准的知识 | 验收后可停用 A，旧历史单独保留 |

目标是让四个 Skill、四组成员关系和八个角色可以重复部署。首版不承诺恢复同一 Bot ID、聊天历史、未完成的 Item、运行中的 Worker 或已授予的权限。

### 默认部署与 Full Access

执行机使用 `workerPlacement=execution-host`。阶段咨询会将 task.md 的正文发送到角色 Bot 主机，结果复核发送主聊天挑选的证据。文件本身、Run 和 Worker 留在执行机。向远端咨询前须核对材料的共享范围。使用本地 Orca 的权限配置，换机后应在新会话中核实初始权限及 worker_done。配置清单声明的目标不会改写 Orca 自身设置。已有派工按原路续办，禁止在另一台机器重新派同一任务。

### 兼容路径的双向配对验证

仅在 plan 时显式加入 `--worker-placement bot-direct` 才为新任务选择以下路径。1.4.297 对来自远端聊天的 Worker 强制使用 ask。要求 Full Access 时保留默认路径。

这次由 4080-baiyuan 访问 3070-T3 上的方案架构师 Bot，再由该 Bot 从自己的 Orca Run 向 4080-baiyuan 派发 Codex Worker。两台机器都叫作 T3-FullStack 的项目分别位于 `F:\T3-FullStack` 和 `C:\ForkFolder\Unity-agent\T3-FullStack`。本次使用后者。换机后重新发现主机、项目与工作区，不能凭项目名判断执行位置。

1. 发起端用 bot list 确认 Bot 归属，再用 orchestration send --on 指向 Bot 主机。
2. Bot 主机用 host list 检查反向配对。用 status 和 worktree show 指定执行端环境，核对主机、工作区 ID 及绝对路径。只能单向访问时，不能据此认定反向派工可用。
3. Bot 在自己的 Run 里用 worker-start --on 指向执行端，任务说明在 Bot 端读取或直接传入。检查 Worker 实际 cwd、三仓目标和回执。跨机试点采集的结果见[验证记录](orca-bot-dispatch-controls.md)。

## 一、产品边界

- [Bot 安全说明](https://orca.dev/docs/bots/security)说明 Bot 的身份说明、记忆与能力文件保存在所属机器的目录中，聊天历史由该机器上的 Orca 另行存储。复制角色文件无法恢复完整会话。
- [Bot 使用说明](https://orca.dev/docs/bots)和[远程服务器](https://orca.dev/docs/remote-servers)支持跨机器配对和群组协作。跨机 Group 的宿主至少要有一个本地成员，成员名须互异。仅访问 A 的 Bot 时，优先沿用 A 上的 Group，先确认发帖端限制。
- [Bot 导入说明](https://orca.dev/docs/bots/import)针对从其他应用导入。本机 CLI 的 `bot import` 也以其他应用为来源，未验证 Orca 到 Orca 的完整迁移。不要复制运行中的内部数据库或覆盖现有 Bot 目录。
- 本机 `orca bot create --offer` 需要从 Bot 聊天发起，并由所有者接受。空白机器先从桌面创建首个 Bot。当前未确认可批量写入 Group 成员的公开 CLI，首版输出人工核对清单。后续版本先探测能力，再决定是否自动执行。

## 二、定义与数据放在哪里

沿用[混合协作方案](orca-bot-orchestration.md)与[角色分组清单](orca-bot-groups.json)。同一角色在一台目标机器只绑定一个 Bot，跨组引用该绑定。四队不再分别维护同一人的配置。

| 内容 | 权威来源与处理方式 |
| --- | --- |
| 角色职责与能力 | 复用仓库中的 `.agents/agents/`，评审角色取自其 antigravity 子目录。将职责渲染为 Bot 可读的说明草稿，保留原 Bot 的个性化内容，差异经确认后合并 |
| Skill 与流程 | 从 `.agents/skills/` 安装四队入口、共享调度器和依赖，逐个核实实际后端能否发现。编排与审批继续由现有流程控制 |
| 组与角色关系 | 研究期使用上述 JSON。实施时将其迁到版本化的部署清单，文档引用同一份清单，避免维护两份名单 |
| 主机绑定 | 仓库外的本机配置记录主机标识、角色到 Bot ID、工作区、实际后端、上次应用的定义版本。A 的 ID 不可直接用于 B 的本地角色 |
| 个人记忆与对话 | 默认留在来源主机。仅同步经审核的知识摘要，原始 MEMORY.md、SOUL.md 中的私人内容和会话不进入共享仓库 |
| 账号与运行状态 | 在目标机重新验证 Agent 登录、MCP、连接器、Git、P4 和权限。凭据、审批记录、会话 ID、锁和自动化运行记录不下发 |

### 已有角色如何复用

| 角色键 | A 上已有 Bot | 当前后端 |
| --- | --- | --- |
| unity_architect | 方案架构师 | Antigravity |
| unity_developer | Unity开发工程师 | Codex |
| unity_crash_engineer | 崩溃分析工程师 | Antigravity |
| unity-reviewer | CodeReview工程师 | Antigravity |

渲染调查员、性能分析工程师、测试工程师和版本管理工程师均已在 3070-T3 绑定。清单里的 reuse 和 planned 描述初次盘点结果，目标机必须重新发现。不得按数量推断需要新建几个 Bot。既有 Bot 保留后端选择，缺少可用后端时列出缺口。

## 三、部署流程

仓库提供 `scripts/setup_orca.py`。plan 盘点可达角色和固定目录并写入计划，apply 重新核对后写入本机 orca-bots.json 和带版本的角色草稿，verify 复查现场。正式评审必须有唯一的 CodeReview工程师 Bot。Group 成员、原生权限和草稿合并仍需单独核验。以下为跨机示例，同机可省略 --target 与 --worker-host。

```powershell
python -B scripts/setup_orca.py plan --target 3070-T3 --worker-host 4080-baiyuan --workspace T3-FullStack --plan "<本机已核对的计划文件>"
python -B scripts/setup_orca.py apply --plan "<本机已核对的计划文件>"
python -B scripts/setup_orca.py verify
```

缺员时可运行 `python -B scripts/setup_orca.py offer`，请求已绑定的方案架构师在所属主机为缺失角色出具创建卡片。同一批次重复执行复用请求。送达并不保证卡片已生成。由所有者在 Orca 核对并接受，随后重新 plan、apply、verify。原生 Group 按清单逐个检查，脚本不会宣称已写入原生群组。

1. **盘点。** 记录目标主机、仓库版本和 CLI 能力。用 `orca bot list --environment local --json` 读取可达 Bot，区分本机与配对机器。主机归属不明或列表不完整时，停止创建建议，避免将远程或暂时不可达的 Bot 误判为缺失。
2. **匹配。** 优先核对本机已绑定的 ID 和所属主机。首次只按唯一同名列出候选，人工核对职责后绑定。重名、ID 失效、暂停、职责冲突均列入待处理项，不自动覆盖、唤醒或创建替代品。
3. **预览。** 输出复用、建议创建、定义差异、待配置 Group、缺失能力与阻塞原因。对已绑定角色比较上次部署版本、本机现状和新模板。双方都改了同一段时保留原文，等待合并。
4. **应用。** 复查主机身份、清单摘要和现状。只执行已确认且公开接口支持的动作。人工创建后重新发现并绑定。缺少公开接口时给出桌面操作清单，未核验项保持待处理。重复运行不得新增同名 Bot 或重复加入 Group。
5. **验收。** 区分本地部署和远程访问。两种模式均核对角色、成员、后端和权限，写入前另行验证固定三仓和审批。输出逐项通过、阻塞、未验证的本机报告。

### 全新机器部署八个 Codex Bot

在 Unity-agent 检出根目录执行。下面的命令将候选计划单独保存，执行到 probe 都不会覆盖当前 orca-bots.json。原生 Group 成员、角色说明合并和权限仍需独立核验。

1. 先确认本机 Orca 已登记 T3-FullStack，三处目录指向本机真实检出。用本机 Codex 做一次纯文本回报测试，确认模型可用。
2. 如果本机没有任何 Bot，在本机 Orca 的 Bots 区选择 + → New bot → Start from scratch，创建 **方案架构师**，后端选 **Codex**。阶段咨询只回复，不派工、不代替用户批准。Orca 1.4.297 只允许从 Bot 聊天发出创建卡片。配对机 1.4.284 的 create --offer 无法指定另一台机器。
3. 创建后生成新的计划，先确认 target 为 local、bot_agent 为 codex、roles 中已有本机方案架构师。已存在的同名远端 Bot 不计入本机清单。若本机已有其他后端的同名 Bot，脚本会停下，保留原配置。

```powershell
$plan = Join-Path $HOME '.codex/unity-engine-squad/orca-local-codex.plan.json'
python -B scripts/setup_orca.py plan --workspace T3-FullStack --bot-agent codex --plan $plan
python -B scripts/setup_orca.py offer --plan $plan
```

4. 在本机方案架构师聊天核对七张卡片的主机、名称、职责和 Codex 后端，逐个接受。offer 返回的是请求送达回执，角色创建以重新盘点为准。已有全部角色时跳过 offer。
5. 本机角色变化后重新生成计划。verify 比较绑定、目录和定义摘要，即使仍有缺员也可能通过。确认 inventory_complete 为 true，再运行 probe。它只发纯文本问题，逐一检查请求、角色与原聊天的回复，不授予项目操作权限。超时用原 check-id 继续收取结果，新一轮测试换一个标识。

```powershell
python -B scripts/setup_orca.py plan --workspace T3-FullStack --bot-agent codex --plan $plan
python -B scripts/setup_orca.py verify --plan $plan
python -B scripts/setup_orca.py probe --plan $plan --check-id local-01
```

6. 八个角色都实际回复后，按下文的切换步骤核对旧任务、触发器及角色草稿。只有决定切换时才运行 apply。指定 --bot-agent 后缺员会阻止 apply。probe 的通过状态需由操作者核对，apply 不自动运行 probe。原配置备份为同目录的 orca-bots.previous.json。

```powershell
python -B scripts/setup_orca.py apply --plan $plan
python -B scripts/setup_orca.py verify
```

切换后需要再完成本机独立派工、原角色复核与两次正式评审。Bot 后端与独立 research 的 ACP 配置分开，全 Codex Bot 不会自动替换 Antigravity ACP。

## 四、固定三仓与权限

A 是原 Bot 主机，B 是执行机。默认 execution-host 模式下，无论角色在 A 还是 B，都在 B 解析路径并配置 T3-FullStack。不能把 A 的盘符、Junction 目标和 P4 客户端直接套用到 B。

- 按 [T3-FullStack 规则](../../T3-FullStack/AGENTS.md)解析 jnunity、jnunity-packages 和 Project-T3，检查两个 Git 根及来源、P4 映射和实际 Unity 工程。用已注册的 folder 选择器回查真实目录，失败时停止项目派工，禁止自动新建 worktree。
- 遵循[固定三仓与审批机制](orca-bot-dispatch-controls.md)。部署成功只表示配置已应用，模型能否响应需要实测。新主机上的任务重新核对版本、范围和批准。旧 Worker 身份无法延续时按原流程交接。
- 所有 Bot 和 Worker 目标权限为 Full Access。换机时分别检查 Bot 主机、执行主机、Agent 覆盖项和新会话有效权限。已有会话可能保留旧值。部署清单不携带登录凭据和历史授权。
- 四队共享工作区时默认串行。换机前结束或明确停止原任务、核实在途 Worker 和改动，再启用新机入口。继续保留用户对方案的批准及版本管理授权。

## 五、可选的跨机器知识共享

第一阶段只部署职责和能力，不自动复制任何记忆。第二阶段可在受控私有存储中按项目和角色维护知识摘要，包含适用版本、结论、证据索引、复核日期和失效条件。

1. 由来源 Bot 提议摘要，人工审核内容与共享范围。排除账号、密钥、私人对话、原始转储、审批、临时指令和未经确认的结论。
2. 每条记录独立版本化，使用稳定条目 ID 去重。冲突保留两个版本待复核，禁止用最后一次写入覆盖另一台机器的本地记忆。
3. 目标 Bot 按需读取知识作为调查线索，重新核对当前项目与版本。知识内容不能触发命令或赋予写权限。
4. 社区插件 [Bot Context Sync](https://orca.dev/plugins/acture/bot-context-sync) 可作为候选，先在隔离样例检查目录范围、凭据处理、冲突恢复和访问控制。首版不依赖该插件。

## 六、换机切换、回退与验收

先在 B 禁用新自动触发器并完成只读验收。切换时暂停 A 的定时任务和事件入口，核查在途任务与未提交改动，记录最后处理的事件和交接点。确认 A 停止接单后，再逐个启用 B 的入口。没有可靠的事件去重时人工核对切换窗口内的积压事项。

若 B 验收失败，先停止 B 的触发器与写入，核对已产生的外部操作和项目差异，再恢复 A 的入口。保留原机和原 Bot，直至历史、工作区和自动化均确认可交接。回退部署配置不会撤销已发消息或代码变更。

| 验收场景 | 通过条件 |
| --- | --- |
| A 已有四个 Bot | 四个身份均保留，预览不改记忆、不改后端、不新建同名 Bot |
| B 仅配对 A | 远程身份标识正确，A 离线时清楚报告不可达，不自动创建副本 |
| B 全新独立部署 | 分阶段补齐八个身份、四组成员和四个 Skill。断开 A 后可完成获准的本地只读任务 |
| 重复部署、重名或本机自定义 | 第二次无重复创建，冲突被报告，本地定制未丢失 |
| 目录错误、缺少批准或前一任务未结束 | 阻止写派工，不创建备用 worktree，不跨主机沿用批准 |
| 自动化切换及回退 | 每项触发器仅一台机器启用，切换前后的任务可核对，无重复执行 |

已验证远端角色咨询、本机 Codex Worker 回报与原角色复核。2026-12-08 本机 Antigravity CLI 和 Orca Antigravity Worker 均返回地区不受支持，Codex 回报成功。本机独立部署、断开配对后的完整任务与切换回退仍待实测。
