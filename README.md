# Unity · Orca 本机协作

在 Orca 打开 **Unity任务协调官**，每个需求新建一个聊天。可以直接说“只读调查 JNPM #854964，列出证据和缺口”或“设计修复方案，评审后等我批准”。用 Bot Home 的 Needs you 处理决策和批准，在原聊天收取结果。

## Claude Code 小队

在 **Unity-agent 仓库根目录**打开一个新的 Claude Code 会话，输入 `/unity-squad <任务和授权范围>`。例如 `/unity-squad 只读调查一份 GPU Hang 日志，列出证据和缺口，不修改项目`。入口是项目级的；不需要装到个人 Skill 库，也不依赖 `.claude/skills` 联接。

主会话负责分流与批准，按需用普通 Agent 派专家；复杂或高风险方案先独立评审，等用户批准才实施。改完后对同一候选做独立代码评审和必测回归。具体规则见 [协调 Skill](.agents/skills/unity-squad/SKILL.md)；[独立评审角色](.agents/agents/claude/unity_reviewer.md) 只允许 `Read`、`Grep`、`Glob`，由协调官提供可独立查证的候选差异和证据位置。

`/unity-squad` 不启用 Dynamic Workflow，不通过 Orca Bot 或 JNPM Adapter 投递任务。需要真实 T3 调查或回归时，仍须先具备对应项目入口、工具和授权。

## JNPM V2.1 · 单 Orca Claude Bot（试点）

[进度与交接（2026-12-14）](docs/jnpm-loop-progress.md)：真实工单已验证调查、方案复核、人工决策和双通道收件；真实 Unity 修复及回归仍待验证。

只用一个本机 **Unity工程协调官**（Claude Code）和现有 T3 工作区，每张工单独立 Chat，内部用原生 Subagent。待审批或状态不明时不派下一单。审批只在对应工单 Chat 的真人问答内处理，不使用其他 Bot 或旧讨论群。先运行 `python -B -X utf8 tools/jnpm-adapter/dispatcher.py bot check`，再按[部署与虚构单演练](tools/jnpm-adapter/README.md)验证。独立身份模板见 [Unity工程协调官](bots/claude/unity_coordinator.md)，不属于旧版十 Bot 安装清单。

## JNPM · 一单一个 Claude Code 主会话（Headless 备用）

Python 管理队列和会话生命周期；调查、方案、独立评审、开发、验证和返工由同一主会话按 [Unity Squad](.agents/skills/unity-squad/SKILL.md) 协调。需要人工输入时进程可以退出，续办使用原 Session ID。见[设计稿](docs/design/jnpm-single-session.md)和[使用与恢复说明](tools/jnpm-adapter/README.md)。

- `/jnpm-loop scan` 只预览。`/jnpm-loop issue ID` 调查一单；`/jnpm-loop run 3` 最多三单，每单独立主会话。空参数只显示用法。
- 要解决 Bug，直接用 `python -B -X utf8 tools/jnpm-adapter/dispatcher.py resolve --issue <ID>`，首轮只读。用 `status --issue <ID>` 查看回执。需提供可信的本地验证工具和干净隔离分支，审批人在本机交互式 PowerShell 运行 `python -B -X utf8 tools/jnpm-adapter/dispatcher.py approvals` 查看待批列表，再以 `approve --issue <ID> --scope scope.json` 核对方案并手动确认。确认后立即在原会话按限定权限执行。不会自动提交或回写。
- `/jnpm-loop` 只做管理。直接在当前会话进行工程工作用 `/unity-squad`，不依赖队列、额外 API 客户端或 Orca Bot。

## 本机配置

