import copy
import unittest
from unittest.mock import patch

from src.agents.tests.test_gateway import native, scripted_provider
from src.scheduler.agents_bridge import run
from src.scheduler.context import BudgetLedger
from src.scheduler.llm_gateway import LLMGateway


from src.agents.examples.fixture import ScriptedModel, make_context
import json


class ConsensusModel(ScriptedModel):
    """明确标记的3:1固定样例；所有角色引用同一份已有规格条款。"""
    def __call__(self, request, timeout=120):
        out = super().__call__(request, timeout)
        if request["step"] == "statement":
            if request["agent_id"] == "A3":
                out["position"] = "FOR"
                out["claim"] = "认可按用户流程交付，但身份契约和调用依赖必须在开发卡中明确，以集成测试检验技术前置。"
            out["source_refs"] = ["material_catalog:MAT-001"]
        return out


def consensus_sample():
    sample = make_context()
    sample["artifacts"]["material_catalog"]["data"]["items"][0]["source_refs"] = [
        "design_spec:CON-001", "design_spec:FEA-001", "design_spec:FEA-002"]
    return sample


def consensus_provider(aid, prompt, stage):
    return json.dumps(ConsensusModel()(json.loads(prompt)), ensure_ascii=False)


class MultiRoundTest(unittest.TestCase):
    def execute(self, budget=36, maximum=5, unresolved=False, consensus=False):
        ctx = native()
        if consensus:
            ctx.artifacts = consensus_sample()["artifacts"]
        ctx.ledger = BudgetLedger(global_limit=budget, per_stage_limit={"P3": budget})
        ctx.config["agents"]["max_rounds"] = maximum
        before = copy.deepcopy(ctx)
        gateway = LLMGateway(consensus_provider if consensus else scripted_provider)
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

    def test_three_round_minimum_with_isolation_and_quotes(self):
        result = self.execute(consensus=True)
        history = result.artifacts["discussion_history"]["data"]
        self.assertTrue(history["convergence"]["converged"])
        self.assertEqual(len(history["rounds"]), 3)
        self.assertEqual(result.budget_used, 36)
        from src.agents.rounds_contract import validate_rounds
        summaries = result.artifacts["discussion_minutes"]["data"]["rounds"]
        self.assertEqual(validate_rounds(summaries), [])
        self.assertEqual([r["round_index"] for r in summaries], [1, 2, 3])
        self.assertTrue(all(len(r["statements"]) == 4 for r in summaries))
        self.assertTrue(all(st["clauses"] for r in summaries for st in r["statements"]))
        from src.agents.agent_signals import validate_evidence
        for number, entry in enumerate(history["rounds"], 1):
            arts = entry["artifacts"]
            minutes = arts["discussion_minutes"]["data"]
            self.assertEqual(validate_evidence(minutes, arts["conflict_register"]["data"], True), [])
            self.assertTrue(all(q["round"] == number for q in minutes["qa"]))
            self.assertTrue(all(f"-{number}-" in s["id"] for s in minutes["statements"]))

    def test_unresolved_limit_requires_human(self):
        history = self.execute(budget=60, maximum=5, unresolved=True).artifacts["discussion_history"]["data"]
        self.assertEqual(len(history["rounds"]), 5)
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
            with patch("src.agents.evidence.ScriptedModel", ConsensusModel), patch("src.agents.evidence.conflict_sample", consensus_sample):
                acceptance = run_package(output, multiround=True)
            self.assertEqual(acceptance["status"], "passed")
            self.assertEqual(acceptance["fixture_attempts"], 36)
            self.assertEqual(verify_package(output), [])
            path = Path(output) / "discussion_history.json"
            history = json.loads(path.read_text(encoding="utf-8"))
            conflict = history["data"]["rounds"][0]["artifacts"]["conflict_register"]["data"]["conflicts"][0]
            conflict["extensions"]["original_quotes"][0]["quote"] = "tampered"
            path.write_text(json.dumps(history, ensure_ascii=False), encoding="utf-8")
            self.assertTrue(any("原话" in e for e in verify_package(output)))

    def test_contract_rejects_invalid_stance_duplicate_and_round(self):
        from src.agents.rounds_contract import validate_rounds
        rows = [{"round_index": 1, "statements": [
            {"agent_id": "A1", "stance": "accept", "clauses": []},
            {"agent_id": "A1", "stance": "FOR", "clauses": []}],
            "clauses": [], "conflicts": [], "similarity": 2}]
        errors = validate_rounds(rows)
        self.assertTrue(any("statements[1]: stance" in e for e in errors))
        self.assertTrue(any("agent_id" in e for e in errors))
        self.assertTrue(any("similarity" in e for e in errors))
        rows[0]["round_index"] = True
        self.assertTrue(any("round_index" in e for e in validate_rounds(rows)))

    def test_neutral_is_not_falsely_reported_as_revise(self):
        from src.agents.rounds_contract import build_round
        with self.assertRaisesRegex(ValueError, "NEUTRAL"):
            build_round({"round": 1, "statements": [{"agent_id": "A1", "position": "NEUTRAL"}]}, {}, {})

    def test_two_round_budget_does_not_pass_new_minimum(self):
        result = self.execute(budget=24)
        signal = result.artifacts["discussion_history"]["data"]["convergence"]
        self.assertFalse(signal["converged"])
        self.assertTrue(signal["requires_human"])
        self.assertEqual(result.budget_used, 24)

    def test_stable_two_two_is_not_consensus(self):
        result = self.execute(budget=60, maximum=5)
        history = result.artifacts["discussion_history"]["data"]
        self.assertEqual(len(history["rounds"]), 5)
        self.assertEqual(result.status, "need_human")
        self.assertFalse(history["convergence"]["converged"])
        self.assertEqual(history["convergence"]["D_decision"], "escalate")
        self.assertIn("discussion_unconverged", result.artifacts)

    def test_public_previous_round_and_no_private_leak(self):
        requests = []
        def provider(aid, prompt, stage):
            requests.append(json.loads(prompt))
            return consensus_provider(aid, prompt, stage)
        ctx = native()
        ctx.artifacts = consensus_sample()["artifacts"]
        ctx.ledger = BudgetLedger(global_limit=42, per_stage_limit={"P3": 42})
        result = run(ctx, LLMGateway(provider))
        self.assertEqual(result.status, "ok")
        for request in requests:
            user = json.loads(request["user"])
            if request["step"] != "statement":
                continue
            if user["round_index"] == 1:
                self.assertNotIn("previous_public", user)
            else:
                feedback = user["previous_public"]
                self.assertEqual(feedback["round_index"], user["round_index"] - 1)
                self.assertEqual(len(feedback["statements"]), 4)
                self.assertNotIn("source_refs", json.dumps(feedback))
                self.assertNotIn("visible_materials", json.dumps(feedback))

    def test_gate_recomputes_D_instead_of_trusting_cached_converged(self):
        from src.scheduler.gate_check import GateEnv, discussion_converged
        result = self.execute(budget=60)
        arts = copy.deepcopy(result.artifacts)
        arts["discussion_history"]["data"]["convergence"].update(converged=True, requires_human=False)
        arts["discussion_minutes"]["data"]["convergence"]["decision"]["decision"] = "converge"
        passed, detail = discussion_converged(GateEnv(artifacts=arts), {})
        self.assertFalse(passed)
        self.assertEqual(detail["decision"], "escalate")

    def test_runtime_uses_D_for_advance_and_budget_handoff(self):
        import tempfile
        from src.scheduler.context import RunConfig, make_artifact
        from src.scheduler.statemachine import Runtime
        for consensus in (True, False):
            with self.subTest(consensus=consensus), tempfile.TemporaryDirectory() as root:
                sample = consensus_sample() if consensus else make_context()
                spec = copy.deepcopy(sample["artifacts"]["design_spec"]["data"])
                spec["role_materials"] = sample["artifacts"]["material_catalog"]["data"]["items"]
                rt = Runtime.boot(RunConfig(run_id="D-RUNTIME", idea_text="offline contract audit", run_root=root, provider="real"))
                def provider(aid, prompt, stage):
                    if aid == "classifier" or not consensus:
                        return scripted_provider(aid, prompt, stage)
                    return consensus_provider(aid, prompt, stage)
                rt.set_provider(provider, name="offline-fixture")
                state = rt.load_or_init()
                state.phase = "P2"
                state.artifacts_index.update(rt.store.write_artifacts(state.run_id, {
                    "idea_card": make_artifact({"design_spec": spec}, state.run_id, "P1", "scheduler")}))
                rt.step(state)
                rt.step(state)
                self.assertEqual(state.phase, "P4" if consensus else "HUMAN_GATE")
                # 收敛在第 3 轮就停（36）；不收敛时会用掉 D 反馈那一轮（48），
                # 之后剩 6 < 8 才转人工——P3 预算 54 就是为这一轮留的。
                self.assertEqual(state.ledger.used_of("P3"), 36 if consensus else 48)
                decision = rt._all_artifacts(state)["discussion_minutes"]["data"]["convergence"]["decision"]
                self.assertEqual(decision["decision"], "converge" if consensus else "continue")
