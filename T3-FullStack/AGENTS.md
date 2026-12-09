# T3 三仓工作区

先解析本目录中所需联接的实际目标。联接缺失或失效时报告入口，不套用其他检出路径。

| 入口 | 用途 |
| --- | --- |
| `jnunity` | Unity 引擎源码（Git） |
| `jnunity-packages` | UPM 包源码（Git） |
| `Project-T3` | T3 游戏项目（Perforce），遵循项目内的 AGENTS.md |

在对应 Git 仓库运行 `git status --short --branch` 核对分支和已有改动。禁止 `git stash` 和 `git stash pop`。

P4 受控文件先 `p4 edit`，新增和删除分别用 `p4 add`、`p4 delete`。仅在用户明确要求时 `p4 submit`，否则保留在待提交的 changelist。
