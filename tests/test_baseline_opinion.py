"""F：P7 意见处理表必须取自 D 的 review_sheet，而不是自己按人审理由造一份。"""

from __future__ import annotations

import unittest

from src.baseline_mgr import stage


class _Ctx:
    def __init__(self, review=None, decisions=None):
        self._review = review or {}
        self.human_decisions = decisions or []

    def artifact_data(self, name: str):
        return self._review if name == "review_sheet" else {}


class OpinionHandlingTest(unittest.TestCase):
    def test_uses_review_sheet_opinion_handling(self):
        opinions = [{"id": "R-001", "verdict": "REJECTED", "problem": "方案与产物不符"}]
        ctx = _Ctx({"opinion_handling": opinions}, [{"action": "sign", "reason": "同意"}])
        self.assertEqual(stage.resolve_opinion_handling(ctx), opinions)

    def test_empty_review_sheet_list_is_kept_empty(self):
        """review_sheet 明确给了空表，就不该回退去造一条签字意见。"""
        ctx = _Ctx({"opinion_handling": []}, [{"action": "sign", "reason": "同意"}])
        self.assertEqual(stage.resolve_opinion_handling(ctx), [])

    def test_legacy_run_without_field_falls_back_to_decision(self):
        ctx = _Ctx({"scores": {}}, [{"action": "sign", "reason": "同意", "decision_id": "D-9"}])
        result = stage.resolve_opinion_handling(ctx)
        self.assertEqual(len(result["opinions"]), 1)
        self.assertEqual(result["opinions"][0]["opinion_id"], "D-9")


if __name__ == "__main__":
    unittest.main()
