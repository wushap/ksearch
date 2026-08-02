# 内容优化模块

[English](./content-optimization.md) | 简体中文

## 概览

`content_optimization` 模块为 ksearch 增加了 AI 驱动的迭代式内容 refinement。它通过本地 LLM（默认经 Ollama）评估搜索结果质量、识别信息缺口，并在达到置信度阈值前持续优化结果。

当前它有两个入口：

- 独立命令 `ksearch optimize`，可以基于 refinement query 再次搜索。
- iterative search 的后处理阶段，复用已经收集到的结果并合成更清晰的最终答案。

该模块借鉴了 `local-deepresearch` 的迭代 refinement 模式，并适配到 ksearch 的 search / cache / kbase pipeline。

## 架构

```text
                          +----------------------+
                          |   CLI: ksearch       |
                          |   optimize <query>   |
                          +----------+-----------+
                                     |
                          +----------v-----------+
                          |   ContentOptimizer   |
                          |   (orchestrator)     |
                          +--+------------+------+
                             |            |
                +------------v--+    +----v-------------+
                |QualityEvaluator|    | OllamaChatClient |
                |(evaluate)      |    | (/api/chat)      |
                +------+---------+    +------------------+
                       |
              +--------v--------+
              | Prompt Templates|
              | (prompts.py)    |
              +-----------------+
```

## 迭代优化循环

`ContentOptimizer.optimize()` 的核心流程：

```text
1. 获取初始结果，或使用调用方提供的结果
2. 聚合内容，并截断到 MAX_CONTENT_CHARS
3. 在每一轮迭代中，最多 max_iterations 轮：
   a. 调用 QualityEvaluator.evaluate()，得到 QualityAssessment
   b. 如果 action == "COMPLETE" 或 confidence >= threshold，则停止
   c. 使用 assessment 中的 refinement_query 搜索更多结果
   d. 合并新结果并重新聚合内容
4. 通过 LLM 合成最终内容
5. 返回 OptimizationResult
```

当 `search_fn` 没有返回新增结果时，循环仍会评估并合成内容，但证据集合不会扩展。这是当前 iterative-search 后处理的行为。

Evaluator 会使用结构化 prompt 要求 LLM 返回 JSON：

```json
{
  "action": "REFINE or COMPLETE",
  "confidence": 0.0,
  "gaps": ["gap1", "gap2"],
  "refinement_query": "targeted query to fill gaps",
  "summary": "quality assessment"
}
```

## 模块文件

### `ollama_client.py`

通过 Ollama `/api/chat` 端点进行 LLM 生成。它不同于使用 `/api/embeddings` 的 embedding helper。

关键类：`OllamaChatClient`

| 方法 | 说明 |
| --- | --- |
| `chat(messages, format_json, temperature)` | 发送消息列表到 Ollama，并返回响应文本。 |
| `generate(prompt, system, format_json, temperature)` | 单 prompt 使用场景的便捷封装。 |
| `health_check()` | 检查 Ollama 可用性和模型是否存在。 |

配置项：

- `model`：Ollama 模型名，默认 `gemma4:e2b`
- `ollama_url`：Ollama 服务地址，默认 `http://localhost:11434`
- `temperature`：LLM 温度，默认 `0.3`
- `timeout`：请求超时时间，默认 `60` 秒

当 `format_json=True` 时，客户端会使用 Ollama 的 `"format": "json"` 能力，减少 JSON 解析错误。

### `prompts.py`

集中管理 prompt 模板。每个函数返回 `(system_prompt, user_prompt)`。

| 函数 | 用途 |
| --- | --- |
| `format_evaluation_prompt(query, results_text)` | 质量评估，返回 REFINE 或 COMPLETE 动作。 |
| `format_refine_prompt(query, gaps)` | 生成有针对性的后续查询。 |
| `format_synthesis_prompt(query, content)` | 合成最终优化内容。 |

### `evaluator.py`

使用 Ollama chat client 评估内容质量，并返回结构化的 `QualityAssessment`。

关键类：`QualityEvaluator`

| 方法 | 说明 |
| --- | --- |
| `evaluate(query, content)` | 评估内容质量，返回 `QualityAssessment`。 |
| `should_continue(assessment)` | 判断是否应该继续 refinement。 |

Fallback 行为：如果 LLM 返回 malformed JSON，则返回安全的 `QualityAssessment(action="COMPLETE", confidence=0.5)`，让循环优雅停止。

