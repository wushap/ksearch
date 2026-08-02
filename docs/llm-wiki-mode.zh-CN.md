# LLM Wiki 模式

[English](./llm-wiki-mode.md) | 简体中文

`ksearch wiki` 是 v0.3 的本地优先知识层。它把原始证据转换成 Markdown wiki 图谱；查询时可以搜索、lint、导出，并供 agent 使用，而不依赖实时模型或网络。

## 心智模型

```text
raw/      不可变证据和 source registry
wiki/     编译后的 Markdown 页面和审计日志
schema/   页面契约、模板和 agent 规则
indexes/  可重建的加速层
evals/    回归护栏
```

`wiki/` 下的 Markdown 文件是可信源。Chroma、Qdrant、BM25、graph JSON、Mermaid 和 shadow index 都是可以重建的派生结果。

## Bootstrap

```bash
ksearch wiki bootstrap
```

该命令会在 `store_root` 下创建 Raw / Wiki / Schema 脚手架。默认路径是 `~/.ksearch/store`。也可以按命令覆盖：

```bash
ksearch wiki bootstrap --root ./my-store
KSEARCH_STORE_ROOT=./my-store ksearch wiki lint
```

## 导入与编译

使用 raw ingest 保存不可变证据：

```bash
ksearch wiki ingest-file ./notes/api-change.md
ksearch wiki ingest-url https://example.com/release-notes
```

默认情况下，ingest 会注册 raw source 并同步编译。需要先检查或批量处理 source 时，可以使用 `--no-compile`：

```bash
ksearch wiki ingest-file ./notes/api-change.md --no-compile
ksearch wiki compile sha256:<source-hash>
```

编译器会增量更新页面。它应该 upsert section 并保留人工修改，而不是整页重写。

## 页面契约

Concept 页面使用：

```text
Summary
Key Claims
Evidence
Related Concepts
Contradictions
Open Questions
Source Notes
```

Entity 页面使用：

```text
Summary
Timeline
Relationships
Evidence
Contradictions
Open Questions
Source Notes
```

重要 claim 应该使用 `[source: sha256:<hash>]` 引用 raw 证据。关系应使用 `[[wiki-links]]`。

## 矛盾处理

矛盾是一等概念。不要因为新证据与旧证据冲突就删除旧 claim。应同时在 frontmatter 的 `contradictions` 字段和 `## Contradictions` section 中记录冲突。

`ksearch wiki lint` 会把未解决矛盾报告为 warning。`--strict` 会把 warning 当作失败处理，适合发布分支不允许带未解决冲突时使用。

## 查询

```bash
ksearch wiki search "agent memory" --json
ksearch wiki query "what changed in Example API?"
```

Wiki search 是纯本地的。它加载 Markdown 页面，展开标题和 alias，沿有限深度的 `[[wiki-links]]` 扩展，并返回可解释分数。它不会调用 SearXNG、Qdrant、Chroma 或 Ollama。

Iterative search 可以先查 wiki，再决定是否继续查 kbase 或扩展到网页。相关配置：

```json
{
  "max_graph_hops": 2,
  "allow_web_expansion": true,
  "compile_web_results": true,
  "wiki_retrieval_weights": {
    "bm25": 0.35,
    "vector": 0.35,
    "link_graph": 0.2,
    "freshness": 0.1
  }
}
```

## Lint、Trace 和索引

```bash
ksearch wiki lint
ksearch wiki trace "Example API" --line 27
ksearch wiki reindex
ksearch wiki index-status
ksearch wiki index rebuild
ksearch wiki index check
```

Lint 会检查 schema、frontmatter、必需 section、断链、缺失 source marker、未解决矛盾、index drift 和 shadow-index drift。Trace 会在可用时把 `[source: sha256:...]` marker 追溯到 raw source registry。

## 导出

```bash
ksearch wiki export --format markdown --out ./dist/wiki --zip
ksearch wiki export --format graph-json --out ./dist/wiki-graph.json
ksearch wiki export --format mermaid --out ./dist/wiki-graph.md
```

导出默认会先运行 lint，并在 lint error 上阻断。Warning 不会阻断导出，除非 CI 额外运行 strict lint。

## Obsidian 使用方式

Wiki 是带 YAML frontmatter 和 `[[wikilinks]]` 的普通 Markdown，因此可以作为 Obsidian vault 打开：

1. 在 Obsidian 中打开 store root 或其中的 `wiki/` 目录。
2. 按约定保持 `raw/` 只读；人工修正时编辑 `wiki/` 下的编译页面。
3. 手动编辑后运行 `ksearch wiki lint --root <store>`。
4. 添加、重命名或删除页面后运行 `ksearch wiki reindex --root <store>`。

避免使用会自动重写 frontmatter key 或 link text 的 Obsidian 插件；如果使用，之后要重新运行 lint。

## MCP 与 Agents

Agent 可以使用 `ksearch.mcp.server` 中 transport-neutral 的 `KsearchMCPServer` facade。工具响应格式如下：

```json
{
  "ok": true,
  "result": {},
  "warnings": [],
  "errors": []
}
```

暴露的工具包括 `wiki_bootstrap`、`wiki_ingest_url`、`wiki_ingest_file`、`wiki_compile`、`wiki_query`、`wiki_search`、`wiki_lint`、`wiki_trace`、`wiki_export` 和 `test_evals`。

## 离线示例沙盒

仓库内置了一个 demo store：`examples/llm-wiki`。

```bash
uv run ksearch wiki lint --root examples/llm-wiki --format json
uv run ksearch wiki search "agent memory" --root examples/llm-wiki --json
uv run ksearch wiki export --root examples/llm-wiki --format graph-json --out /tmp/ksearch-example-graph.json --json
uv run ksearch test-evals --golden-path examples/llm-wiki/evals/eval_golden_set.json --format json
```

该沙盒包含一个有意保留的未解决矛盾 warning，且 lint error 数为 0。
