# 随包提供的 Skill 与来源

| 资源 | 部署位置及用法 |
|---|---|
| unity-source-research | 反重力调研员显式调用。沿用 research 核实一手来源的方法，直接回报给 Codex，不再派后台代理或写外部资料库。 |
| unity-plan-review | 架构师通过调度者在同一方案聊天中与 CodeReview工程师 Bot讨论，逐项复核指定版本。涉及接口时可读同一安装中的原版 codebase-design。 |
| unity-code-review | 同一个评审员为代码另建独立的 Bot 聊天；开发者可在同一 diff 上多轮补证。采用 code-review 的“规范 / 需求”两个维度。T3 的 P4 清单随附于本 Skill 的 references/p4-review。 |
| codebase-design | 完整原版 Skill 及参考资料，作为普通文件安装，不依赖开发机上的目录联接。 |
| rdc-cli | 完整原版 Skill 及命令参考。反重力只读角色负责解读已取得的 GPU 数据；执行 RenderDoc 查询需要目标机器本身有相应工具和权限。 |
| 四队角色 | Codex 和 Claude Code 使用同源配置，按需加载 unity_architect、unity_developer、unity_tester、unity_performance_engineer、unity_crash_engineer 、unity_rendering_investigator 和 unity_vcs_engineer。崩溃主责获批后可以担任代码作者。用户在主聊天批准，CodeReview工程师 Bot 负责独立评审。 |

原版 research、code-review、p4-review 及共用的 PROJECT-ARTIFACTS.md 存放在 assets/components.zip 的 source/ 内，供核对来源。小队运行只使用前表列出的阶段 Skill 和资料；不会自动建立外部工单、写入研究库或启动第二套调度。

源码、工单、登录信息、历史会话、MCP 凭据和本机的目录联接不在包中。包含的项目审查清单和公司网络地址适合内部流转。