1. 在 Orca 登录本机 Agent，添加已配好三仓入口的 [T3-FullStack](T3-FullStack/AGENTS.md)。T3 使用项目现有的 P4 工作区。
2. Windows 上用 [Orca 安装入口](#orca-group)先检查，再补齐 Bot 和讨论群。只需要讨论群时加 `--group-only`。已有 Bot 沿用原 SOUL.md 和记忆，升级职责时按下表手动合并模板并核对工作区绝对路径。Bot 主目录与项目目录分开。
3. 在协调官的新聊天中试一张只读单。确认角色能访问目标项目、读到项目 Skill、直接回复原问题，并在完成后唤醒协调官。已有 Bot 需新开聊天核对新职责生效。

| Bot | 工作 |
|---|---|
| [Unity任务协调官](bots/coordinator.md) | 接单、组织分工、收取批准、验收 |
| [unity技术讨论主持人](bots/discussion_host.md) | 主持群内只读讨论、邀请专家、汇总结论 |
| [方案架构师](bots/unity_architect.md) | 只读定位与方案 |
| [Unity开发工程师](bots/unity_developer.md) | 授权范围内的开发与返工 |
| [CodeReview工程师](bots/reviewer.md) | 独立复核调查、方案和实际差异 |
| [测试工程师](bots/unity_tester.md) | 复现、回归与实测证据 |
| [性能分析工程师](bots/unity_performance_engineer.md) | 性能归因与对照 |
| [崩溃分析工程师](bots/unity_crash_engineer.md) | 崩溃与挂起 |
| [渲染调查员](bots/unity_rendering_investigator.md) | 画面异常和截帧 |
| [版本管理工程师](bots/unity_vcs_engineer.md) | 受托 Git、P4 和 MR 操作 |

<a id="orca-group"></a>

## Windows 自动配置 Bot 和 unity 技术讨论群

在本仓库根目录的 PowerShell 中先运行检查。应用配置时保持桌面解锁，打开一个已登录的本机 Orca 主窗口，展开 Bots 侧栏，关闭弹窗并确认聊天默认智能体可用。

```powershell
.\setup-orca.bat --check               # 盘点三仓入口、全部 Bot 和群成员会话
.\setup-orca.bat --apply               # 补齐全部 Bot，建三人讨论群并核实默认回复人
.\setup-orca.bat --apply --group-only  # 仅补齐讨论群所需的三位 Bot 并配置群组
```

无参数运行等同于 `--check`，也可用 `--check --group-only` 缩小检查范围。[安装脚本](scripts/setup_orca.py)默认使用检出目录下的 `T3-FullStack`。使用已配好的其他目录时追加 `--workspace "工作区绝对路径"`，自定义 CLI 位置时追加 `--orca "路径\orca.exe"`。项目注册在 Orca 中完成。

需要 Python 3.11+。使用 uv 时，应用配置所需依赖在隔离环境中加载。没有 uv 或直接调用 Python 脚本时，先运行 `python -m pip install pywinauto==0.6.9 psutil`。只读检查使用 Python 标准库。需要独立使用四端客户端时，参见[四端联接说明](.agents/skills/README.md#four-clients)。

脚本按 Orca 1.4.298 的本机 CLI 和桌面控件编写。应用前检查三仓入口，再从 `bots/` 读取名称和身份，填入本机路径，使用 Orca 窗口创建缺项并回读成员和默认回复人。已有同名本机 Bot 会复用，不覆盖 SOUL.md。手动合并协调官模板时，将 `<Unity-agent>` 换成检出目录绝对路径。只读检查通过 CLI 核对成员会话，默认回复人由桌面步骤验证。运行期间请勿切换窗口、并发运行或操作表单。

若发现重名、同名群成员不符、控件变化或提交结果不明，脚本会停止。先核对 Orca 中的实际结果，再用原命令重跑。成功退出码为 0，只读检查发现缺项为 1，执行出错为 2。脚本不会发送试聊消息或处理工单。

### 手动配置与讨论验证

自动配置完成后可直接从第 4 步验证。手动配置时按以下步骤操作。

1. **配置主持人**。在“新建 bot 或群组”中选“新建 bot”，名称填 `unity技术讨论主持人`。把[主持人模板](bots/discussion_host.md)标题下的正文填入“身份”，将 `<T3-FullStack>` 换成本机工作区绝对路径。已有主持人时，在原 Bot 的 SOUL.md 中合并职责，保留个人约束与记忆。
2. **核对成员**。新建群组 `unity 技术讨论群`，已有同名群时打开群组设置。选“这台电脑”下的 `unity技术讨论主持人`、`方案架构师` 和 `Unity开发工程师`，复用现有专家，避开远程同名 Bot。
3. **设置默认回复人**。在群输入框下方打开“谁来回复你的消息”，选择 `unity技术讨论主持人`。重新打开群，核对成员名单和“回复：unity技术讨论主持人”。
4. **验证接力**。直接发“只讨论 Unity 资源异步加载的取消机制。请架构师先提方案，开发工程师再核查，最后由主持人汇总。”无需手动 @。预期由主持人先回复，两位专家依次参与，主持人最后总结并停止点名。若中途停下，检查回复正文中的 @ 名称是否与本机成员名一致，以及专家是否点名主持人接回讨论。

群内仅讨论，主持人每个议题最多邀请专家发言三次。需要实施时，将摘要和授权范围交给 **Unity任务协调官**。JNPM Adapter 仍按原队列串行投递给协调官。

## 协作与验证

派工、问答、等待与续办使用 [Orca 原生 Orchestration](https://orca.dev/docs/cli/orchestration)。协调官核实 T3 工单后共享摘要和证据位置，各角色按需补查。详见[协作规则](.agents/skills/unity-squad-core/references/orca.md)。

- **只读调查**。简单查询直接答复，专业分析交主责。复杂结论、证据冲突或用户要求时独立复核。只读交付后停止。
- **常规修改**。用户明确要求实施，依据充分、范围清楚且低风险易回退时，合并调查和方案，直接开发。
- **复杂或高风险修改**。四队按实际改动统一判级。合并评审调查证据和方案，评审通过后由用户确认具体方案再实施。拒绝即停，范围扩大或风险升级重新评审确认。
- **验收**。独立代码评审与回归并行，同一候选版本两项均通过且必测全部通过才验收。共享环境先结束或停止旧版验证，再返工并重审复测。回写、提交、推送、创建或合入 MR、发布和外发分别需要明确授权。
- **恢复**。重启后从原聊天查当前任务与派工结果，先核实再续办。旧调度系统的历史记录只供查证，未完事项需在新聊天中明确范围与进度。

仓库中的 [Skill 库](.agents/skills/README.md) 和其他客户端的角色生成工具可独立使用。Orca 运行时只需本机 Bot、对应项目和所需工具。

JNPM 工单的只读调查、队列恢复和回执校验见 [JNPM Adapter](tools/jnpm-adapter/README.md)。
