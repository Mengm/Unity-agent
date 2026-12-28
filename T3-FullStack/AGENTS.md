# T3 三仓工作区

先解析本目录中所需联接的实际目标。联接缺失或失效时报告入口，不套用其他检出路径。

| 入口 | 用途 | T3 基线分支及 MR 目标分支 |
| --- | --- | --- |
| `jnunity` | Unity 引擎源码（Git） | `T3/unity-2022.3.67f1` |
| `jnunity-packages` | UPM 包源码（Git） | `mainline` |
| `Project-T3` | T3 游戏项目（Perforce），Unity 工程在 `client` 下 | 不适用 |

获授权创建 MR 时，逐仓核对源分支和目标分支。源分支用本次改动所在的开发分支，目标分支按上表显式指定。创建后核对 MR 实际指向的仓库和目标分支。

只进入当前任务涉及的仓库。T3 沿用现有 P4 工作区，不主动读取 `Project-T3/AGENTS.md`。引擎和 Packages 按各自的 AGENTS.md 执行。已注入的指令继续生效。

任务开始或执行过程中，若当前步骤需要专用流程且没有明确匹配的 Skill，主动使用 `find-local-skill` 按关键词检索本地技能库。只加载当前动作需要的项目 Skill。

同一会话复用未变的规则、工单摘要和证据，按缺口补查。先定位符号或时间段，再读相关源码和日志片段。

在对应 Git 仓库运行 `git status --short --branch` 核对分支和已有改动。禁止 `git stash` 和 `git stash pop`。

P4 受控文件先 `p4 edit`，新增和删除分别用 `p4 add`、`p4 delete`。仅在用户明确要求时 `p4 submit`，否则保留在待提交的 changelist。

## 任务收尾

涉及 TAI 改动、回归或复现时，按 `verification-harness` 的「TAI 验证」与 `features/tai*.md` 补齐 `claims` 并逐项留证（按 recipe 顺序先完成 `VH.tai` 再做 `VH.tai_camera`）。

每次 T3 实际代码、资源或功能验证收尾时，按 `verification-harness` 的「自动积累验证经验」参考既有样例并由主控在最终 `audit` 提炼 `--lesson`（只读/未验/纯问答不创建任务或写入，不提交个人记录）。

## 本地联调与测试

- **测试修改过的 UPM 包。** 启动 T3 前，必须更新 `Project-T3\client\Packages\manifest.json`。若清单受 Perforce 管控，先对该文件执行 `p4 edit`。在 `dependencies` 中，将每个本次修改的包指向 `F:\jnunity-packages` 下包含其 `package.json` 的实际目录，引用格式为 `file:F:/jnunity-packages/<实际包目录>`。同步依赖后核对 Unity 解析出的包路径，再验证改动。交付时列明临时改过的包引用，将本机盘符路径排除在 Perforce 提交之外。
- **测试自编译引擎。** 以 `Project-T3\UnityStart_win.bat` 为模板，在其同目录另建本地脚本 `UnityStart_test_local.bat`，保留原脚本以自身目录为工作目录的行为、`PROJ_DIR=client` 和全部 Editor 启动参数。在测试脚本中，将默认的 `unity\WindowsEditor\Unity.exe` 替换为本次 `F:\jnunity` 编译产出的目标 `Unity.exe` 的实际绝对路径，核对产物后通过测试脚本启动。禁止覆盖受控原脚本或使用默认引擎验证此次改动。临时测试脚本不执行 `p4 add`，不纳入提交。
