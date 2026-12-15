# 固定候选

协调官核对授权范围、Git 状态（含未跟踪文件）、实际差异和构建日志。先通过 `git status --short -uall` 逐项核实，排除其他人的改动。每个获准文件用一个相对于仓库根的 `--source`，包括新测试。每个实际产物用一个 `--artifact`。选择新的清单路径。

```powershell
$id = py -3 -B -X utf8 "$s/verify_candidate.py" $root $manifest --create C1 --source $source --source $newTest --artifact $editor --artifact $player
if ($LASTEXITCODE) { throw "候选生成失败" }
py -3 -B -X utf8 "$s/verify_candidate.py" $root $manifest
```

将输出的清单 SHA-256 与评审和测试计划一起保存，核对两次输出相同。脚本记录 HEAD、指定路径的已跟踪差异及各文件的原始字节哈希，覆盖显式列出的未跟踪文件。它无法发现漏报、证明产物由源码生成或证明 DLL 已加载。独立核验编译输入、链接记录及运行路径。复用旧产物要证明相关输入未变化。

脚本适用于单 Git 根下现存的普通文件。删除、重命名、P4 或跨仓场景按项目 QA 流程另存完整差异、文件摘要、基线及加载证据，不能仅用 CL 号或局部清单放行。任何候选变动都新建清单、重新评审与复测。
