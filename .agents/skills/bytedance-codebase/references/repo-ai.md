# 仓库 AI 功能设置

查询或更新 Code AI Features（代码理解、MR 描述生成、AI Review）时读取本文件。

## 路由与认证

`codebase repo ai get/update` 当前仅支持 `--site cn`，走 BitsAI `/api/v1/repo_settings`，使用个人 ByteCloud JWT（可通过 `bytedcli --site cn auth login` 登录），不使用 Codebase PAT/App。与 `bitsai` 工程知识问答的 `/api/quoraid/v1` 路由独立。

数字 `--repo-id` 需要额外调用 Codebase 解析仓库路径，此步骤使用 Codebase 认证链；已知路径时推荐 `-R/--repo`，省略时从当前 Codebase git origin 推断。

## 查询

```bash
bytedcli codebase repo ai get -R example-org/example-repo
bytedcli --json codebase repo ai get --repo-id 12345
```

`get` 返回全部 feature 与 function 开关；JSON 为 `data.repo`、`data.features[]`，保留平台返回的其他配置字段。功能的 `enable` 总开关、子功能的 `enable` 和 `auto` 分别表示不同配置；`auto:true` 不表示功能已经开启，功能是否生效需同时看对应总开关和子功能开关。`auto` 未返回时文本显示“未返回”，不是 `false`。

## 更新参数

所有开关均显式接受 `true|false`，至少提供一个。省略的开关和未知 feature/function 字段保留；只修改接口已返回的功能，不猜测或创建缺失配置。

| 参数 | 对应配置 |
| --- | --- |
| `--code-understanding` | `code_understanding.enable` |
| `--mr-description` | `gen_mr_description.enable` |
| `--mr-description-function` | `gen_mr_description.functions[gen_mr_description_v2].enable` |
| `--mr-description-auto` | `gen_mr_description.functions[gen_mr_description_v2].auto` |
| `--ai-review` | `ai_review.enable` |
| `--ai-review-function` | `ai_review.functions[aime_code_review].enable` |
| `--ai-review-auto` | `ai_review.functions[aime_code_review].auto` |

```bash
# 预览完整 payload，不提交
bytedcli codebase repo ai update -R example-org/example-repo --code-understanding true
bytedcli codebase repo ai update -R example-org/example-repo --ai-review true --ai-review-function true --ai-review-auto true
bytedcli codebase repo ai update -R example-org/example-repo --mr-description true --mr-description-function true --mr-description-auto false
# 确认同一目标与开关后，以相同参数追加 --yes
bytedcli codebase repo ai update -R example-org/example-repo --ai-review true --ai-review-function true --ai-review-auto true --yes
```

各参数没有隐式联动。例如 `--ai-review-auto true` 不会自动开启总开关和子功能，`--mr-description false` 不会关闭子功能的 `enable` 或修改 `auto`。

## 执行与读回

更新会先读取最新设置并预览完整 `{repo_id, features}` payload，确认目标与 payload 后以相同参数追加 `--yes` 才提交。任何参数变化都应重新预览。后端写入是完整快照且没有版本锁，避免多人同时更新同一仓库。

提交后读回全部配置校验。失败时先 `get` 核对，不要盲目重试写入。无变化时不发送 POST，输出 `changed:false`、`applied:false`；真实写入且读回通过时输出 `applied:true`、`verified:true`。默认预览返回 `dry_run:true`、`current`、`changes` 和完整 `payload`；`settings` 在未提交时为 `null`，真实写入后为读回的配置。`changes[].function_id` 在更新总开关时为 `null`，`before` 在接口未返回原值时为 `null`。
