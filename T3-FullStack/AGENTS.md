# T3 三仓开发目录

| 子目录 | 本机联接目标 | 用途 |
| --- | --- | --- |
| `jnunity` | `F:\jnunity` | Unity 引擎源码（Git） |
| `jnunity-packages` | `F:\jnunity-packages` | Unity UPM 包（Git） |
| `Project-T3` | `F:\Perforce\Project-T3-baiyuan` | T3 游戏工程（Perforce） |

在相应的 Git 子目录运行 `git status --short --branch`，核对分支与已有改动。两个仓库均禁止使用 `git stash` 和 `git stash pop`。

在 Perforce 工程修改受控文件前，先执行 `p4 edit <file>`。新增文件使用 `p4 add`，删除文件使用 `p4 delete`。仅在用户明确要求时执行 `p4 submit`，其余情况将改动保留在待提交的 changelist 中。

## 本地联调与测试

- **测试修改过的 UPM 包。** 启动 T3 前，必须更新 `Project-T3\client\Packages\manifest.json`。若清单受 Perforce 管控，先对该文件执行 `p4 edit`。在 `dependencies` 中，将每个本次修改的包指向 `F:\jnunity-packages` 下包含其 `package.json` 的实际目录，引用格式为 `file:F:/jnunity-packages/<实际包目录>`。同步依赖后核对 Unity 解析出的包路径，再验证改动。交付时列明临时改过的包引用，将本机盘符路径排除在 Perforce 提交之外。
- **测试自编译引擎。** 以 `Project-T3\UnityStart_win.bat` 为模板，在其同目录另建本地脚本 `UnityStart_test_local.bat`，保留原脚本以自身目录为工作目录的行为、`PROJ_DIR=client` 和全部 Editor 启动参数。在测试脚本中，将默认的 `unity\WindowsEditor\Unity.exe` 替换为本次 `F:\jnunity` 编译产出的目标 `Unity.exe` 的实际绝对路径，核对产物后通过测试脚本启动。禁止覆盖受控原脚本或使用默认引擎验证此次改动。临时测试脚本不执行 `p4 add`，不纳入提交。
