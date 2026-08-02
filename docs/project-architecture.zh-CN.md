# 项目架构

[English](./project-architecture.md) | 简体中文

## 概览

`ksearch` 是面向研究工作流的 CLI，组合了以下能力：

- 本地 Markdown 缓存
- 语义知识库检索
- BM25 + 向量混合检索
- 基于 Ollama 的 rerank 和后处理优化
- 实时网页搜索
- iterative kbase-first 扩展
- 本地 Markdown wiki 图谱检索

当前代码库按领域边界组织，同时保留旧模块入口的兼容性。

## 可信源模型

v0.3 wiki 架构把持久知识和加速层分开：

```text
Raw Sources Layer
  -> LLM Wiki Compiler
  -> Markdown Wiki Graph
  -> Runtime Query / Optimize / Evals / Export
```

- `raw/` 保存不可变证据：source 文件、URL snapshot、assets 和 source registry。
- `wiki/` 保存编译后的 Markdown 页面，是持久知识的可信源。
- `schema/` 保存 schema、页面模板和 agent 规则，用来定义 compiler contract。
- `indexes/` 保存派生加速数据，例如 Chroma、Qdrant、BM25 和 wiki shadow manifest。
- `evals/` 保存 golden cases 和回归报告。

如果 vector database、BM25 index、export 或 shadow index 与 Markdown 不一致，以 Markdown 为准，并重建派生产物。

## 高层流程

面向搜索的用户流程主要有四类，外加 `stats`、`config`、`health`、`wiki ...`、`kbase ...` 等系统和管理命令：

1. 标准搜索
2. Iterative kbase-first 搜索
3. 本地 wiki search/query
4. AI 内容优化

标准搜索：

1. 读取默认值、配置文件和 CLI 参数
2. 探测可选能力；除非用户显式要求，否则在 kbase、rerank 或 optimization 不可用时自动关闭对应阶段
3. 启用 kbase 时先查询 kbase，使用混合检索和可选 rerank
4. 查询本地缓存
5. 在缓存或网页搜索仍然需要时查询 SearXNG
6. 抽取网页正文
7. 转换并清洗为 Markdown
8. 保存到本地缓存
9. 合并并渲染 CLI 输出

Iterative search：

1. 将查询分类为事实型或探索型
2. 当 `wiki_first_enabled` 为 true 时先查本地 Markdown wiki
3. 评估本地 wiki 是否足够，置信度足够时返回 wiki-only 结果
4. 当 wiki 上下文不足时查询 kbase
5. 当本地知识不足且 `allow_web_expansion` 为 true 时扩展到网页
6. 保存抽取内容到 cache
7. 将网页内容 ingest 到 kbase
8. 当 `compile_web_results` 为 true 时，把网页内容注册到 `raw/snapshots/` 并编译进 wiki
9. 重新检查 sufficiency 和 convergence
10. 可选地对合并结果运行 Ollama 后处理
11. 达到阈值或硬限制后停止

本地 wiki search/query：

1. 从配置的 store root 加载 Markdown wiki 页面
2. 解析 title、alias、page type、confidence score 和 `[[wiki-links]]`
3. 使用 lexical/fuzzy matching 和 alias expansion 给页面打分
4. 从 seed page 沿 wiki graph 扩展到 `max_graph_hops`
5. 按 `wiki_retrieval_weights` 合并 BM25-like、vector-like、link graph 和 freshness 分数
6. 返回可解释的本地结果，不访问 SearXNG、Qdrant、Ollama 或 Chroma

AI 内容优化：

1. 接收 `ksearch optimize` 或 iterative 后处理传入的初始结果
2. 聚合结果内容
3. 使用 Ollama chat model 评估内容质量，返回 action、confidence 和 gaps
4. 在独立 optimize 模式下，当仍有 gap 时用 refinement query 重新搜索
5. 重复评估直到达到置信度阈值或最大迭代次数
6. 通过 Ollama 合成最终优化内容

## 模块布局

### `src/ksearch/web/`

负责网页检索和页面内容抽取。

- `search_client.py`：SearXNG API client
- `url_policy.py`：URL 跳过规则
- `cleaner.py`：Markdown 噪音清理
- `extractor.py`：正文抽取和 fallback 转换

### `src/ksearch/cache_layer/`

负责缓存持久化。

- `repository.py`：SQLite 元数据存储与查询
- `store.py`：Markdown 文件存储
- `service.py`：`CacheManager` 兼容 facade

### `src/ksearch/searching/`

负责标准搜索编排。

- `service.py`：`search` 和 `optimize` 使用的 cache-first + network fallback 搜索流程

### `src/ksearch/knowledge/`

负责知识库内部实现。

- `bm25_index.py`：混合检索使用的 lexical BM25 index
- `chunking.py`：内容切分
- `reranker.py`：基于 Ollama 的候选重排
- `vector_store.py`：Chroma / Qdrant adapter
- `service.py`：ingest/search service 组装

