# -*- coding: utf-8 -*-
"""测试公用：把 src/ 放进 import 路径，并提供可编排的假规划器。"""

from __future__ import annotations

import pathlib
import sys
from typing import Any, Dict, List, Optional

SRC = pathlib.Path(__file__).resolve().parent.parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


def make_solution(sid: str, features: List[str], *, goal: str = "做一个借用登记工具",
                  constraints: Optional[List[str]] = None,
                  acceptance: Optional[List[str]] = None,
                  non_goals: Optional[List[str]] = None,
                  persona: str = "视角") -> Dict[str, Any]:
    return {
        "solution_id": sid,
        "persona": persona,
        "goal": goal,
        "features": [{"id": f"F{i}", "title": f, "detail": ""} for i, f in enumerate(features, 1)],
        "constraints": constraints if constraints is not None else ["优先最小可用版本"],
        "non_goals": non_goals if non_goals is not None else ["暂不做统计大屏"],
        "acceptance": acceptance if acceptance is not None else ["GIVEN 正常路径 WHEN 使用 THEN 结果符合预期"],
        "open_questions": [],
    }


class ScriptedPlanner:
    """按预设剧本逐轮吐方案，用来精确验证「提前收敛 / 多轮收敛 / 不收敛」三条路径。"""

    is_live = False
    mode = "offline"
    model = "scripted"

    def __init__(self, rounds: List[List[Dict[str, Any]]]):
        self.rounds = rounds
        self.calls = 0

    def propose_solutions(self, raw_input: Dict[str, Any],
                          ctx: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        index = min(self.calls, len(self.rounds) - 1)
        self.calls += 1
        return self.rounds[index]

    # 其余方法用不到，显式抛错避免被误用
    def synthesize_requirement(self, *a, **k):  # pragma: no cover
        raise NotImplementedError

    def design_tasks(self, *a, **k):  # pragma: no cover
        raise NotImplementedError

    def judge_design(self, *a, **k):  # pragma: no cover
        raise NotImplementedError


class ScriptedJudge:
    """评审用的假规划器：设计固定，评审分数按剧本给。"""

    is_live = False
    mode = "offline"
    model = "scripted-judge"

    def __init__(self, design: Dict[str, Any], scores: List[float],
                 findings: Optional[List[List[Dict[str, Any]]]] = None):
        self.design = design
        self.scores = scores
        # findings 按轮给：第 i 轮报什么就报什么，模拟「改好了就不再提」
        self.findings = findings or []
        self.judge_calls = 0
        self.design_calls = 0

    def design_tasks(self, requirement, cfg, findings=None, previous=None):
        self.design_calls += 1
        return self.design

    def judge_design(self, design, requirement):
        index = min(self.judge_calls, len(self.scores) - 1)
        self.judge_calls += 1
        round_findings = self.findings[index] if index < len(self.findings) else []
        return {
            "score": self.scores[index],
            "dimensions": {"完整性": self.scores[index], "可执行性": 8,
                           "可测试性": 8, "一致性": 8, "风险控制": 8},
            "findings": round_findings,
            "summary": "剧本评审",
        }
