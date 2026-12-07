---
name: unity-code-review
description: 将供审的 Git 或 Perforce diff 对照已批准的 Unity 方案，分别报告需求符合性和工程规范、正确性问题。
---
# 代码评审

沿用本机 code-review 的两个审查维度，并采用 p4-review 对重要缺陷的高置信度要求。输入为调度者准备的真实 diff、批准方案和实际源码。由同一评审员分别检查两方面，不另建工单，不运行版本控制命令。

1. **需求符合性**。找出未实现的承诺、越出批准范围的行为以及实现了但不符合验收条件的路径。引用具体方案项和对应 hunk。
2. **规范和正确性**。检查实际改动及必要的调用方。涉及 T3 Perforce 变更时读取材料中列出的 p4-review 原版 review-principles.md；按改动语言选择 csharp-checklist.md 或 lua-checklist.md。只应用相关条目，不运行清单中的命令。定位触发错误的条件、影响和证据；区分明确的正确性问题、违反已记载工程规则的问题和非阻断建议。涉及引擎时关注跨仓接口、内存、渲染与线程约束。
3. 输出指定的 verdict 和 report。发现可以定位的阻断项用 revise；缺关键 diff 或上下文用 insufficient_evidence；充分核实且无阻断项才用 pass。引用文件及行号或符号。不自行修复或派测试。
