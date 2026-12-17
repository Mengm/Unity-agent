# JNPM CLI 命令契约

便携版使用 `.\jnpm.exe`，源码版使用以下入口。

```text
python "$SkillDir/scripts/jnpm_cli.py" call <tool> <input-option> [--confirm-write]
```

输入选项 `--args-json`、`--args-file`、`--stdin` 三选一；未提供时参数为 `{}`。

## 查询命令

- 元数据：`getProjects`、`getVersions`、`getIssueTypes`、`getIssuePriorities`、`getCurrentUser`、`getUsers`、`getUserGroupMembers`
- 任务：`searchIssues`、`getIssue`、`getIssueChildren`、`getIssueRelations`、`getIssueVcsRecords`、`getIssueComments`
- 报告：`getMyWeeklyReport`、`getTeamVersionReport`、`getTeamWorkloadForecast`、`getTeamEstimationReport`
- QA 查询：`query_issues_overdue`、`query_closed_demands`、`query_created_bugs`、`query_closed_bugs`、`query_finished_autonomous_tasks`、`query_closed_demands_by_version`、`query_created_bugs_by_version`、`query_closed_bugs_by_version`、`query_pending_test_demands`、`query_remaining_bugs`

`getIssueComments` 的 `page` 和 `page_size` 均为正整数，默认值分别为 1 和 20。每次调用重新读取同单评论数组，按原顺序在本地切页。响应形如 `{"ok":true,"data":[{"id":123}],"total":1}`。顶层 `total` 统计此次接口返回的全部条目，超出范围的页返回空数组。服务端未提供独立总数，跨页查询期间列表可能变化。

`query_issues_overdue` 的 `send_msg=true` 会向外发送消息，按写入处理；逐收件人记录结果，飞书不提供消息读回时返回 `provider-accepted-no-readback`，部分成功使用退出码 `6`。

## 写入命令

- `uploadAttachment`
- `addIssueComment`
- `updateIssue`
- `batchUpdateIssues`
- `relateIssues`
- `createIssue`

缺少 `--confirm-write` 时不产生外部修改。评论、更新、建单和批量更新执行后读回 JNPM；附件上传后读回返回 URL。批量更新逐条执行，部分失败返回已成功和失败清单。

## 退出码

| 退出码 | 含义 |
| --- | --- |
| `0` | 成功，必要读回已通过 |
| `2` | 命令或参数 Schema 错误 |
| `3` | 认证、配置或依赖错误 |
| `4` | 网络或超时错误 |
| `5` | JNPM API 或业务错误 |
| `6` | 部分成功或写后读回失败 |

成功响应为 `{"ok":true,"data":...}`；失败响应为 `{"ok":false,"error":{"code":"...","message":"..."}}`。
