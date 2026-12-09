---
name: unity-engine-squad
description: 设计和实现 Unity 引擎、Packages 和 T3 的新功能、架构调整、接口改造及跨仓集成。
---

# Unity 功能开发

## 设计

- 核实调用链、跨仓接口、兼容性和验收条件。
- 列出改动文件、风险和回退方案。仅在需要用户决策时询问。

## 实施与验证

- 在目标仓库用项目工具编译。源码引擎联调优先用 `source-engine-project-test`。
- 切包用 `switch-package-source`。核对实际加载的 Editor 和包版本，恢复或交接临时改动。
- 架构调整、公共 API、跨仓接口或兼容性变更走复杂流程。

## Orca 协作

方案架构师主责，按需请性能或渲染专家核查。

遵循[共享协作规则](../unity-squad-core/references/orca.md)。
