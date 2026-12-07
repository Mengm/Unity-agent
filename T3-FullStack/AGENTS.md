# T3 三仓开发目录

以本文件所在的 `T3-FullStack` 为基准，解析下列目录联接的最终目标。后续 Git、P4、包引用和构建产物定位均使用本次解析出的实际路径。

| 相对入口 | 联接目标 |
| --- | --- |
| `jnunity` | Unity 引擎源码根目录（Git） |
| `jnunity-packages` | Unity UPM 包源码根目录（Git） |
| `Project-T3` | T3 游戏项目根目录（Perforce），包含启动脚本和项目规则 |

在 `T3-FullStack` 下用 PowerShell 7.2+ 核对路径。所需联接缺失或失效时，先报告具体入口，避免误用其他检出。

```powershell
'jnunity', 'jnunity-packages', 'Project-T3' | ForEach-Object {
    $entry = Get-Item -LiteralPath $_ -Force -ErrorAction Stop
    $target = $entry.ResolveLinkTarget($true)
    if (-not $target -or -not $target.Exists) { throw "无效目录联接：$_" }
    $target.FullName
}
```

在相应的 Git 子目录运行 `git status --short --branch`，核对分支与已有改动。两个仓库均禁止使用 `git stash` 和 `git stash pop`。

在 Perforce 工程修改受控文件前，先执行 `p4 edit <file>`。新增文件使用 `p4 add`，删除文件使用 `p4 delete`。仅在用户明确要求时执行 `p4 submit`，其余情况将改动保留在待提交的 changelist 中。

## 本地联调与测试

从解析出的 T3 游戏项目根目录读取 `AGENTS.md` 和 `UnityStart_win.bat`。按启动脚本的工作目录和 `-projectPath` 参数展开 `PROJ_DIR`，以同时包含 `Assets` 和 `Packages/manifest.json` 的目录作为 Unity 工程根目录。

- **测试修改过的 UPM 包。** 启动 T3 前，核对 Unity 工程下的 `Packages/manifest.json`。在包源码根目录中按 `package.json` 的 `name` 找到每个修改过的包。将 `file:` 与该包目录的实际绝对路径（使用正斜杠）拼接为 `dependencies` 中的引用。需要更新受控清单时先执行 `p4 edit`。同步依赖后核对 Unity 实际解析的包目录，再验证改动。交付时列明临时改过的包引用，将本机路径排除在 Perforce 提交之外。
- **测试自编译引擎。** 根据引擎源码根目录、本次构建配置和产物记录核对目标 `Unity.exe` 的实际绝对路径。以 `UnityStart_win.bat` 为模板，在同目录另建 `UnityStart_test_local.bat`，仅替换 Editor 可执行文件路径，保留原脚本的工作目录行为、工程目录设置和全部启动参数。通过本地脚本启动并核对实际进程路径。禁止覆盖受控原脚本或使用默认引擎验证此次改动。临时测试脚本不执行 `p4 add`，不纳入提交。
