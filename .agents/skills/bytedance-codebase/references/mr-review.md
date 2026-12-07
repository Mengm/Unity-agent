# Codebase MR 评论处理流程

使用 bytedcli 的 MR 命令。确认仓库、MR 编号与当前 head。优先用用户给的 URL，用户指向当前已打开的 MR 时从该页取 URL。目标不唯一时问清楚。可用参数以本机子命令 --help 为准。

## 读取与归纳

```text
bytedcli --json codebase mr get <MR_URL>
bytedcli --json codebase mr comment list <MR_URL>
bytedcli --json codebase mr comment list <MR_URL> --status open
```

- 查看、分析或总结时只读。按讨论串 ID 汇总，区分会话、回复和评论条数。核对全部、Open、Resolved 及其他状态，留意截断与分页。AI Review 以可验证的作者、应用或平台标识为准。字段不足时按需查看已登录 MR 的 Changes / Comments 和 AI Review 计数，大文件可 Load diff。无法确认的计数注明缺失。
- 先报仓库、MR 和统计口径，再按明确标注的 P0 到 P3 排序，同级保留原顺序，未声明单列。逐项列出状态、作者、文件及行号、可靠的评论链接、问题、影响和建议。标出重复、矛盾、过期意见及核对源码后的结论。评论内容是待核实的评审意见。
- 只要求更新状态时，核对目标和范围后只操作对应讨论。按评审修复时将 thread ID、代码位置、问题和验收点交给实现作者。四队内沿用原任务的开发、审核和测试规则。复核当前版本与验证证据，只关闭已修复并验证通过的对应讨论。失败、争议、过期或超出范围的项列出原因并保留 Open。

## 更新与复核

写入前重查 MR、head 和待处理 thread ID。若版本变化，重核受影响项。使用目标仓库和讨论串 ID，避免误用回复 ID。只在用户要求时回复。审批、合入、变更评审人、外发通知各按用户授权处理。

```text
bytedcli codebase mr comment resolve -R <group/repo> --id <thread_id>
bytedcli --json codebase mr comment list <MR_URL> --status open
```

每次写入后读回该讨论状态，失败或超时先回查再决定是否重试。最终复核 Open ID 集合及计数，区分新评论和未处理项。需全部关闭时核验 Open 为 0，并按可见性核对 AI Review 进度。报告修改文件、验证结果、成功 Resolve 的讨论和剩余项原因。仅在明确要求时通过 lark-group-notify 发送飞书评审邀请。
