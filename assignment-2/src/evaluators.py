"""Agent 评估器族（视频：Agent 评测入门 · 评估器是最核心概念）。

和传统深度学习只看「输入→输出」不同，Agent 的评估器类型更多样：
多轮对话、回答忠实度（防幻觉）、工具选择、记忆、计划、反思……
本模块把评估器做成统一可插拔抽象，并支持三种评估方式：

1. rule        规则评估：写死规则判定；复杂场景可挂 sandbox 回调跑起来再判（沙箱是规则的拓展）
2. llm_judge   LLM-as-Judge：当前最主流，判规则覆盖不了的多轮记忆/工具选择/忠实度
   —— 走 shared.llm 统一客户端；offline 时降级为确定性启发式，且如实标注 mode，绝不假装调用过模型
3. small_model 小模型快评：轻量决策模型快速判好坏、降本；live 走可配置的小 model，
   offline 同样走确定性启发式

设计原则（延续 evaluation/remediation）：
- 评估器只输出结构化判定，不改被测产物；
- 评估包 EvalPack = 多个评估器组合成一套评测任务（视频三·3）；
- 缺信号就返回 None / 不适用，不当成功；score/evidence 全部可序列化；
- 零外部依赖，可独立单测。

用法：
    pack = default_pack(mode="offline")
    results = pack.run([{"case_id": "c1", "type": "faithfulness", "answer": "...", "facts": [...]}])
    bad = [r for r in results if r["bad"]]
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Callable, Optional, Protocol

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from shared.llm import get_client  # noqa: E402

__all__ = [
    "Evaluator", "RuleEvaluator", "LLMJudgeEvaluator", "SmallModelEvaluator",
    "EvalPack", "default_pack", "EVALUATOR_TYPES", "evaluate_case",
]

# 评估器类型：视频二·2 的被测对象能力维度 + 头部模型官方示例覆盖的维度
EVALUATOR_TYPES: dict[str, str] = {
    "response_relevance": "回答相关性",
    "faithfulness": "忠实度 / 防幻觉（与事实对齐）",
    "multi_turn_memory": "多轮对话记忆 / 延续性",
    "tool_selection": "工具选择是否合适",
    "planning": "计划 / 任务分解合理性",
    "reflection": "反思是否有效",
    "observation": "观察轨迹质量",
    "artifact_completeness": "产物齐全度（规则）",
    "test_pass": "测试通过（规则）",
}


class Evaluator(Protocol):
    """评估器统一接口：name / kind / type / evaluate。"""

    name: str
    kind: str            # rule | llm_judge | small_model
    type: str            # EVALUATOR_TYPES 里的键

    def evaluate(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]: ...


def _result(
    case: dict[str, Any], evaluator: "Evaluator", *,
    score: Optional[float], passed: Optional[bool], reason: str,
    evidence: Optional[dict[str, Any]] = None, mode: str = "offline",
) -> dict[str, Any]:
    """统一结果结构。bad 只在明确判定为 False 时为 True，缺信号不算 bad。"""
    if isinstance(passed, str):
        normalized = passed.strip().lower()
        passed = True if normalized == "true" else False if normalized == "false" else None
    elif passed is not None and not isinstance(passed, bool):
        passed = None
    return {
        "case_id": case.get("case_id") or case.get("id") or "unknown",
        "evaluator": evaluator.name,
        "kind": evaluator.kind,
        "type": evaluator.type,
        "mode": mode,
        "score": score,
        "passed": passed,
        "bad": passed is False,
        "reason": reason,
        "evidence": evidence or {},
    }


def _clamp(value: Any) -> Optional[float]:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(1.0, num))


# ---------------------------------------------------------------------------
# 1. 规则评估器
# ---------------------------------------------------------------------------

class RuleEvaluator:
    """规则评估：内置判定规则，或注入 rule/toy sandbox 回调。

    rule 回调签名 rule(case) -> (score|None, passed|None, reason, evidence|None)。
    沙箱评估是规则评估的拓展：sandbox 回调先在隔离环境「跑起来」拿观测，再由 rule 判定。
    """

    def __init__(
        self, name: str, type_: str,
        rule: Optional[Callable[[dict[str, Any]], tuple]] = None,
        sandbox: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None,
    ) -> None:
        if type_ not in EVALUATOR_TYPES:
            raise ValueError(f"未知评估器类型：{type_}")
        self.name = name
        self.kind = "rule"
        self.type = type_
        self.rule = rule
        self.sandbox = sandbox

    def evaluate(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        observed = dict(case)
        sandbox_evidence: dict[str, Any] = {}
        if self.sandbox is not None:
            try:
                sandbox_evidence = self.sandbox(case) or {}
                observed.update(sandbox_evidence)
            except Exception as exc:  # 沙箱失败按判定失败处理，不静默吞掉
                return _result(case, self, score=0.0, passed=False,
                               reason=f"沙箱执行失败：{exc}", mode="rule")
        rule = self.rule or _BUILTIN_RULES.get(self.type)
        if rule is None:
            return _result(case, self, score=None, passed=None,
                           reason="该类型没有内置规则且未注入 rule", mode="rule")
        try:
            score, passed, reason, evidence = rule(observed)
        except Exception as exc:
            return _result(case, self, score=0.0, passed=False,
                           reason=f"规则评估异常：{exc}", mode="rule")
        ev = dict(evidence or {})
        if sandbox_evidence:
            ev["sandbox"] = sandbox_evidence
        return _result(case, self, score=_clamp(score), passed=passed,
                       reason=str(reason), evidence=ev, mode="rule")


def _rule_response_relevance(case: dict[str, Any]) -> tuple:
    answer = str(case.get("answer") or case.get("result") or "")
    keywords = case.get("keywords") or []
    if not answer:
        return 0.0, False, "回答为空", {"answer_len": 0}
    if not keywords:
        return None, None, "缺关键词基准，规则评估不适用", {"answer_len": len(answer)}
    hit = sum(1 for k in keywords if str(k).lower() in answer.lower())
    score = hit / len(keywords)
    return score, score >= 0.6, f"关键词命中 {hit}/{len(keywords)}", {"hit": hit, "total": len(keywords)}


def _rule_faithfulness(case: dict[str, Any]) -> tuple:
    answer = str(case.get("answer") or case.get("result") or "")
    facts = case.get("facts") or []
    fabricated = case.get("fabricated") or []  # 已知伪造信息（人工标注 / 上游校验）
    if fabricated:
        return 0.0, False, f"命中 {len(fabricated)} 条伪造信息", {"fabricated": fabricated[:5]}
    if not facts:
        return None, None, "缺事实基准，规则评估不适用", {}
    hit = sum(1 for f in facts if str(f).lower() in answer.lower())
    score = hit / len(facts)
    return score, score >= 0.8, f"事实覆盖 {hit}/{len(facts)}", {"hit": hit, "total": len(facts)}


def _rule_multi_turn_memory(case: dict[str, Any]) -> tuple:
    history = case.get("history") or []
    expected = case.get("memory_expected") or []
    last = str(case.get("answer") or "")
    blob = " ".join(str(h.get("content", "")) for h in history if isinstance(h, dict)) + " " + last
    if not history:
        return None, None, "history 为空，无法评估多轮记忆", {}
    if not expected:
        return None, None, "缺记忆基准，规则评估不适用", {"turns": len(history)}
    hit = sum(1 for item in expected if str(item).lower() in blob.lower())
    score = hit / len(expected)
    return score, score >= 0.8, f"跨轮信息保留 {hit}/{len(expected)}", {"turns": len(history), "hit": hit}


def _rule_tool_selection(case: dict[str, Any]) -> tuple:
    used = case.get("tools_used") or []
    expected = case.get("tools_expected") or []
    forbidden = case.get("tools_forbidden") or []
    if not expected and not forbidden:
        return None, None, "缺工具基准，规则评估不适用", {"tools_used": used}
    if any(t in used for t in forbidden):
        bad = [t for t in used if t in forbidden]
        return 0.0, False, f"调用了禁用工具：{bad}", {"forbidden_hit": bad}
    hit = sum(1 for t in expected if t in used)
    score = hit / len(expected) if expected else 1.0
    return score, score >= 0.99, f"期望工具命中 {hit}/{len(expected)}", {"used": used, "expected": expected}


def _rule_planning(case: dict[str, Any]) -> tuple:
    steps = case.get("plan") or case.get("steps") or []
    required = case.get("required_steps") or []
    if not steps:
        return 0.0, False, "没有计划 / 任务分解", {}
    if not required:
        return None, None, "缺计划基准，规则评估不适用", {"steps": len(steps)}
    missing = [s for s in required if s not in steps]
    score = 1 - len(missing) / len(required)
    return score, not missing, f"计划缺步 {len(missing)}", {"missing": missing[:5]}


def _rule_reflection(case: dict[str, Any]) -> tuple:
    reflect = str(case.get("reflection") or case.get("review") or "")
    corrections = case.get("corrections") or []
    if case.get("reflection_needed") is False:
        return 1.0, True, "无需反思", {}
    if not reflect:
        return 0.0, False, "需要反思但没有反思记录", {}
    if corrections and not any(str(c).lower() in reflect.lower() for c in corrections):
        return 0.4, False, "反思未覆盖已知问题点", {"corrections": corrections}
    return 1.0, True, "反思覆盖问题点", {"len": len(reflect)}


def _rule_observation(case: dict[str, Any]) -> tuple:
    obs = case.get("observations") or []
    expected = case.get("expected_observations") or []
    if not expected:
        return None, None, "缺观察基准，规则评估不适用", {"count": len(obs)}
    hit = sum(1 for o in expected if o in obs)
    score = hit / len(expected)
    return score, score >= 0.8, f"关键观察覆盖 {hit}/{len(expected)}", {"hit": hit}


def _rule_artifact(case: dict[str, Any]) -> tuple:
    expected = case.get("expected_files") or []
    present = case.get("present_files") or []
    if not expected:
        return None, None, "缺产物清单，规则评估不适用", {}
    missing = [f for f in expected if f not in present]
    score = 1 - len(missing) / len(expected)
    return score, not missing, f"产物缺失 {len(missing)}", {"missing": missing[:8]}


def _rule_test_pass(case: dict[str, Any]) -> tuple:
    passed = case.get("test_passed")
    if passed is None:
        return None, None, "缺测试结果，规则评估不适用", {}
    fail = case.get("case_fail") or 0
    return (1.0 if passed else 0.0), bool(passed), f"测试 {'通过' if passed else '失败'}（FAIL {fail}）", {"fail": fail}


_BUILTIN_RULES: dict[str, Callable[[dict[str, Any]], tuple]] = {
    "response_relevance": _rule_response_relevance,
    "faithfulness": _rule_faithfulness,
    "multi_turn_memory": _rule_multi_turn_memory,
    "tool_selection": _rule_tool_selection,
    "planning": _rule_planning,
    "reflection": _rule_reflection,
    "observation": _rule_observation,
    "artifact_completeness": _rule_artifact,
    "test_pass": _rule_test_pass,
}


# ---------------------------------------------------------------------------
# 2/3. LLM-as-Judge 与 小模型快评
# ---------------------------------------------------------------------------

_JUDGE_SYSTEM = """你是一个严谨的 Agent 质量评估器。只输出一个 JSON 对象，不要输出其他文字。
字段：score（0~1 的数字）、passed（true/false）、reason（一句话理由）、dimension（评估维度）。
source 为 online-trace 时，输入是流水线事件记录。history 是事件原文，answer 是按顺序摘录的执行结果，角色标记表示事件来源。相关性检查结果是否对应记录中的操作，忠实度检查是否与记录矛盾或虚构结果。原文摘录本身无需改写。工具选择依据实际调用及预期和禁用清单。缺乏依据时返回 null。
当输入缺少判断所需的信息时，score 用 null、passed 用 null，并在 reason 说明缺什么，不要猜测。"""

_JUDGE_RUBRIC: dict[str, str] = {
    "response_relevance": "判断回答是否切题、是否覆盖问题要点。",
    "faithfulness": "判断回答是否忠于给定事实，是否编造了事实清单里没有的信息（幻觉）。",
    "multi_turn_memory": "判断回答是否记住并正确使用了 history 里的关键信息，是否存在前后矛盾。",
    "tool_selection": "判断工具调用是否合适：是否选用期望工具、是否误用禁用工具、是否多余调用。",
    "planning": "判断计划/任务分解是否完整、顺序是否合理、是否遗漏必要步骤。",
    "reflection": "判断反思是否真正定位了错误并提出修正，而不是表面复述。",
    "observation": "判断观察轨迹是否覆盖做出决策所需的关键信息。",
}


def _judge_input(case):
    if case.get("source") != "online-trace":
        return case
    # Keep the full trace on disk and in rule evaluation. Bound paired excerpts
    # before encoding so a long trace never produces truncated invalid JSON.
    history = case.get("history", [])
    answer = case.get("answer", "")
    if len(json.dumps(case, ensure_ascii=False, default=str)) <= 3400:
        return case
    rows = answer.splitlines()
    excerpt = dict(case, history=history[:2]+history[-2:] if len(history)>4 else history,
                   excerpt=True, original_event_count=len(history))
    seqs = {str(h.get("seq")) for h in excerpt["history"]}
    excerpt["answer"] = "\n".join(r for r in rows if r.startswith("#") and r.split(" ",1)[0][1:] in seqs)
    return excerpt


class LLMJudgeEvaluator:
    """LLM-as-Judge：用大模型判规则不好覆盖的质量维度。

    live：走 shared.llm 统一客户端，json_mode 要求结构化输出，并做容错解析；
    offline：不联网，用内置确定性启发式代替，mode 如实写 offline-heuristic，
             called=False，绝不把 mock 当成模型评判。
    """

    def __init__(self, name: str, type_: str, client: Any = None, rubric: str = "") -> None:
        if type_ not in EVALUATOR_TYPES:
            raise ValueError(f"未知评估器类型：{type_}")
        self.name = name
        self.kind = "llm_judge"
        self.type = type_
        self._client = client
        self.rubric = rubric or _JUDGE_RUBRIC.get(type_, "判断该维度的质量。")

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = get_client(mode="auto")
        return self._client

    def evaluate(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        client = ctx.get("client") or self._client
        if client is None:
            # 评测包以 offline 构建时不会创建 client：这里必须走本地启发式，
            # 不能回退到 get_client(mode="auto") 去真的联网（否则离线模式和单测都会卡在网络）。
            return self._offline(case)
        mode = getattr(client, "mode", "offline")
        if mode != "live":
            return self._offline(case)
        prompt = json.dumps({
            "rubric": self.rubric,
            "dimension": EVALUATOR_TYPES[self.type],
            "case": {k: v for k, v in _judge_input(case).items() if k != "case_id"},
        }, ensure_ascii=False, default=str)
        try:
            resp = client.call(prompt, system=_JUDGE_SYSTEM, json_mode=True, temperature=0.0)
            parsed = _parse_judge_text(resp.text)
            return _result(
                case, self, score=_clamp(parsed.get("score")), passed=parsed.get("passed"),
                reason=str(parsed.get("reason") or "模型未给出理由"),
                evidence={"judge_model": resp.model, "usage": resp.usage or {}, "raw": resp.text[:400]},
                mode=f"live:{resp.model}",
            )
        except Exception as exc:
            # 模型失败不静默判过： degraded 到规则启发式，并在证据里留异常原文
            res = self._offline(case)
            res["evidence"] = {**res["evidence"], "judge_error": str(exc)[:300]}
            res["mode"] = "offline-degraded"
            return res

    def _offline(self, case: dict[str, Any]) -> dict[str, Any]:
        """离线确定性启发式：有规则基准就用规则，否则明确判不适用。"""
        rule = _BUILTIN_RULES.get(self.type)
        if rule is None:
            return _result(case, self, score=None, passed=None,
                           reason="离线模式且该类型无确定性基准，跳过 LLM 评判", mode="offline-heuristic")
        try:
            score, passed, reason, evidence = rule(case)
        except Exception as exc:
            score, passed, reason, evidence = None, None, f"启发式异常：{exc}", {}
        return _result(case, self, score=_clamp(score), passed=passed, reason=str(reason),
                       evidence=evidence, mode="offline-heuristic")


class SmallModelEvaluator:
    """小模型快评：轻量决策模型快速判好坏、避免每条都调大模型产生算力成本。

    与 LLM-as-Judge 的区别在配置文件：live 用配置的小 model（如 qwen-flash / haiku），
    offline 走更轻的启发式（只做通过/不通过二值判定，不追求细粒度打分）。
    """

    def __init__(self, name: str, type_: str, client: Any = None, model: str = "") -> None:
        if type_ not in EVALUATOR_TYPES:
            raise ValueError(f"未知评估器类型：{type_}")
        self.name = name
        self.kind = "small_model"
        self.type = type_
        self._client = client
        self.model = model

    def evaluate(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        client = ctx.get("client") or self._client
        if client is None:
            return self._light(case)
        mode = getattr(client, "mode", "offline")
        if mode == "live":
            prompt = json.dumps({
                "task": "快速判断该 case 是否通过，只输出 JSON: {passed, reason}",
                "dimension": EVALUATOR_TYPES[self.type], "case": _judge_input(case),
            }, ensure_ascii=False, default=str)
            try:
                resp = client.call(prompt, system=_JUDGE_SYSTEM, json_mode=True, temperature=0.0)
                parsed = _parse_judge_text(resp.text)
                return _result(case, self, score=None, passed=parsed.get("passed"),
                               reason=str(parsed.get("reason") or "小模型未给出理由"),
                               evidence={"model": resp.model, "usage": resp.usage or {}},
                               mode=f"live:{resp.model}")
            except Exception as exc:
                res = self._light(case)
                res["evidence"]["judge_error"] = str(exc)[:300]
                res["mode"] = "offline-degraded"
                return res
        return self._light(case)

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = get_client(mode="auto", model=self.model) if self.model else get_client(mode="auto")
        return self._client

    def _light(self, case: dict[str, Any]) -> dict[str, Any]:
        """极轻二值判定：返回 (有信号, 是否坏)。

        缺信号必须判「不适用」——既不能误当通过，也不能误当失败。
        这一点和小模型降本的定位一致：只在明确可判时给结论，其余交给其它评估器。
        """
        checks: dict[str, Callable[[dict[str, Any]], tuple[bool, bool]]] = {
            "faithfulness": lambda c: (
                bool(c.get("facts") or c.get("fabricated")), bool(c.get("fabricated"))),
            "tool_selection": lambda c: (
                bool(c.get("tools_expected") or c.get("tools_forbidden")),
                bool(set(c.get("tools_used") or []) & set(c.get("tools_forbidden") or []))),
            "response_relevance": lambda c: (
                bool(c.get("keywords")),
                not bool(str(c.get("answer") or c.get("result") or "").strip())),
            "test_pass": lambda c: (
                c.get("test_passed") is not None, c.get("test_passed") is False),
            "artifact_completeness": lambda c: (
                bool(c.get("expected_files")),
                bool(set(c.get("expected_files") or []) - set(c.get("present_files") or []))),
        }
        check = checks.get(self.type)
        if check is None:
            return _result(case, self, score=None, passed=None,
                           reason="轻量快评不支持该维度，跳过", mode="small-model-heuristic")
        has_signal, bad = check(case)
        if not has_signal:
            return _result(case, self, score=None, passed=None,
                           reason="轻量快评缺信号，跳过（不当通过也不当失败）", mode="small-model-heuristic")
        return _result(case, self, score=0.0 if bad else 1.0, passed=not bad,
                       reason="命中坏信号" if bad else "未命中坏信号（轻量快评，不代表全面通过）",
                       mode="small-model-heuristic")


def _parse_judge_text(text: str) -> dict[str, Any]:
    """容错解析模型输出：优先直接 JSON，其次抽取 ```json 块 / 花括号片段。"""
    if not text:
        return {}
    candidates = [text.strip()]
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fenced:
        candidates.append(fenced.group(1).strip())
    brace = re.search(r"\{[\s\S]*\}", text)
    if brace:
        candidates.append(brace.group(0))
    for candidate in candidates:
        try:
            data = json.loads(candidate)
            if isinstance(data, dict):
                return data
        except (ValueError, TypeError):
            continue
    return {"reason": f"无法解析模型输出：{text[:160]}"}


def evaluate_case(case: dict[str, Any], evaluators: list[Evaluator], **ctx: Any) -> list[dict[str, Any]]:
    """用一组评估器评一条 case（评估包的最小执行单元）。"""
    return [ev.evaluate(case, **ctx) for ev in evaluators]


class EvalPack:
    """评测包：多个评估器组合成一套评测任务（视频三·3）。

    run(cases) 返回全部结果；bad_cases() 只取被明确判失败的 case。
    """

    def __init__(self, name: str, evaluators: list[Evaluator]) -> None:
        if not evaluators:
            raise ValueError("评测包至少要有 1 个评估器")
        self.name = name
        self.evaluators = evaluators

    def run(self, cases: list[dict[str, Any]], **ctx: Any) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for case in cases:
            results.extend(evaluate_case(case, self.evaluators, **ctx))
        return results

    @staticmethod
    def bad_cases(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [r for r in results if r["bad"]]

    @staticmethod
    def summary(results: list[dict[str, Any]]) -> dict[str, Any]:
        scored = [r["score"] for r in results if r["score"] is not None]
        return {
            "total": len(results),
            "bad": sum(1 for r in results if r["bad"]),
            "applicable": sum(1 for r in results if r["passed"] is not None),
            "na": sum(1 for r in results if r["passed"] is None),
            "avg_score": round(sum(scored) / len(scored), 4) if scored else None,
            "by_kind": {
                kind: sum(1 for r in results if r["kind"] == kind)
                for kind in ("rule", "llm_judge", "small_model")
            },
        }


def default_pack(mode: str = "offline", client: Any = None) -> EvalPack:
    """默认评测包：三种评估方式各挂几个代表性维度。

    mode=offline 时 LLMJudge/SmallModel 都只走确定性启发式，不联网、不伪称调用模型；
    mode=live 时 LLM-as-Judge 负责多轮/忠实度，小模型负责快速二值预判。
    """
    import os

    live = mode == "live"
    judge_client = client if client is not None else (get_client(mode="auto") if live else None)
    # 小模型独立配置：live 走更便宜的 model（LLM_SMALL_MODEL），避免每条都调大模型烧算力；
    # offline 不建 client（不会联网），由启发式接管。
    small_model = os.getenv("LLM_SMALL_MODEL", "")
    small_client = (
        get_client(mode="auto", model=small_model) if (live and small_model and client is None) else judge_client
    )
    evs: list[Evaluator] = [
        RuleEvaluator("rule-test", "test_pass"),
        RuleEvaluator("rule-artifact", "artifact_completeness"),
        RuleEvaluator("rule-tool", "tool_selection"),
        RuleEvaluator("rule-memory", "multi_turn_memory"),
        LLMJudgeEvaluator("judge-faithfulness", "faithfulness", client=judge_client),
        LLMJudgeEvaluator("judge-relevance", "response_relevance", client=judge_client),
        SmallModelEvaluator("small-tool-gate", "tool_selection", client=small_client, model=small_model),
    ]
    return EvalPack("default-online-eval", evs)


def main(argv: Optional[list[str]] = None) -> int:
    """独立 CLI：python src/evaluators.py --case case.json，打印评测结果。"""
    import argparse

    parser = argparse.ArgumentParser(description="Agent 评估器族 · 用评测包评一条 case")
    parser.add_argument("--case", required=True, help="case JSON 文件路径")
    parser.add_argument("--mode", choices=("offline", "live"), default="offline")
    args = parser.parse_args(argv)
    case = json.loads(Path(args.case).read_text(encoding="utf-8"))
    pack = default_pack(mode=args.mode)
    results = pack.run([case])
    print(json.dumps({"case_id": case.get("case_id", "unknown"), "results": results,
                      "summary": EvalPack.summary(results)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
