# 编排计划 · A2-FLOW-TODO

- run_id：`20261210-160419-todo-cli-full`
- 任务数：6　波次数：5　最大并行度：2　并行收益：1.09
- 关键路径：A1 → A2 → A3 → A4 → A6

## 波次表

| 波次 | 可并行任务 | 角色 | 依赖 | 产出 |
|---|---|---|---|---|
| W1 | A1 | analyst | — | analysis.md |
| W2 | A2 | architect | A1 | architecture.md |
| W3 | A3 | coder | A2 | todo.py |
| W4 | A4 | test-engineer | A3 | test_T4.py |
| W4 | A5 | reviewer | A3 | README.md |
| W5 | A6 | delivery | A4, A5 | DELIVERY.md |

## 依赖图

```mermaid
flowchart LR
    A1["A1 analyst"]
    A2["A2 architect"]
    A3["A3 coder"]
    A4["A4 test-engineer"]
    A5["A5 reviewer"]
    A6["A6 delivery"]
    A1 --> A2
    A2 --> A3
    A3 --> A4
    A3 --> A5
    A4 --> A6
    A5 --> A6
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
