---
name: codebase-mr-review-comments
description: 读取、修复并闭环 Codebase Merge Request 的 Review Comments。用户提供 code.byted.org MR 链接，或要求“看 MR review comments”“读取 code review 结论”“列出未解决评论”“分析 AI Review”“按照 review 修改”“修复 review 并关闭 comments”时使用。纯读取请求只汇总状态、作者、位置、优先级、问题、影响和建议；修复请求在代码修改和验证通过后，还要把对应 Comments 标记为 Resolved 并核验 Open 计数。
compatibility: Requires authenticated access to code.byted.org and the in-app browser connector.
---

# Codebase MR Review Comments

读取 Codebase MR 中的 Review Comments，并把分散的机器人或人工评论整理成可执行的审查结论。对于修复任务，完成代码修改、验证和评论状态更新的完整闭环。

## 输入

- 优先使用用户提供的 `https://code.byted.org/<group>/<repo>/merge_requests/<id>` 链接。
- 如果没有链接，但用户明确指向已打开的 MR 页面，使用当前已登录的浏览器标签页。
- 如果无法确定目标 MR，询问用户提供 MR URL；不要猜测仓库或 MR 编号。

## 工具与会话

1. 使用 `browser:control-in-app-browser` 的操作规范控制浏览器。
2. 优先复用已登录的 Codebase 标签页；否则在后台打开用户提供的 MR URL。
3. 若页面要求登录或无权访问，明确报告权限问题，不尝试绕过认证。
4. 浏览器操作结束后，关闭本次新开的临时标签页，不关闭用户原有标签页。

## 执行模式

- **只读模式**：“看一下”“读取”“总结”“分析 review comments”只读取和汇总，不修改代码或评论状态。
- **修复闭环模式**：“按照 review 修改”“处理这些 review”“修复 review 问题”等表达同时授权修改代码并在验证通过后 Resolve 对应 Comments，不需要用户再次提醒更新状态。
- **仅更新状态模式**：用户明确要求“把 comments resolved”时，只执行评论状态操作，不擅自修改代码；操作前仍要确认目标 MR 和待处理数量。

## 读取流程

1. 确认页面标题、仓库和 MR 编号与输入一致。
2. 打开 MR 的 `Changes` 页面和右侧 `Comments` 区域。
3. 读取 `Open`、`AI Review` 和 `All` 的计数，先确定评论总数与未解决数。
4. 逐条提取 Review Comment：
   - 状态：Open 或 Resolved。
   - 作者：人工 reviewer、Bits CodeGuard、Aime 或其他应用。
   - 位置：完整文件路径、行号和评论链接；页面没有行号时标记“未提供”。
   - 优先级：P0/P1/P2/P3；评论未声明时标记“未声明”，不要自行抬高优先级。
   - 问题：评论指出的具体错误或风险。
   - 影响：编译、运行时、数据丢失、兼容性、编辑器体验、测试缺口等。
   - 建议：评论给出的修复方向；不要把建议误写成已完成事实。
5. 评论正文已足够时直接从侧栏读取。只有需要核对上下文时才跳转到代码行；大 Diff 未渲染时，点击对应文件的 `Load diff` 后再定位评论。
6. 保留互相矛盾或重复的评论，并在汇总中指出关系；不要静默合并成一个结论。
7. 最后再次读取计数，确认没有因筛选条件遗漏评论。

## 修复与状态闭环

进入修复闭环模式后，按以下顺序执行：

1. 建立 Open Comment 与代码位置、问题和预期修复之间的对应关系，明确本次处理范围。
2. 读取相关源码和测试，验证 Review 判断是否适用于当前版本；评论已过期或判断不成立时，在结果中说明依据。
3. 按用户范围修改代码，避免顺手处理未要求的问题。
4. 运行与改动风险匹配的编译、测试或 Unity 验证。验证失败时继续修复，不能把未验证的修改视为完成。
5. 只对已经修复且验证通过的 Comments 点击 `Resolve`。未修复、验证失败或仍有争议的评论保持 Open，并报告阻塞原因。
6. 在 Codebase `Changes` 页面处理评论状态：
   - 使用 `Go to first comment` 定位下一条 Open Comment。
   - 如果对应文件显示 `Large diffs are not rendered by default`，先点击该文件的 `Load diff`，再重新定位评论。
   - 点击行内讨论中的 `Resolve`；侧栏标题上的灰色勾只是状态指示，不能代替行内 Resolve 操作。
   - 每次 Resolve 后确认 `Open` 数量减少，防止点击未生效。
7. 本次范围内全部处理后做最终核验：
   - 全部评论都应关闭时，确认 Open 为 0、页面显示 `All comments have been resolved`，并确认 AI Review 进度为 `N/N`。
   - 仅处理部分评论时，确认剩余 Open 数量与未处理清单一致。
8. 如果评论无法定位、无权限或状态更新失败，保留 Open 状态并明确报告，不把任务描述为已闭环。

## 只读边界

- 只读模式不点击 `Resolve`、`Unresolve`、`Reply`、`Comment`、一键修复、Merge、Approve 或 Revoke approval。
- 修复闭环模式只修改解决 Review 所必需的源码，并在验证后 Resolve 对应评论；不要修改 MR 描述、reviewer、标签或审批状态。
- 不根据“看起来已经修了”提前 Resolve。评论状态必须以当前代码和新鲜验证证据为依据。
- 默认不回复评论；用户要求回复时再发送说明，并避免泄露本地路径、日志凭据或内部无关信息。
- `Merge`、`Approve`、`Revoke approval` 和关闭 MR 始终需要用户明确要求，不能从“按 Review 修改”推断授权。

## 输出格式

先给结论，再列问题。按优先级从高到低排序；相同优先级保持页面顺序。

```markdown
**结论**
MR !<id> 共有 <total> 条 Review Comments，其中 <open> 条未解决、<resolved> 条已解决。

**Comments**
| 优先级 | 状态 | 文件/行 | 作者 | 问题与影响 | 建议 |
|---|---|---|---|---|---|
| P1 | Open | path/File.cs:42 | Bits CodeGuard | ... | ... |

**需要关注**
- 重复、冲突、缺少上下文或无法从页面验证的事项。
```

当评论很多时，表格只保留高信号摘要，并在表格后按 P0/P1/P2/P3 给出数量统计。文件位置应使用可点击的 Codebase 评论链接；没有可靠链接时使用纯文本路径，不伪造 URL。

修复闭环模式还要补充：修改了哪些文件、执行了哪些验证、成功 Resolve 了多少条、仍有多少条 Open，以及未关闭评论的原因。

## 完成标准

- 报告明确对应哪个仓库和 MR。
- 汇总数量与页面计数一致。
- 每条 Open 评论都包含作者、位置、问题和建议；缺失字段有明确标记。
- 清楚区分“reviewer 的判断”“从代码上下文验证的事实”和“分析推断”。
- 只读模式未经明确请求没有改变 MR 或评论状态。
- 修复闭环模式下，代码修改通过新鲜验证，所有已处理 Comments 均已 Resolve，剩余 Open 数量与报告一致。
