import copy
import unittest
from unittest.mock import patch

from src.agents.tests.test_gateway import native, scripted_provider
from src.scheduler.agents_bridge import run
from src.scheduler.context import BudgetLedger
from src.scheduler.llm_gateway import LLMGateway


class MultiRoundTest(unittest.TestCase):
    def execute(self, budget=36, maximum=3, unresolved=False):
        ctx = native()
        ctx.ledger = BudgetLedger(global_limit=budget, per_stage_limit={"P3": budget})
        ctx.config["agents"]["max_rounds"] = maximum
        before = copy.deepcopy(ctx)
        gateway = LLMGateway(scripted_provider)
        if unresolved:
            from src.scheduler.agents_bridge import finalize_register
            def pending(minutes, registered):
                value = finalize_register(minutes, registered)
                for conflict in value["conflicts"]:
                    conflict["status"] = "open"
                value["open_count"] = len(value["conflicts"])
                value["escalated_ids"] = []
                return value
            with patch("src.scheduler.agents_bridge.finalize_register", side_effect=pending):
                result = run(ctx, gateway)
        else:
            result = run(ctx, gateway)
        self.assertEqual(ctx, before)
        self.assertLessEqual(gateway.calls, budget)
        return result

    def test_two_round_convergence_with_isolation_and_quotes(self):
        result = self.execute()
        history = result.artifacts["discussion_history"]["data"]
        self.assertTrue(history["convergence"]["converged"])
        self.assertEqual(len(history["rounds"]), 2)
        self.assertEqual(result.budget_used, 24)
        from src.agents.agent_signals import validate_evidence
        for number, entry in enumerate(history["rounds"], 1):
            arts = entry["artifacts"]
            minutes = arts["discussion_minutes"]["data"]
            self.assertEqual(validate_evidence(minutes, arts["conflict_register"]["data"], True), [])
            self.assertTrue(all(q["round"] == number for q in minutes["qa"]))
            self.assertTrue(all(f"-{number}-" in s["id"] for s in minutes["statements"]))

    def test_unresolved_limit_requires_human(self):
        history = self.execute(unresolved=True).artifacts["discussion_history"]["data"]
        self.assertEqual(len(history["rounds"]), 3)
        self.assertFalse(history["convergence"]["converged"])
        self.assertTrue(history["convergence"]["requires_human"])

    def test_budget_cannot_be_mistaken_for_convergence(self):
        history = self.execute(budget=12).artifacts["discussion_history"]["data"]
        self.assertFalse(history["convergence"]["converged"])
        self.assertTrue(history["convergence"]["requires_human"])
        from src.scheduler.gate_check import no_open_conflict, has_escalated_conflict
        class Env:
            def data(self, name):
                return history if name == "discussion_history" else {"open_count": 0}
        self.assertFalse(no_open_conflict(Env(), {})[0])
        self.assertTrue(has_escalated_conflict(Env(), {})[0])

    def test_round_limit_is_configurable(self):
        history = self.execute(budget=48, maximum=4, unresolved=True).artifacts["discussion_history"]["data"]
        self.assertEqual(len(history["rounds"]), 4)

    def test_multiround_export_and_tamper_detection(self):
        import json
        import tempfile
        from pathlib import Path
        from src.agents.evidence import run_package, verify_package
        with tempfile.TemporaryDirectory() as output:
            acceptance = run_package(output, multiround=True)
            self.assertEqual(acceptance["status"], "passed")
            self.assertEqual(acceptance["fixture_attempts"], 24)
            self.assertEqual(verify_package(output), [])
            path = Path(output) / "discussion_history.json"
            history = json.loads(path.read_text(encoding="utf-8"))
            conflict = history["data"]["rounds"][0]["artifacts"]["conflict_register"]["data"]["conflicts"][0]
            conflict["extensions"]["original_quotes"][0]["quote"] = "tampered"
            path.write_text(json.dumps(history, ensure_ascii=False), encoding="utf-8")
            self.assertTrue(any("原话" in e for e in verify_package(output)))
