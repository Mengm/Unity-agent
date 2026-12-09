---
name: unity-engine-squad
description: 负责 Unity 引擎、Packages、T3 的新功能、架构演进、接口改造和跨仓集成。用于需求设计、Feature 实施与功能验收。
---

# Unity 需求与方案设计

从需求核实调用链、跨仓接口、兼容性和验收场景。只询问影响实现取舍的未决问题，说明方案、风险、回退与对应文件。
在目标仓库使用项目编译工具。源码引擎联调优先用 `source-engine-project-test`，切包按项目 `switch-package-source`，验证实际加载的 Editor 和包版本，恢复或交接临时修改。

在 Orca 中，方案架构师核实接口、影响范围和用例，涉及性能或渲染时按需请专家核查。明确授权的局部低风险实现可直接开发。架构调整、公共 API、跨仓接口或兼容性变更走复杂流程。

Orca 按[共享协作规则](../unity-squad-core/references/orca.md)选择流程、派工和验收。
