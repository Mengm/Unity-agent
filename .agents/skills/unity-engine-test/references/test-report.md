# 报告与判定

评审前固定计划 JSON，使用清单 SHA-256 和独立用例组名。例如 `{"candidate_sha256":"…","required":["L1-reader","L4-game"],"optional":["L2-extra"]}`。开发自测与独立复测分别汇总，使用同一批准计划且不混合两组结果。

传入运行器生成的 result.json。人工执行的其他用例另存 JSON，例如 `{"case":"L4-game","candidate_sha256":"…","status":"BLOCKED","reason":"缺匹配宿主"}`。人工 PASS 需要 `evidence` 指向本机非空证据文件的绝对路径。逐项记录实际观察和判定依据。人工证据的内容和来源由独立测试员核实。

```powershell
py -3 -B -X utf8 "$s/summarize_results.py" $root $manifest $plan "$out/result.json" $runtimeReport
```

PASS 表示触发且符合预期，FAIL 表示观察到失败，BLOCKED 表示缺前提，NOT_RUN 表示未执行，INCONCLUSIVE 表示结果不能判定。缺少报告按 NOT_RUN 处理。报告中说明未覆盖的补充项及风险。只有全部必测 PASS 才返回零；仍须同版独立评审通过才能验收。
