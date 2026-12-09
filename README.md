# Unity · Orca 本机协作

在 Orca 打开 **Unity任务协调官**，每个需求新建一个聊天。可以直接说“只读调查 JNPM #854964，列出证据和缺口”或“设计修复方案，评审后等我批准”。用 Bot Home 的 Needs you 处理决策和批准，在原聊天收取结果。

## 本机配置

1. 在 Orca 登录本机 Agent，添加现有的 [T3-FullStack](T3-FullStack/AGENTS.md) 文件夹，核实三仓联接。T3 使用项目现有的 P4 工作区。
2. Windows 上按[自动配置](#orca-group)运行 `setup-codex-from-claude.bat --orca-all`，创建缺少的 Bot 和讨论群。只需要讨论群时用 `--orca`。已有 Bot 沿用原 SOUL.md 和记忆，升级职责时按下表手动合并模板并核对工作区绝对路径。Bot 主目录与项目目录分开。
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

保持桌面解锁，打开一个已登录的本机 Orca 主窗口，展开 Bots 侧栏，关闭弹窗并确认聊天默认智能体可用。在本仓库根目录的 PowerShell 中任选一条命令。

```powershell
.\setup-codex-from-claude.bat --orca        # 补齐讨论群的三位 Bot，建群并指定主持人
.\setup-codex-from-claude.bat --orca-all    # 补齐表中全部 Bot，讨论群仍只有三位成员
.\setup-codex-from-claude.bat --orca-check  # 只读检查三位 Bot 和群成员会话，不操作桌面
```

这些选项单独运行 [Orca setup](scripts/setup_orca.py)，不安装四端联接。无参数运行仍走原兼容安装。准备 Python 3.11+，有 uv 时创建流程自动使用隔离环境，否则先运行 `python -m pip install pywinauto==0.6.9 psutil`。非默认 CLI 路径可用 `python -B -X utf8 scripts/setup_orca.py --orca "路径\orca.exe" --apply`，直接调用 Python 时需先安装依赖。

脚本按 Orca 1.4.298 的本机 CLI 和桌面控件编写。它从 `bots/` 读取名称和身份，填入本机工作区路径，使用 Orca 窗口创建缺项并回读成员和默认回复人。已有同名本机 Bot 会复用，不覆盖 SOUL.md。只读检查不验证默认回复人。运行期间请勿切换窗口、并发运行或操作表单。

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
