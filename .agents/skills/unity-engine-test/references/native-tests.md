# NativeTests

适用于支持此参数集和 UTP v2 的 Unity 测试 Editor。按项目实际枚举的完整测试名指定一个或多个 `--expect`，使用明确的套件名或其中的连续子串。先核实测试被编入该版本。每份报告使用计划中唯一的用例组 ID。

```powershell
py -3 -B -X utf8 "$s/run_native_tests.py" $root $manifest $editor $out --case L1-reader --suite $suite --expect $fullCase --repeat 10 --timeout 300
```

运行器在启动前及退出后核对候选，保存命令、PID、退出码、console.log、result.json 及引擎生成的 native.log。只读回放已有控制台日志时，退出码和执行次数必须取自原运行记录。

```powershell
py -3 -B -X utf8 "$s/parse_native_results.py" $log --exit-code $exitCode --suite $suite --expect $fullCase --repeat 10
```

逐条检查 `##utp:` 的 TestStatus，Begin/End 必须配对，End 4 表示通过、5 表示失败。缺少结束标记、零用例、缺项、进程不符、跳过或未知格式均不能放行。离线回放缺少运行时核验，不直接用于新候选。版本不支持该格式时改用项目 QA 入口并记录实际结果。
