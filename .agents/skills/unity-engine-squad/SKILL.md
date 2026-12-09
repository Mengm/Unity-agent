---
name: unity-engine-squad
description: 负责 Unity 引擎、Packages、T3 的新功能、架构演进、接口改造和跨仓集成。用于需求设计、Feature 实施与功能验收。
---

# Unity 需求与方案设计

从需求核实调用链、跨仓接口、兼容性和验收场景。只询问影响实现取舍的未决问题，说明方案、风险、回退与对应文件。
在目标仓库使用项目编译工具。源码引擎联调优先用 `source-engine-project-test`，切包按项目 `switch-package-source`，验证实际加载的 Editor 和包版本，恢复或交接临时修改。

在 Orca 中，方案架构师主责，给出接口、影响范围和验收用例。涉及性能或渲染时请对应专家核查。获批后由 Unity开发工程师实施，测试工程师验证集成。按[本机协作说明](../unity-squad-core/references/orca.md)派工和验收。
