"""判据层单测（D / O3）。

只测三件判据层的承诺，不测业务：
1. 缺证据时返回 None，不补 0、不假装判过；
2. 阈值边界对不对（warn/block 的分界、retry 的 >3、相似度的 0.85）；
3. 同一份输入重复判，结论必须一致（纯函数，无副作用）。

运行：python -m unittest tests.test_observability_signals -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from observability import signals as sig  # noqa: E402


def charged(stage: str, used: int) -> dict:
    return {
        "event_type": "budget.charged",
        "stage": stage,
        "budget_used": used,
        "event_id": f"EVT-{stage}-{used}",
    }


def task_event(kind: str, task_id: str) -> dict:
    return {"event_type": kind, "task_id": task_id, "stage": "P6"}


def statement(agent_id: str, quote: str) -> dict:
    return {"agent_id": agent_id, "quote": quote}


def stage_event(kind: str, stage: str, ts: str) -> dict:
    return {"event_type": kind, "stage": stage, "ts": ts}


class TestBudgetHeadroom(unittest.TestCase):
    """OBS-01：余量 < 20% 报 warn，<= 0 报 block，P7 免 warn。"""

    def test_missing_events_returns_none(self):
        """没有预算事件就是判不了，不能返回"余量充足"。"""
        self.assertIsNone(sig.budget_headroom([], {"global_limit": 30}))

    def test_healthy_budget_not_flagged(self):
        """20/30 余量 33%，不该报。"""
        self.assertIsNone(sig.budget_headroom([charged("P5", 20)], {"global_limit": 30}))

    def test_exhausted_budget_blocks(self):
        hit = sig.budget_headroom([charged("P5", 17)], {"global_limit": 17})
        self.assertIsNotNone(hit)
        self.assertEqual(hit["level"], sig.LEVEL_BLOCK)
        self.assertEqual(hit["headroom"], 0.0)

    def test_low_headroom_warns_below_threshold(self):
        hit = sig.budget_headroom([charged("P5", 16)], {"global_limit": 17})
        self.assertEqual(hit["level"], sig.LEVEL_WARN)

    def test_p7_is_exempt_from_warn(self):
        """P7 收尾阶段余量低是常态，只报 block、不报 warn。"""
        self.assertIsNone(sig.budget_headroom([charged("P7", 16)], {"global_limit": 17}))
        blocked = sig.budget_headroom([charged("P7", 17)], {"global_limit": 17})
        self.assertEqual(blocked["level"], sig.LEVEL_BLOCK)

    def test_zero_limit_is_block_not_division_error(self):
        hit = sig.budget_headroom([charged("P5", 0)], {"global_limit": 0})
        self.assertEqual(hit["level"], sig.LEVEL_BLOCK)


class TestTaskRetry(unittest.TestCase):
    """OBS-03：retry = 调用次数 - 1，> 3 才超限；要指得准，不连坐。"""

    def test_no_task_events_returns_empty(self):
        self.assertEqual(sig.task_retry([charged("P5", 3)]), [])

    def test_within_limit_not_flagged(self):
        events = [task_event("task.dispatched", "DEV-001")]
        events += [task_event("model.call", "DEV-001")] * 4  # retry = 3，刚好不超
        events.append(task_event("task.completed", "DEV-001"))
        self.assertEqual(sig.task_retry(events), [])

    def test_over_limit_flags_exact_task(self):
        events = [task_event("task.dispatched", "DEV-001")]
        events += [task_event("model.call", "DEV-001")] * 5  # retry = 4
        events += [task_event("task.dispatched", "DEV-002")]
        events += [task_event("model.call", "DEV-002")] * 3
        events.append(task_event("task.completed", "DEV-002"))
        hits = sig.task_retry(events)
        self.assertEqual([h["task_id"] for h in hits], ["DEV-001"])
        self.assertEqual(hits[0]["retry"], 4)

    def test_unfinished_task_still_settled(self):
        """校验器恒失败时卡永远不 completed，收尾也要结算，不能漏判。"""
        events = [task_event("task.dispatched", "DEV-009")]
        events += [task_event("model.call", "DEV-009")] * 5
        hits = sig.task_retry(events)
        self.assertEqual(hits[0]["state"], "unfinished")

    def test_calls_outside_dispatch_window_ignored(self):
        """没有 dispatched 打头的调用归不到卡上，跳过而不是硬算。"""
        events = [task_event("model.call", "DEV-003")] * 6
        self.assertEqual(sig.task_retry(events), [])


class TestStatementSimilarity(unittest.TestCase):
    """OBS-06：相似度超阈值判无效；无效 ≥ 2 才 warn，1 条只 info。"""

    def test_single_statement_cannot_be_similar(self):
        self.assertIsNone(sig.statement_similarity([statement("A1", "先做最小闭环")]))

    def test_distinct_statements_not_flagged(self):
        rows = [statement("A1", "先做最小闭环"), statement("A3", "复用开源消息组件更稳")]
        self.assertIsNone(sig.statement_similarity(rows))

    def test_one_duplicate_pair_already_warns(self):
        """一对发言雷同 = 两条发言无效，已经够 warn 门槛（yaml：单轮无效发言 ≥ 2）。

        也就是说 `info` 分支在「两两比较」口径下不可达：只要有一对命中就必然 ≥ 2 条。
        这是设计使然，不是漏测；若以后改成按「对数」计数，info 才会用得上。
        """
        rows = [statement("A1", "先做最小闭环"), statement("A2", "先做最小闭环")]
        hit = sig.statement_similarity(rows)
        self.assertEqual(hit["level"], sig.LEVEL_WARN)
        self.assertEqual(hit["invalid_count"], 2)

    def test_two_duplicate_pairs_warns(self):
        rows = [
            statement("A1", "先做最小闭环"),
            statement("A2", "复用开源组件"),
            statement("A3", "复用开源组件"),
            statement("A4", "先做最小闭环"),
        ]
        hit = sig.statement_similarity(rows)
        self.assertEqual(hit["level"], sig.LEVEL_WARN)
        self.assertEqual(len(hit["pairs"]), 2)

    def test_degraded_mode_is_reported(self):
        """没有 embedding 时要在结论里标明是降级口径，不能让人以为算的是向量余弦。"""
        hit = sig.statement_similarity(
            [statement("A1", "同一句话"), statement("A2", "同一句话")]
        )
        self.assertEqual(hit["similarity_mode"], "lexical_degraded")


class TestAgentSilence(unittest.TestCase):
    """OBS-07：连续 ≥ 2 轮没发言算沉默；轮数不够时不硬判。"""

    def test_single_round_cannot_be_silent(self):
        """只有 1 轮数据时，谈不上"连续 2 轮"，必须返回 None。"""
        rows = [statement("A1", "先做最小闭环"), statement("A4", "权限要隔离")]
        self.assertIsNone(sig.agent_silence(rows))

    def test_last_two_rounds_silent_is_flagged(self):
        rows = [
            {"agent_id": "A1", "round": 1, "quote": "范围收窄"},
            {"agent_id": "A4", "round": 1, "quote": "权限要隔离"},
            {"agent_id": "A1", "round": 2, "quote": "补一条检索约束"},
            {"agent_id": "A1", "round": 3, "quote": "再补一条归档约束"},
        ]
        hit = sig.agent_silence(rows, rounds=3)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["level"], sig.LEVEL_WARN)
        self.assertEqual(hit["silent"], {"A4": 2})

    def test_spoke_in_last_round_not_flagged(self):
        rows = [
            {"agent_id": "A1", "round": 1, "quote": "范围收窄"},
            {"agent_id": "A4", "round": 1, "quote": "权限要隔离"},
            {"agent_id": "A1", "round": 2, "quote": "补检索"},
            {"agent_id": "A1", "round": 3, "quote": "补归档"},
            {"agent_id": "A4", "round": 3, "quote": "最后补一句风险"},
        ]
        self.assertIsNone(sig.agent_silence(rows, rounds=3))

    def test_agent_never_spoke_counts_as_fully_silent(self):
        """全程没说话的角色按满轮计——这正是最该抓的那种"被忘在门外"。"""
        rows = [
            {"agent_id": "A1", "round": 1, "quote": "甲"},
            {"agent_id": "A1", "round": 2, "quote": "乙"},
            {"agent_id": "A1", "round": 3, "quote": "丙"},
            {"agent_id": "A5", "round": 1, "quote": "丁"},  # A5 只出现一次
        ]
        hit = sig.agent_silence(rows, rounds=3)
        self.assertEqual(hit["silent"]["A5"], 2)

    def test_empty_statements_return_none(self):
        self.assertIsNone(sig.agent_silence([]))


class TestStageDwell(unittest.TestCase):
    """OBS-02：dwell = exit - enter，超时 = dwell > 2 × p95；没有可用基线就按兜底上限，且标出来。"""

    def pair(self, stage: str, enter: str, exit_: str) -> list[dict]:
        return [stage_event("stage.enter", stage, enter), stage_event("stage.exit", stage, exit_)]

    def test_no_pairs_returns_none(self):
        """只有 enter 没有 exit（运行还没结束）时判不了，不能返回"没超时"。"""
        self.assertIsNone(sig.stage_dwell([stage_event("stage.enter", "P3", "2026-01-01T10:00:00+08:00")]))

    def test_orphan_exit_counted_not_guessed(self):
        """有 exit 没 enter 说明埋点缺了入点——计数报出来，不拿 0 当时长。"""
        stats = sig.stage_durations([stage_event("stage.exit", "P3", "2026-01-01T10:00:00+08:00")])
        self.assertEqual(stats["orphan_exits"], 1)
        self.assertEqual(stats["durations"], {})

    def test_unclosed_enter_counted(self):
        stats = sig.stage_durations(
            [
                stage_event("stage.enter", "P3", "2026-01-01T10:00:00+08:00"),
                stage_event("stage.enter", "P4", "2026-01-01T10:00:05+08:00"),
                stage_event("stage.exit", "P3", "2026-01-01T10:00:10+08:00"),
            ]
        )
        self.assertEqual(stats["unclosed"], 1)
        self.assertEqual(stats["durations"]["P3"], [10_000.0])

    def test_repeated_stage_pairs_fifo(self):
        """P5 被退回重进是常态：两次进出必须各配各的，不能把第一次的 enter 配给第二次的 exit。"""
        events = self.pair("P5", "2026-01-01T10:00:00+08:00", "2026-01-01T10:00:02+08:00")
        events += self.pair("P5", "2026-01-01T10:00:40+08:00", "2026-01-01T10:00:43+08:00")
        self.assertEqual(sig.stage_durations(events)["durations"]["P5"], [2000.0, 3000.0])

    def test_usable_baseline_doubles(self):
        """p95 = 1000ms、样本够 → 上限 2000ms；3000ms 超，1500ms 不超。"""
        baseline = {"P3": {"p95_ms": 1000, "samples": 12}}
        slow = sig.stage_dwell(self.pair("P3", "2026-01-01T10:00:00+08:00", "2026-01-01T10:00:03+08:00"), baseline)
        self.assertIsNotNone(slow)
        self.assertEqual(slow["basis"], "baseline_p95")
        self.assertEqual(slow["worst"]["limit_ms"], 2000.0)
        fine = sig.stage_dwell(self.pair("P3", "2026-01-01T10:00:00+08:00", "2026-01-01T10:00:01.5+08:00"), baseline)
        self.assertIsNone(fine)

    def test_zero_baseline_is_not_used(self):
        """p95 = 0 时 2×p95 还是 0，任何停留都会"超时"——这不是判据，是除法事故。
        这种情况必须退回兜底上限，并在结论里标 basis=fallback_ceiling。"""
        baseline = {"P3": {"p95_ms": 0, "samples": 34}}
        short = sig.stage_dwell(self.pair("P3", "2026-01-01T10:00:00+08:00", "2026-01-01T10:00:01+08:00"), baseline)
        self.assertIsNone(short)  # 1 秒的停留不该被 0 基线判成超时
        long_ = sig.stage_dwell(self.pair("P3", "2026-01-01T10:00:00+08:00", "2026-01-01T10:12:00+08:00"), baseline)
        self.assertEqual(long_["basis"], "fallback_ceiling")

    def test_yaml_unusable_status_is_respected(self):
        """signals.yaml 里标了 status=unusable 的阶段，判定层照办，不自己再算一遍。"""
        baseline = {"P3": {"p95_ms": 1000, "samples": 34, "status": "unusable"}}
        hit = sig.stage_dwell(self.pair("P3", "2026-01-01T10:00:00+08:00", "2026-01-01T10:12:00+08:00"), baseline)
        self.assertEqual(hit["basis"], "fallback_ceiling")
        self.assertEqual(hit["worst"]["limit_ms"], float(sig.FALLBACK_DWELL_CEILING_MS))

    def test_too_few_samples_is_not_a_baseline(self):
        baseline = {"P3": {"p95_ms": 1000, "samples": sig.MIN_BASELINE_SAMPLES - 1}}
        hit = sig.stage_dwell(self.pair("P3", "2026-01-01T10:00:00+08:00", "2026-01-01T10:12:00+08:00"), baseline)
        self.assertEqual(hit["basis"], "fallback_ceiling")

    def test_default_ceiling_is_ten_minutes(self):
        """没有基线、也没给阈值时，按 yaml 写的 10 分钟兜底；9 分 59 秒不报，10 分 1 秒报。"""
        just_under = sig.stage_dwell(self.pair("P3", "2026-01-01T10:00:00+08:00", "2026-01-01T10:09:59+08:00"))
        self.assertIsNone(just_under)
        over = sig.stage_dwell(self.pair("P3", "2026-01-01T10:00:00+08:00", "2026-01-01T10:10:01+08:00"))
        self.assertEqual(over["level"], sig.LEVEL_WARN)
        self.assertEqual(over["ts_resolution"], "millisecond")

    def test_only_hit_stage_is_reported(self):
        """P3 卡了 12 分钟，P1 正常——只报 P3，不连坐。"""
        events = self.pair("P1", "2026-01-01T09:59:00+08:00", "2026-01-01T09:59:02+08:00")
        events += self.pair("P3", "2026-01-01T10:00:00+08:00", "2026-01-01T10:12:00+08:00")
        hit = sig.stage_dwell(events)
        self.assertEqual([h["stage"] for h in hit["hits"]], ["P3"])

    def test_bad_ts_is_skipped_not_crashing(self):
        events = [
            stage_event("stage.enter", "P3", "not-a-time"),
            stage_event("stage.exit", "P3", "2026-01-01T10:00:00+08:00"),
            {"event_type": "stage.enter", "stage": "P3"},
        ]
        self.assertIsNone(sig.stage_dwell(events))

    def test_percentile_returns_a_real_sample(self):
        """最近秩法不插值：结果必须是样本里出现过的值，能指着说"这是哪次运行的数"。"""
        samples = [0, 0, 0, 0, 1000]
        self.assertIn(sig.percentile(samples, 0.95), samples)
        self.assertEqual(sig.percentile([], 0.95), None)
        self.assertEqual(sig.percentile([7], 0.95), 7)

    def test_stage_dwell_is_repeatable(self):
        events = self.pair("P3", "2026-01-01T10:00:00+08:00", "2026-01-01T10:12:00+08:00")
        first = sig.stage_dwell(events)
        for _ in range(3):
            self.assertEqual(sig.stage_dwell(events)["worst"]["dwell_ms"], first["worst"]["dwell_ms"])


class TestSnapshot(unittest.TestCase):
    """三条判据一起跑：干净的输入必须一条都不报。"""

    def test_clean_run_yields_no_signal(self):
        self.assertEqual(
            sig.snapshot([charged("P5", 5)], {"global_limit": 30}, [statement("A1", "甲")]), {}
        )

    def test_pure_function_is_repeatable(self):
        events = [charged("P5", 16)]
        ledger = {"global_limit": 17}
        first = sig.budget_headroom(events, ledger)
        for _ in range(5):
            self.assertEqual(sig.budget_headroom(events, ledger)["headroom"], first["headroom"])

    def test_snapshot_carries_dwell(self):
        """OBS-02 要真的接进统一入口，否则故障注入的误报检查看不见它。"""
        events = [
            stage_event("stage.enter", "P3", "2026-01-01T10:00:00+08:00"),
            stage_event("stage.exit", "P3", "2026-01-01T10:12:00+08:00"),
        ]
        snap = sig.snapshot(events, {"global_limit": 30}, [])
        self.assertIn("OBS-02", snap)
        self.assertEqual(snap["OBS-02"]["worst"]["stage"], "P3")


if __name__ == "__main__":
    unittest.main()
