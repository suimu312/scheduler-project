# 评分敏感性实验报告

> 结论：同一套判分代码，注入不同缺陷后北极星分数从 1.0 一路降到 0.61，
> 档位从 `excellent` 变到 `blocked`。**分数是算出来的，不是写死的。**

## 判分链路（回顾）

信号抽取 → 三层指标加权 → 按阶段权重汇总北极星 → 严重错误单独扣分 + 一票否决。
评测只读产物，不调用模型。详见 `src/evaluation.py` 与 `outputs/*/evaluation-report.md`。

## 为什么平时看到的都是 1.0

流水线 S06 测试不过就停下，只有全绿的运行才会走到 S09 评测并留下报告，
于是 evaluation-report 里恒为 1.0 —— 这是幸存者偏差，不是判分写死。
本脚本人工构造「带缺陷但仍能评测」的产物，把这个偏差打破。

## 对照表

| 场景 | 北极星 | 档位 | 闸门 | 严重错误 | 技术 | 业务 | 体验 |
|---|---:|---|---|---:|---:|---:|---:|
| 全绿基线 | 1.0 | excellent | 通过 | — | 1.0 | 1.0 | 1.0 |
| 轻微返工（重试1） | 0.955 | excellent | 通过 | — | 1.0 | 0.925 | 0.775 |
| 中等返工（重试3+人工2） | 0.85 | pass | 通过 | — | 1.0 | 0.65 | 0.55 |
| 严重返工（重试6+人工4） | 0.85 | pass | 通过 | — | 1.0 | 0.65 | 0.55 |
| 单元测试失败 | 0.7 | blocked | 否决 | TEST_SUITE_FAILED,UNIT_TEST_FAILED | 1.0 | 1.0 | 1.0 |
| 业务验收未完成 | 0.795 | blocked | 否决 | BUSINESS_INCOMPLETE | 1.0 | 1.0 | 0.45 |
| 核心产物缺失 | 0.61 | blocked | 否决 | MODULE_TEST_MISMATCH,CORE_FILE_MISSING | 1.0 | 0.7 | 1.0 |
| 集成发现产物缺失 | 0.85 | blocked | 否决 | ARTIFACT_MISSING | 1.0 | 1.0 | 1.0 |
| 任务仅产出骨架 | 0.7617 | blocked | 否决 | FUNCTIONAL_INCOMPLETE | 0.8529 | 1.0 | 1.0 |
| 接口一致性未全过 | 0.805 | blocked | 否决 | INTERFACE_MISMATCH | 0.925 | 1.0 | 1.0 |
| 干净环境复验失败 | 0.6735 | blocked | 否决 | CLEAN_ENV_FAILED | 0.7059 | 1.0 | 1.0 |

## 复现方式

```bash
python tools/demo_score_sensitivity.py
# 单独核对某个场景（以全绿基线为例）：
python src/evaluation.py --output-dir outputs/score-sensitivity-demo/cases/01-baseline
```

每个场景的完整产物快照在 `cases/<场景>/`，可直接改字段再次实验。
