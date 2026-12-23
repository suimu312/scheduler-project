# 线上评测报告（Agent 评测流程 7 步）

线上评测：12 条 trace → 采样 12 → 评估 84 次（bad 0）→ 归因 0 条 → 回归集 0 条；上线结论 回归集为空，无需回归验证（vacuous pass）

## 流程与产物

1. 采集 traces → `events.jsonl`（含多轮 history）
2. 筛选采样 → `trace-sample.json`（高价值强制保留）
3. 评测任务 → 评估器包（规则 / LLM-as-Judge / 小模型）
4. 收集 bad case → 评测结果清单
5. 出错归因 → `attribution-report.json/.md`
6. 沉淀回归 → `regression/cases.jsonl`（内容指纹去重）
7. 回归门禁 → 通过才允许上线

## 采样

- trace 总数：12，采样：12
- 比例：20%，seed：42
- 高价值：4 条

## 评估器

- 评估次数：84，bad：0，不适用：72
- 评估方式：{'rule': 48, 'llm_judge': 24, 'small_model': 12}

## 归因

无 bad case，无需归因

## 回归门禁

- 结论：回归集为空，无需回归验证（vacuous pass）
- 上线判定：通过
