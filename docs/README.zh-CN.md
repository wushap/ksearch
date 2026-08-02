# ksearch 文档

[English](./README.md) | 简体中文

本目录包含 `ksearch` 的用户指南、迁移说明、设计记录和开发参考。

## 从这里开始

- [LLM Wiki 模式](./llm-wiki-mode.zh-CN.md)：Raw / Wiki / Schema 存储、导入、lint、trace、导出和 Obsidian 使用方式。
- [CLI 参考](./cli.zh-CN.md)：按任务组织的 `search`、`kbase`、`wiki`、`optimize`、eval 和系统命令示例。
- [离线 Evals](./evals.zh-CN.md)：面向 wiki-first 检索和运行轨迹的确定性回归护栏。
- [v0.3 迁移指南](./migration-v0.3.zh-CN.md)：如何采用 Compounding LLM Wiki alpha，同时不破坏已有 cache 或 kbase 工作流。
- [项目架构](./project-architecture.zh-CN.md)：模块边界、运行流程、可信源模型和兼容层说明。
- [内容优化](./content-optimization.zh-CN.md)：基于 Ollama 的评估、refinement 和合成流程。

## 推荐阅读路径

首次使用：

1. 阅读根目录 [README 中文版](../README.zh-CN.md)。
2. 跑一遍 [LLM Wiki 模式](./llm-wiki-mode.zh-CN.md#离线示例沙盒)里的离线沙盒。
3. 使用命令时参考 [CLI 参考](./cli.zh-CN.md)。

从旧版本升级到 v0.3：

1. 阅读 [v0.3 迁移指南](./migration-v0.3.zh-CN.md)。
2. 使用 `ksearch wiki bootstrap` 初始化 wiki store。
3. 在依赖 wiki-first 工作流前运行 `ksearch wiki lint` 和 `ksearch test-evals --format json`。

参与开发：

1. 阅读 [项目架构](./project-architecture.zh-CN.md)。
2. 查看 [`docs/dev/`](./dev/) 下的专题设计记录。
3. 修改 wiki、eval 或 MCP 行为时，按 release readiness 文档中的命令做验证。

## 语言覆盖范围

主要面向用户的指南已经提供英文和简体中文版本。`docs/dev/` 下的开发记录目前以英文为主，因为它们更偏实现记录和发布审计材料。
