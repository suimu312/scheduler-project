# 编排计划 · A2-EXT-WORDCOUNT

- run_id：`20261212-184228-wordcount-cli`
- 任务数：3　波次数：2　最大并行度：2　并行收益：1.2
- 关键路径：T1 → T2

## 波次表

| 波次 | 可并行任务 | 角色 | 依赖 | 产出 |
|---|---|---|---|---|
| W1 | T1 | dev | — | wordcount.py |
| W2 | T2 | qa | T1 | test_wordcount.py |
| W2 | T3 | reviewer | T1 | README.md |

## 依赖图

```mermaid
flowchart LR
    T1["T1 dev"]
    T2["T2 qa"]
    T3["T3 reviewer"]
    T1 --> T2
    T1 --> T3
```

## 调度策略

```json
{
  "max_retry": 1,
  "retry_backoff_s": 0.0,
  "retry_backoff_max_s": 60,
  "timeout_s": 900,
  "max_parallel": 4,
  "on_failure": "continue",
  "human_gates": [],
  "final_gate": false
}
```
