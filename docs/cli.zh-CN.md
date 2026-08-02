# CLI 参考

[English](./cli.md) | 简体中文

这是按任务组织的主要命令参考。精确参数默认值以 `ksearch --help` 或对应子命令的 `--help` 输出为准。

## Search

```bash
ksearch search "python asyncio"
ksearch search "rust async" --only-cache
ksearch search "task cancellation" --kbase chroma
ksearch search "how does cancellation propagate" --kbase chroma --iterative
```

`search` 是混合检索工作流：先查缓存，可选查 kbase，可选查网页，可选做 iterative 扩展，也可选做内容优化。默认运行会探测可选服务，并在服务不可用时自动关闭对应阶段。显式传入 `--kbase`、`--iterative` 或 `--rerank` 时，如果必需服务不可用，会直接失败并给出错误。

## kbase

```bash
ksearch kbase ingest ~/notes --source manual
ksearch kbase add ~/notes --source manual
ksearch kbase query "async programming best practices" --top-k 5
ksearch kbase search "async programming best practices" --top-k 5
ksearch kbase reindex
ksearch kbase list
ksearch kbase delete ~/old-notes/test.md
ksearch kbase clear --confirm
ksearch kbase reset --confirm --embedding-model nomic-embed-text --embedding-dimension 768
ksearch kbase lint
```

`kbase` 面向缓存和本地文档做语义检索，向量存储可以使用 Chroma 或 Qdrant。在 v0.3 wiki 架构里，kbase 不是可信源，而是可重建的检索加速层。`kbase lint` 是 wiki lint 的兼容别名，方便旧的 kbase 工作流发现新的检查入口。

## Wiki

```bash
ksearch wiki bootstrap
ksearch wiki ingest-file ./notes/api-change.md
ksearch wiki ingest-url https://example.com/release-notes
ksearch wiki compile sha256:<source-hash>
ksearch wiki search "agent memory" --json
ksearch wiki query "what changed in Example API?"
ksearch wiki lint --format json
ksearch wiki trace "Example API" --line 27
ksearch wiki export --format markdown --out ./dist/wiki --zip
```

Wiki 模式负责 Raw / Wiki / Schema 存储，是持久 Markdown 知识的可信源。

常用管理命令：

```bash
ksearch wiki reindex
ksearch wiki index-status
ksearch wiki index rebuild
ksearch wiki index check
ksearch wiki log tail --lines 20
ksearch wiki log grep compile
ksearch wiki sources list
ksearch wiki sources export --out ./sources.jsonl
```

## Optimize

```bash
ksearch optimize "python asyncio best practices"
ksearch optimize "rust async runtime" --model gemma4:e2b --max-iterations 5 --confidence 0.9
ksearch optimize "summarize this" --file ./notes.md
ksearch optimize "distributed systems" --save-report --root ~/.ksearch/store
```

`optimize` 通过 Ollama 或配置的兼容端点调用本地 LLM。保存的 report 会写到 `wiki/reports/` 并记录到日志。

## Evals

```bash
ksearch test-evals
ksearch test-evals --format json
ksearch test-evals --golden-path examples/llm-wiki/evals/eval_golden_set.json --format json
ksearch test-evals --strict-judge
ksearch test-evals --compare-with main --output-path /tmp/eval-report.json
```

Evals 默认离线运行，用来断言运行轨迹、召回、矛盾处理和收敛行为。

## System

```bash
ksearch stats
ksearch config
ksearch health
ksearch --debug search "python asyncio"
```

`--debug` 会把单次运行的调试产物写入 `~/.ksearch/debug/cli-<time>/`。

## Search、kbase 和 wiki 的区别

需要完整检索流程和可能的网页扩展时，用 `search`。

只想对已经向量化的本地或缓存内容做语义检索时，用 `kbase`。

需要可审计、可维护的 Markdown 知识层，并依赖 provenance、wikilinks、矛盾记录、lint、export 和 agent 工具时，用 `wiki`。
