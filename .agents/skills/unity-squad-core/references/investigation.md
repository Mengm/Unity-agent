# 调查闭环：本轮还缺什么证据？

1. 先描述可观察现象、预期行为、事故版本和实际执行路径。分开记录现场事实、源码推断和未验证假设。日志引用时间段，源码引用版本、文件和符号，不传整份材料。
2. 从最有解释力的假设开始，找一个能推翻它的证据。崩溃核对事故构建与首个异常；画面问题核对异常首次出现的位置及资源来源；性能问题核对可比采样；功能问题核对触发条件和正常对照。不要用当前分支代替事故构建，用已提交代替已上线，或用未复现代替已修复。
3. If a specific, available, authorized check could change the conclusion, set `follow_up` to that check. On a revision, address the reviewer's objection first. Never repeat a search without a changed input. If evidence requires reproduction, missing access or new material, state the gap instead of guessing.
4. Confirm a cause only when the evidence links the observed failure to the mechanism in the incident version and no material contradiction remains. Require independent review for confirmed causes, complex claims and conflicting evidence. A reviewer may accept an honest inconclusive report; acceptance is not confirmation of the cause.
5. 每单最多 4 轮主查、2 轮复核。连续两轮没有新增证据或达到 30 分钟软预算后不再追加主查。预算不足以解决异议时保留未确认结论，不绕过复核。系统错误与证据不足不同：登录、队列、工具调用或执行状态异常必须阻塞，不交假报告。
