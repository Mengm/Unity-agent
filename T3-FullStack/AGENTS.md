# T3 三仓工作区

先解析本目录中所需联接的实际目标。联接缺失或失效时报告入口，不套用其他检出路径。

| 入口 | 用途 | T3 基线分支及 MR 目标分支 |
| --- | --- | --- |
| `jnunity` | Unity 引擎源码（Git） | `T3/unity-2022.3.67f1` |
| `jnunity-packages` | UPM 包源码（Git） | `mainline` |
| `Project-T3` | T3 游戏项目（Perforce），Unity 工程在 `client` 下 | 不适用 |

获授权创建 MR 时，逐仓核对源分支和目标分支。源分支用本次改动所在的开发分支，目标分支按上表显式指定。创建后核对 MR 实际指向的仓库和目标分支。

只进入当前任务涉及的仓库。T3 沿用现有 P4 工作区，不主动读取 `Project-T3/AGENTS.md`。引擎和 Packages 按各自的 AGENTS.md 执行。已注入的指令继续生效。

只加载当前动作需要的项目 Skill。同一会话复用未变的规则、工单摘要和证据，按缺口补查。先定位符号或时间段，再读相关源码和日志片段。

在对应 Git 仓库运行 `git status --short --branch` 核对分支和已有改动。禁止 `git stash` 和 `git stash pop`。

P4 受控文件先 `p4 edit`，新增和删除分别用 `p4 add`、`p4 delete`。仅在用户明确要求时 `p4 submit`，否则保留在待提交的 changelist。