### `src/ksearch/wiki/`

负责 Compounding LLM Wiki 层。

- `page.py`：Markdown/frontmatter 解析、校验、wikilink 和 provenance 提取
- `bootstrap.py`：Raw / Wiki / Schema 存储脚手架
- `ingest.py`：raw 文件和 URL 导入
- `compiler/`：source-to-wiki 编译 prompt、确定性 engine、upsert 和 linker
- `indexer.py`：重新生成并检查 `wiki/index.md`
- `lint.py`：schema、link、provenance、contradiction、index 和 shadow-index lint
- `shadow_index.py`：派生 wiki index payload manifest 和 drift guard
- `graph.py`：带解释的有限深度 wikilink graph 扩展
- `search.py`：`ksearch wiki search` 和 `ksearch wiki query` 使用的离线 wiki 检索

### `src/ksearch/mcp/`

负责面向 agent 的工具层。

- `server.py`：transport-neutral 的 MCP-style facade，提供可发现 tool schema 和结构化 `{ok, result, warnings, errors}` 响应。它委托现有 wiki 和 eval service，不复制业务逻辑。

### `src/ksearch/iterative_flow/`

负责 iterative search 策略和编排。

- `query.py`：查询分类
- `sufficiency.py`：充分性打分
- `convergence.py`：收敛与迭代边界
- `engine.py`：iterative orchestration

### `src/ksearch/cli/`

负责 CLI 命令注册。

- `search.py`：顶层 `search`
- `kbase.py`：`kbase` 子命令
- `system.py`：`stats`、`config`、`health`
- `optimize.py`：AI 内容优化命令
- `wiki.py`：`wiki` 子命令，包括 bootstrap、ingest、compile、search、query、lint、index、log、trace 和 registry inspection

### `src/ksearch/content_optimization/`

负责通过 Ollama 使用 LLM 做内容优化。

- `ollama_client.py`：Ollama `/api/chat` client，区别于 embedding `/api/embeddings`
- `prompts.py`：evaluation、refinement query 和 synthesis 的 prompt 模板
- `evaluator.py`：LLM 质量评估，返回结构化 `QualityAssessment`
- `optimizer.py`：`ksearch optimize` 和 iterative 后处理复用的 refinement orchestrator

### 共享运行时工具

跨领域 helper 在包根目录保留。

- `config.py`：默认值、旧 key alias、路径展开和合并运行时配置
- `cli_common.py`：能力探测、kbase 构建、console 格式化和 runtime degradation 规则
- `models.py`：cache、search、kbase 和 optimization 流程共享 dataclass

## 兼容层

旧顶层模块仍作为兼容 shim 存在，以保证已有 import 可用：

- `src/ksearch/converter.py`
- `src/ksearch/cache.py`
- `src/ksearch/search.py`
- `src/ksearch/kbase.py`
- `src/ksearch/content_opt.py`
- `src/ksearch/iterative_query.py`
- `src/ksearch/iterative_sufficiency.py`
- `src/ksearch/iterative_convergence.py`
- `src/ksearch/iterative_engine.py`
- `src/ksearch/cli_search.py`
- `src/ksearch/cli_kbase.py`
- `src/ksearch/cli_optimize.py`
- `src/ksearch/cli_system.py`

`src/ksearch/__main__.py` 仍会导入这些 legacy CLI wrapper，而真实命令实现位于 `src/ksearch/cli/`。这些文件应保持轻薄，并委托给新的 domain module。

## 核心数据边界

重要类型：

- `CacheEntry`
- `SearchResult`
- `ResultEntry`
- `KnowledgeBaseEntry`
- `KnowledgeBaseSearchResult`
- `QualityAssessment`
- `OptimizationResult`

## 存储边界

Cache storage：

- 用于 cache metadata 的 SQLite index
- 用于缓存页面正文的 Markdown 文件

Knowledge-base storage：

- Chroma embedded persistence 或 Qdrant server backend
- 用于兼容性检查的 embedding metadata JSON

Vector collection 边界：

- Raw source vectors 使用 `ksearch_raw_sources`
- Wiki page vectors 使用 `ksearch_wiki_pages`
- Cache/kbase page vectors 使用 `ksearch_cache_pages`

每个 vector payload 都必须包含 `layer`、`path`、`content_hash`、`last_indexed`，以及 `source_id` 或 `wiki_page_id`。已知 layer collection 会在写入时校验 payload shape，并在检索时过滤 layer 不匹配的 payload。例如，`ksearch_wiki_pages` 不应该返回 cache chunk。

## 设计意图

该架构希望保持：

- orchestration logic 与 persistence details 分离
- extraction logic 与 search orchestration 分离
- vector-store details 与 kbase public behavior 分离
- runtime capability probing 与 command handlers 分离
- CLI registration 与 business logic 分离

这样代码库更容易测试、重构和扩展，同时不破坏旧 import surface。