Action 校验：如果 LLM 返回的 action 不是 `REFINE` 或 `COMPLETE`，会默认改为 `COMPLETE` 并附带 warning。

### `optimizer.py`

主 orchestrator，实现迭代 refinement 循环。

关键类：`ContentOptimizer`

| 方法 | 说明 |
| --- | --- |
| `optimize(query, search_fn, initial_results)` | 基于搜索运行迭代 refinement。 |
| `optimize_content(query, content)` | 对已有内容做评估，不重新搜索。 |
| `_aggregate_content(results)` | 合并结果内容并做字符数限制。 |
| `_synthesize(query, content)` | 使用 LLM 合成最终内容。 |

设计取舍：

- `MAX_CONTENT_CHARS = 8000`：限制送入 LLM 的内容长度。
- `search_fn` 是可注入 callable，因此可以对接任意搜索后端。
- 输入 `results` 会复制，避免修改调用方数据。
- Assessment 使用安全默认值初始化，以处理 `max_iterations=0`。

## 集成点

### 独立 CLI：`ksearch optimize`

主要使用方式是完整 search + optimization pipeline。

```bash
ksearch optimize "python asyncio" --verbose
ksearch optimize "agent memory" --format markdown
ksearch optimize "agent memory" --save-report --obsidian-compatible
```

### Iterative Flow 后处理

当配置中 `optimization_enabled: true` 时，`IterativeSearchEngine` 会在 iterative search 完成后运行内容优化。

集成使用 lazy import，避免在禁用优化时加载 `content_optimization` 模块：

```python
if self.optimization_enabled:
    from ksearch.content_optimization import ContentOptimizer, OllamaChatClient, QualityEvaluator
    # build optimizer and run
```

当前实现细节：`IterativeSearchEngine._optimize_results()` 调用 `optimizer.optimize(query, lambda q: [], initial_results=results)`。也就是说，后处理会评估并改写合并后的结果，但目前不会额外抓取网页。

## 配置

`~/.ksearch/config.json` 中的相关设置：

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `optimization_enabled` | `true` | 是否在 iterative search engine 中启用优化；默认 `search` 会在 Ollama 模型不可用时自动关闭该阶段。 |
| `optimization_model` | `gemma4:e2b` | 生成用 Ollama 模型。 |
| `optimization_max_iterations` | `3` | 最大 refinement 轮数。 |
| `optimization_confidence_threshold` | `0.8` | 停止 refinement 的质量分数。 |
| `optimization_max_time_seconds` | `120` | 硬时间上限。 |
| `optimization_temperature` | `0.3` | LLM 温度，越低越稳定。 |

## 前置条件

1. Ollama 在配置的 URL 上运行，默认是 `http://localhost:11434`。
2. 已拉取所需模型：`ollama pull gemma4:e2b`。

不同于 `ksearch search`，独立的 `ksearch optimize` 命令在 Ollama 或配置模型不可用时会直接失败。

结构化报告模式：

- `--format markdown` 会渲染 schema-valid 的 wiki report，包含 report frontmatter 和 sections。
- `--obsidian-compatible` 会把 entity graph entries 渲染成 `[[wiki-links]]`。
- `--save-report` 会把报告写入配置 store root 下的 `wiki/reports/`，并追加 `wiki/log.md`。
- `--root` 可以指定报告输出使用的 wiki store。

## 数据类型

### `QualityAssessment`

由 `QualityEvaluator.evaluate()` 返回：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `action` | `str` | `REFINE` 或 `COMPLETE`。 |
| `confidence` | `float` | `0.0` 到 `1.0`。 |
| `gaps` | `list[str]` | 识别到的信息缺口。 |
| `refinement_query` | `str` | 建议的后续查询。 |
| `summary` | `str` | 简短质量评估。 |

### `OptimizationResult`

由 `ContentOptimizer.optimize()` 返回：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `original_query` | `str` | 原始搜索查询。 |
| `final_content` | `str` | 合成后的优化内容。 |
| `quality` | `QualityAssessment` | 最终质量评估。 |
| `iterations_used` | `int` | 实际使用的 refinement 轮数。 |
| `elapsed_seconds` | `float` | 总耗时。 |
| `refinement_history` | `list[dict]` | 每轮迭代详情。 |
