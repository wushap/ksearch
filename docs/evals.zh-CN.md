# 离线 Evals

[English](./evals.md) | 简体中文

`ksearch test-evals` 为 wiki-first runtime 运行确定性回归护栏。默认 golden set 位于 `tests/fixtures/evals/eval_golden_set.json`。

## Evals 检查什么

- `local_only`：验证本地 wiki 轨迹不会调用 SearXNG、Ollama、Qdrant 或 Chroma。
- `incremental_update`：验证 raw 更新会记录 API deprecation 矛盾。
- `fuzzy_retrieval`：检查容错拼写下的本地检索召回。
- `safe_convergence`：验证迭代上限和停止行为。

这些 case 检查的是运行轨迹，不只是最终答案。

## 运行

```bash
ksearch test-evals
ksearch test-evals --format json
ksearch test-evals --golden-path examples/llm-wiki/evals/eval_golden_set.json --format json
ksearch test-evals --format json --output-path /tmp/ksearch-eval-report.json
ksearch test-evals --save-report
```

`--save-report` 会写入配置的 eval runs 目录。`--output-path` 会严格写到指定路径。

## 阈值

阈值配置在 `eval_thresholds` 下：

```json
{
  "recall_at_5_min": 0.8,
  "faithfulness_min": 0.85,
  "faithfulness_max_drop": 0.03,
  "context_relevance_min": 0.8
}
```

`recall_at_5_min` 是确定性的硬门槛。Judge 阈值默认是建议性检查，除非使用 `--strict-judge`。

## 建议性 Judge

每个 case 可以包含确定性的 fallback judge 分数：

- faithfulness
- context relevance
- answer relevancy
- schema compliance
- contradiction handling
- citation coverage

默认 judge 是离线且确定性的。未来的 live judge 可以使用固定模型、低温度、JSON schema 和重试，但模型输出仍应视为概率性结果。

## Baseline 对比

```bash
ksearch test-evals --compare-with main --format json
ksearch test-evals --compare-with ./baseline-report.json --format json
```

`--compare-with` 接受 JSON report 路径，也接受包含 `tests/fixtures/evals/eval_baseline_report.json` 的 git ref。如果 baseline 不存在，运行会通过，并记录 baseline unavailable，这样当前报告可以成为第一份 CI artifact。

## CI 用法

发布 CI job 建议运行：

```bash
uv run ksearch test-evals --format json --output-path artifacts/eval-report.json
```

更严格的分支可以运行：

```bash
uv run ksearch test-evals --strict-judge --compare-with main --format json --output-path artifacts/eval-report.json
```
