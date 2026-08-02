# 迁移指南：v0.3 Compounding Wiki

[English](./migration-v0.3.md) | 简体中文

v0.3 新增了 Markdown wiki 层，但不会移除旧的 cache 和 kbase 工作流。

## 有哪些变化

- `search` 仍然是完整的 cache / kbase / web 工作流。
- `kbase` 仍然负责对向量化后的本地或缓存内容做语义检索。
- `wiki` 是新的持久知识层，使用 Raw / Wiki / Schema 存储。
- `wiki/` 下的 Markdown 是可信源。
- Vector DB collection 和 shadow index 都是可重建的派生层。
- Iterative search 可以先查 wiki，再决定是否继续查 kbase 或扩展到网页。
- 离线 eval 为运行轨迹提供回归护栏。

## Breaking Changes 与兼容性

v0.3.0-alpha.1 没有故意移除命令。已有顶层 import 和 CLI 命令仍然可用。

`ksearch.search`、`ksearch.cache`、`ksearch.kbase`、`ksearch.config` 等兼容 shim 会在 v0.3 alpha 阶段发出 `DeprecationWarning`。内部代码应该从 domain package 导入。计划移除窗口是 v0.4.0。

`ksearch kbase lint` 现在是 wiki lint 的别名。这是一个行为范围变化，但能让旧的 kbase-centric 工作流更容易发现新的 guardrail。

## 存储布局

新的 store root：

```text
~/.ksearch/store/
  raw/
  wiki/
  schema/
  indexes/
  evals/
```

`store_root` 控制该布局。`store_dir` 仍然兼容旧的 cache 内容。`KSEARCH_STORE_ROOT` 可用于测试或隔离 demo，覆盖 wiki store root。

## 推荐迁移步骤

1. 更新依赖：

   ```bash
   uv sync
   uv pip install -e ".[all]"
   ```

   基础安装会保持 CLI 和 wiki 工具轻量。Chroma 和 sentence-transformers 是可选依赖；需要本地 vector kbase 后端时，安装 `.[all]` 或具体 extras。

2. 初始化 wiki store：

   ```bash
   ksearch wiki bootstrap
   ```

3. 导入高价值本地笔记或 cache export：

   ```bash
   ksearch wiki ingest-file ./notes/api-change.md
   ```

4. 运行 lint：

   ```bash
   ksearch wiki lint
   ```

5. 需要时重建派生索引：

   ```bash
   ksearch wiki reindex
   ```

6. 运行离线 eval：

   ```bash
   ksearch test-evals --format json
   ```

## 已有 kbase 数据

已有 Chroma 或 Qdrant kbase 数据可以继续使用。v0.3 引入 wiki mode 本身不要求 reset。

只有当 embedding metadata 与当前配置的模型或维度不一致时，才需要 reset：

```bash
ksearch kbase reset --confirm --embedding-model nomic-embed-text --embedding-dimension 768
```

修改 embedding 行为时，应明确告知协作者是否需要 reset kbase，避免 metadata mismatch。

## Collection 边界

v0.3 按层分离 vector payload：

- `ksearch_raw_sources`
- `ksearch_wiki_pages`
- `ksearch_cache_pages`

Payload 会用 layer metadata 校验，避免 wiki 检索意外返回 cache chunk，也避免 cache/kbase 检索把非可信源内容当作 source-of-truth wiki 内容。

## Obsidian 迁移

可以把 store root 或 `wiki/` 目录作为 Obsidian vault 打开。遵循这些规则：

- 把 `raw/` 当作不可变证据。
- 人工修正时编辑 `wiki/` 页面。
- 保留 `schema/schema.json` 要求的 YAML frontmatter key。
- 手动编辑后运行 `ksearch wiki lint --root <store>`。
- 页面重命名或链接变化后运行 `ksearch wiki reindex --root <store>`。

## Agent 与 MCP 迁移

Agent 集成应优先使用 `ksearch.mcp.server` 中 MCP 风格的 facade 来执行 wiki 和 eval 操作。它暴露结构化工具和一致响应：

```json
{
  "ok": true,
  "result": {},
  "warnings": [],
  "errors": []
}
```

在 `wiki_export` 或 release 操作前使用 `wiki_lint`。使用 `test_evals` 做离线回归检查。

## 回滚

v0.3 wiki 数据是增量的，所以回滚很直接：

- 停止使用 `ksearch wiki ...` 命令。
- 保留磁盘上的 `raw/`、`wiki/`、`schema/`、`indexes/` 和 `evals/` 以备后续复用，或把 store root 移到一边。
- 继续像以前一样使用 `ksearch search` 和 `ksearch kbase`。

不要删除 raw snapshot，除非已经确认有备份；编译后的 wiki 页面通常比 raw 证据更容易重新生成。

## 发布可复现性

推荐的发布验证：

```bash
uv sync
uv pip install -e ".[all]"
uv run pytest -q
uv run python -m compileall -q src tests
uvx ruff check src/ksearch/wiki src/ksearch/testing src/ksearch/mcp src/ksearch/cli/evals.py src/ksearch/cli/wiki.py tests/test_example_sandbox.py tests/test_mcp_server.py tests/test_eval_runner.py tests/test_eval_judge.py
uvx mypy --ignore-missing-imports --follow-imports=skip src/ksearch/wiki src/ksearch/testing src/ksearch/mcp src/ksearch/cli/evals.py src/ksearch/cli/wiki.py
uv run ksearch wiki lint --root examples/llm-wiki --format json
uv run ksearch test-evals --format json --output-path /tmp/ksearch-eval-report.json
uv build
```

只有在 clean branch 上通过上述检查后，才应该打 tag：

```bash
git tag v0.3.0-alpha.1
```
