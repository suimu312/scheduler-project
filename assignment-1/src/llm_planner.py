# -*- coding: utf-8 -*-
"""真实模型版规划器：把每一步要模型做的判断，写成可复算的提示词。

四条纪律（跟总规范「模型只是节点、判定归程序」一条线）：
1. 模型只产内容，不打自己的分——一致性得分、DAG 校验、需求覆盖率都由程序算；
2. 每轮都带分歧账本，逼模型对账，而不是重新生成一遍；
3. 输出 JSON 结构固定，解析失败由 llm.py 自动重问一次，再失败就让整轮失败（不静默降级）；
4. 提示词里不写业务事实，只写输入里有的东西，避免编造。
"""

from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional, Sequence

from llm import LlmClient, SYSTEM_JSON
from schemas import normalize_solution

import frontend_spec as frontend_mod

PERSONAS = [
    ("产品视角", "你从使用者与场景出发：关心流程顺不顺、谁在用、上手成本、边界场景。"
                 "倾向把需求做全，但要把「这一期不做」写进 non_goals。"),
    ("交付工程视角", "你从能不能按期交付出发：关心实现成本、技术风险、可测试性、部署方式。"
                     "愿意砍功能换确定性，砍掉的东西必须写进 non_goals 并说明理由。"),
    ("风险与运维视角", "你从出错之后怎么办出发：关心数据不丢、操作可追、权限边界、异常路径。"
                       "倾向于加约束与兜底，但要能说清它防的是哪种具体事故。"),
]


def _brief(solution: Dict[str, Any]) -> Dict[str, Any]:
    """上一轮方案的压缩摘要：只留能被别人对账的字段。"""
    return {
        "solution_id": solution.get("solution_id"),
        "persona": solution.get("persona"),
        "goal": solution.get("goal"),
        "features": [f["title"] for f in solution.get("features", [])],
        "constraints": solution.get("constraints", []),
        "non_goals": solution.get("non_goals", []),
        "acceptance_count": len(solution.get("acceptance", [])),
    }


def _dispute_table(disputes: Sequence[Dict[str, Any]]) -> str:
    if not disputes:
        return "（无未决分歧）"
    lines = []
    for d in disputes:
        lines.append(
            f"- {d['id']} [{d.get('facet_label', d.get('facet'))}] {d['topic']}；"
            f"支持方 {','.join(d.get('holders', []))}；缺失于 {','.join(d.get('missing_in', []))}"
            f"（第 {d.get('first_round')} 轮提出）"
        )
    return "\n".join(lines)


def _structured_block(raw_input: Dict[str, Any]) -> str:
    """结构化简报块：讨论环节真正吃进去的东西（没有就退回原始需求）。"""
    brief = raw_input.get("structured") or {}
    prompt = str(brief.get("structured_prompt") or "")
    if not prompt:
        return ""
    return ("\n\n【结构化提示词（已整理过，按它的口径讨论）】\n" + prompt
            + "\n【原始零散需求（仍是唯一的事实来源）】\n"
            + "\n".join(f"{i}. {text}" for i, text in
                        enumerate(raw_input.get("raw_requirements") or [], start=1)))


class LlmPlanner:
    is_live = True
    mode = "live"
    supports_solution_callback = True

    def __init__(self, cfg: Dict[str, Any], client: LlmClient):
        self.cfg = cfg
        self.client = client
        self.model = client.model
        self.personas = list(PERSONAS)[: max(1, int(cfg.get("candidate_count", 3)))]

    # ------------------------------------------------------------ 零、主持人蒸馏
    def moderate(self, previous: Sequence[Dict[str, Any]],
                 disputes: Sequence[Dict[str, Any]],
                 raw_input: Dict[str, Any]) -> Dict[str, Any]:
        """把上一轮方案 + 分歧账本合成一份合并稿，并逐条裁决分歧。

        这一步是「讨论」与「重新生成」的分水岭：没有它，三个视角每轮都在各写各的，
        分数会在 0.3-0.4 之间横盘；有了它，第二轮起是在同一份稿子上改，才可能收敛。
        """
        raw_lines = "\n".join(
            f"- {x}" for x in raw_input.get("raw_requirements") or [])
        user = (
            "【原始零散需求（唯一的事实来源）】\n" + raw_lines
            + _structured_block(raw_input)
            + "\n\n【上一轮各方案】\n"
            + json.dumps([_brief(s) for s in previous], ensure_ascii=False, indent=1)
            + "\n\n【分歧账本】\n" + _dispute_table(disputes)
            + "\n\n【你的身份】主持人。你不站任何一个视角，只对账本负责。\n"
            "【任务】产出一份合并稿：\n"
            "1. 能追溯到原始需求的功能点全部保留，追溯不到的一律砍掉（写进 non_goals 并给理由）；\n"
            "2. 账本里每条分歧都要裁决：adopt（采纳）/ drop（放弃）/ compromise（折中，写清执行口径）；\n"
            "3. 功能点 title 控制在 4-10 个汉字的名词短语（如「借用登记」「超期提醒」），"
            "细节写在 detail 里——title 是后面做一致性比对的键，越规范越好对；\n"
            "4. 不得引入原始需求之外的新功能；\n"
            "5. **逐条对照原始需求清单自查**：每一条原始需求，要么体现在某个功能点的 detail 里，"
            "要么明确写进 non_goals 并给一句理由；一条都不能静默消失（漏一条就算这一稿失败）；\n"
            "6. acceptance 写 3-6 条覆盖主链路的 GIVEN/WHEN/THEN 即可，不要逐功能堆砌。\n\n"
            "【输出 JSON】\n"
            '{"solution_id": "DRAFT", "persona": "主持人合并稿", "goal": "...",\n'
            ' "features": [{"title": "四到十字名词短语", "detail": "做到什么程度"}],\n'
            ' "constraints": ["..."], "non_goals": ["..."], "acceptance": ["..."],\n'
            ' "decisions": [{"dispute": "D1", "ruling": "adopt|drop|compromise", "reason": "一句话"}]}'
        )
        data = self.client.chat_json(SYSTEM_JSON, user, tag="convergence|moderator")
        data.setdefault("solution_id", "DRAFT")
        data.setdefault("persona", "主持人合并稿")
        return normalize_solution(data, 0, "主持人合并稿")

    # ------------------------------------------------------------ 零、提示词结构化
    def structure_prompt(self, raw_input: Dict[str, Any],
                         cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """把零散想法整理成结构化简报：讨论之前的必经一步。

        模型只负责填内容，字段、顺序与拼装格式由程序写死（prompt_structuring.py），
        所以两次跑出来的简报结构一致，便于核对。
        """
        raw_lines = "\n".join(
            f"{i}. {text}" for i, text in enumerate(raw_input.get("raw_requirements") or [], start=1)
        )
        user = (
            "【项目标题】" + str(raw_input.get("title") or "") + "\n"
            "【零散需求原文（唯一的事实来源，不得增删）】\n" + raw_lines + "\n"
            + (("【补充说明】" + str(raw_input.get("notes"))) if raw_input.get("notes") else "")
            + "\n\n【任务】把上面这堆口语需求整理成结构化简报，供后续讨论使用：\n"
            "1. intent：一句话说清这个项目要解决什么问题，不要复述标题；\n"
            "2. actors：谁会用（原文里出现过的角色，别编）；\n"
            "3. scenarios：典型使用场景或触发时机；\n"
            "4. capabilities：**一条原始需求对应一个能力项**，name 是 4-10 个汉字的名词短语"
            "（如「借用登记」「超期提醒」），intent 说明这条能力要做到什么程度，"
            "source 写它来自第几条原始需求；\n"
            "5. constraints：硬约束（运行环境、上线范围这类）；\n"
            "6. out_of_scope：原文里明确说「先不做」的那几条，照抄原话；\n"
            "7. ambiguities：口径不明确的地方（原文里有「大概」「差不多」「还是」这类词的）；\n"
            "8. questions：需要跟人确认的问题，每个歧义点配一个；\n"
            "9. 不得引入原文之外的新功能，一个字都不能加。\n\n"
            "【输出 JSON】\n"
            '{"intent": "...", "actors": ["..."], "scenarios": ["..."],\n'
            ' "capabilities": [{"name": "四到十字名词短语", "intent": "...", "source": "第几条原始需求"}],\n'
            ' "constraints": ["..."], "out_of_scope": ["..."],\n'
            ' "ambiguities": ["..."], "questions": ["..."]}'
        )
        data = self.client.chat_json(SYSTEM_JSON, user, tag="prompt|structure")
        if isinstance(data.get("brief"), dict):
            data = data["brief"]
        return data

    # ------------------------------------------------------------ 一、候选方案
    def propose_solutions(self, raw_input: Dict[str, Any],
                          ctx: Optional[Dict[str, Any]] = None,
                          on_solution: Optional[Callable[[Dict[str, Any]], None]] = None
                          ) -> List[Dict[str, Any]]:
        raw_lines = "\n".join(
            f"{i}. {text}" for i, text in enumerate(raw_input.get("raw_requirements") or [], start=1)
        )
        structured = _structured_block(raw_input)
        output: List[Dict[str, Any]] = []
        for index, (persona, role_desc) in enumerate(self.personas, start=1):
            round_no = int((ctx or {}).get("round") or 1)
            draft = (ctx or {}).get("draft")
            if draft:
                # 第二轮起：对合并稿做 review，而不是重新写一份
                user = (
                    "【原始零散需求（唯一的事实来源）】\n" + raw_lines
                    + structured
                    + "\n\n【主持人合并稿（你要 review 的对象）】\n"
                    + json.dumps(draft, ensure_ascii=False, indent=1)
                    + "\n\n【仍未关闭的分歧】\n" + _dispute_table((ctx or {}).get("disputes", []))
                    + "\n\n【你的角色】" + persona + "。" + role_desc
                    + "\n\n【任务】这是第 " + str(round_no) + " 轮。对合并稿做 review 并给出你的最终方案：\n"
                      "1. 合并稿里你认可的部分原样保留，title 一字不改（比对靠它对齐）；\n"
                      "2. 只改你真正不同意的地方，并在 open_questions 里写一句为什么；\n"
                      "3. 不得引入原始需求之外的新功能；砍掉的内容写进 non_goals；\n"
                      "4. 输出的是完整方案（不是差异清单）。\n\n"
                    "【输出 JSON】\n"
                    '{"solution_id": "S' + str(index) + '", "persona": "' + persona + '",\n'
                    ' "goal": "...", "features": [{"title": "与合并稿同名", "detail": "..."}],\n'
                    ' "constraints": ["..."], "non_goals": ["..."], "acceptance": ["..."],\n'
                    ' "open_questions": ["..."]}'
                )
            else:
                user = (
                    "【项目标题】" + str(raw_input.get("title") or "") + "\n"
                    "【零散需求原文】\n" + raw_lines + "\n"
                    + structured
                    + (("【补充说明】" + str(raw_input.get("notes"))) if raw_input.get("notes") else "")
                    + "\n\n【你的角色】" + persona + "。" + role_desc
                    + "\n\n【输出】严格按下面的 JSON 结构给一版完整方案：\n"
                    '{"solution_id": "S' + str(index) + '", "persona": "' + persona + '",\n'
                    ' "goal": "一句话说清这一版要做成什么",\n'
                    ' "features": [{"title": "4-10 字名词短语", "detail": "做到什么程度，含边界"}],\n'
                    ' "constraints": ["实现约束"],\n'
                    ' "non_goals": ["这一版明确不做的"],\n'
                    ' "acceptance": ["GIVEN ... WHEN ... THEN ..."],\n'
                    ' "open_questions": ["需要人拍板的"]}\n'
                    "功能点控制 3-8 条，title 必须是 4-10 个汉字的名词短语（如「借用登记」「超期提醒」），"
                    "不要写成一句话——它是后面做一致性比对的键。每条功能都要能在验收里被检验。"
                )
            data = self.client.chat_json(SYSTEM_JSON, user, tag=f"solution-gen|S{index}")
            if isinstance(data.get("solutions"), list) and data["solutions"]:
                data = data["solutions"][0]
            data.setdefault("solution_id", f"S{index}")
            solution = normalize_solution(data, index, persona)
            output.append(solution)
            if on_solution is not None:
                on_solution(solution)
        return output

    # ------------------------------------------------------------ 二、需求规格
    def synthesize_requirement(self, chosen: Dict[str, Any], raw_input: Dict[str, Any],
                               ledger: Sequence[Dict[str, Any]],
                               status: str = "converged",
                               findings: Optional[Sequence[Dict[str, Any]]] = None) -> Dict[str, Any]:
        fix_part = ""
        if findings:
            fix_part = (
                "\n\n【上一版被结构校验打回，必须修复】\n"
                + "\n".join(f"- [{f.get('severity')}] {f.get('target')} {f.get('message')}"
                            f"（建议：{f.get('fix')}）" for f in findings)
            )
        user = (
            "【收敛后的方案】\n"
            + json.dumps(chosen, ensure_ascii=False, indent=1)
            + "\n\n【原始零散需求】\n"
            + "\n".join(f"- {x}" for x in raw_input.get("raw_requirements") or [])
            + _structured_block(raw_input)
            + "\n\n【未决分歧】\n"
            + (_dispute_table([d for d in ledger if d.get("status") == "open"]) or "（无）")
            + fix_part
            + "\n\n【任务】把上面这一版方案正式写成需求规格（需求规格 = 设计图，要能当评审依据）。\n"
              "规则：\n"
              "1. 每条需求用 EARS 主句：「WHEN <触发条件>, THE SYSTEM SHALL <系统必须做什么>」；\n"
              "2. 每条需求至少 1 条验收，用 GIVEN/WHEN/THEN 写，必须是可执行、可判定的；\n"
              "3. 只写方案里有的东西；未决分歧原样放进 open_items，不要替人拍板；\n"
              "4. requirements 不少于 3 条，按 R1、R2… 编号；\n"
              "5. 一条功能点写一条需求，需求条数与功能点数对齐；约束（如「旧电脑能跑」）写进 "
              "constraints，不要包装成需求条目；\n"
              "6. 每条需求的 acceptance 写 1-2 条即可，必须能被执行或检验；**验收会被程序校验**：\n"
              "   每条必须同时含 GIVEN / WHEN / THEN 三段，且不能出现「该需求」「上述行为」「相关操作」"
              "「该功能」「已实现」这类回指或空话——写不具体就等着返工；\n\n"
            "【输出 JSON】\n"
            '{"spec_id": "REQ-001", "title": "...", "goal": "...", "background": "两句话说明怎么来的",\n'
            ' "requirements": [{"id": "R1", "title": "短名", "ears": "WHEN ..., THE SYSTEM SHALL ...",\n'
            '   "priority": "must|should|could", "source": "对应哪条零散需求", "acceptance": ["GIVEN ... WHEN ... THEN ..."]}],\n'
            ' "constraints": ["..."], "non_goals": ["..."], "open_items": ["..."]}'
        )
        data = self.client.chat_json(SYSTEM_JSON, user, tag="requirement|spec")
        data.setdefault("status", status)
        return data

    # ------------------------------------------------------------ 三、设计规格
    def design_tasks(self, requirement: Dict[str, Any], cfg: Dict[str, Any],
                     findings: Optional[Sequence[Dict[str, Any]]] = None,
                     previous: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        req_lines = "\n".join(
            f"{r['id']} [{r['priority']}] {r['ears']}" for r in requirement.get("requirements", [])
        )
        fix_part = ""
        if findings:
            fix_part = (
                "\n\n【上一版设计被评审打回，必须逐条修复】\n"
                + "\n".join(f"- [{f.get('severity')}] {f.get('target')} {f.get('message')}"
                            f"（建议：{f.get('fix')}）" for f in findings)
            )
        if previous:
            fix_part += "\n\n【上一版任务清单】\n" + json.dumps(
                [{"task_id": t["task_id"], "name": t["name"], "depends_on": t["depends_on"]}
                 for t in previous.get("tasks", [])], ensure_ascii=False, indent=1)
        contract = requirement.get("frontend") or frontend_mod.build()
        frontend_part = (
            "\n\n【固定前端样式契约（必须照着写，不许自己发明样式）】\n"
            + frontend_mod.prompt_summary(contract)
            + "\n前端界面任务的写法：module 填 \"ui\"，description 里写明所用的 token 名"
              "（至少 --accent、--card、--radius、--shadow-2、--glass-blur 五个）"
              "与组件选择器，requirement_refs 填承接「固定前端样式」那条需求（R 编号以需求规格为准）。"
        )
        user = (
            "【需求规格】\n标题：" + requirement.get("title", "") + "\n目标：" + requirement.get("goal", "")
            + "\n需求条目：\n" + req_lines
            + "\n约束：" + "；".join(requirement.get("constraints", []))
            + "\n非目标：" + "；".join(requirement.get("non_goals", []))
            + frontend_part
            + fix_part
            + "\n\n【任务】翻译成一份可施工、可验收的设计规格（施工图）。硬性要求：\n"
              f"1. 任务数 {cfg.get('min_tasks', 4)}-{cfg.get('max_tasks', 12)} 个，task_id 从 T1 连续编号；\n"
              "2. depends_on 只能引用已出现的 task_id，绝不出现环；\n"
              "3. requirement_refs 只能填需求编号（R1、R2…），不要填需求正文、不要填约束文字；\n"
              "4. 每条需求（R1…Rn）必须至少被一个任务的 requirement_refs 覆盖；\n"
              "5. 每个任务都要有 verification（能跑的命令或可检查的动作）和至少 1 条 acceptance；\n"
              "6. 最后必须有一个测试/验收任务和一个交付说明任务；\n"
              "7. 不要为约束单独立任务，也不要发明需求之外的功能（安全加固、操作日志、二次确认、备份、大屏之类）；"
              "每个任务都要挂至少一条 requirement_refs，唯一例外是「其它任务都依赖它」的基础设施任务"
              "（如存储层）和测试/交付任务；\n"
              "8. 粒度：一个任务由单个智能体一次交付，别把整个系统塞进一个任务；\n"
              "9. 必须有一个前端界面任务（module=ui），承接需求规格里「固定前端样式」那条需求，"
              "并按上面的前端契约写清楚用哪些 token 与组件选择器。\n\n"
            "【输出 JSON】\n"
            '{"spec_id": "SPEC-001", "title": "...", "goal": "...",\n'
            ' "tasks": [{"task_id": "T1", "name": "...", "module": "store|borrow|query|approve|notify|report|ui|test|docs",\n'
            '   "kind": "code|test|docs", "depends_on": [], "description": "做什么、做到什么程度",\n'
            '   "requirement_refs": ["R1"], "acceptance": ["GIVEN ... WHEN ... THEN ..."],\n'
            '   "verification": "跑什么命令判定通过", "effort": "S|M|L"}],\n'
            ' "acceptance": ["整体验收条目"], "milestones": ["M1 ...", "M2 ..."]}'
        )
        return self.client.chat_json(SYSTEM_JSON, user, tag="design|tasks")

    # ------------------------------------------------------------ 四、评审
    def judge_design(self, design: Dict[str, Any], requirement: Dict[str, Any]) -> Dict[str, Any]:
        user = (
            "【需求规格】\n" + json.dumps(
                {"title": requirement.get("title"), "goal": requirement.get("goal"),
                 "requirements": [{"id": r["id"], "ears": r["ears"],
                                   "acceptance": r["acceptance"]} for r in requirement.get("requirements", [])],
                 "constraints": requirement.get("constraints", [])},
                ensure_ascii=False, indent=1)
            + "\n\n【待评审的设计规格】\n" + json.dumps(design, ensure_ascii=False, indent=1)
            + "\n\n【任务】以评审人身份审这份设计规格，只挑真问题，不要为凑数编问题。\n"
              "打分维度（0-10，整数）：完整性、可执行性、可测试性、一致性、风险控制。\n"
              "severity 的用法必须严格：\n"
              "- blocker 只允许用于「不改就不能开工」的结构性问题，且必须带 blocking_reason，"
              "取值只能是 uncovered_requirement / dependency_cycle / missing_dependency / "
              "untestable_acceptance / missing_task / contract_violation；\n"
              "- 现有任务描述可以再详细、字段可以写得更具体这类意见，一律 major 或 minor，"
              "并填 blocking_reason=other；\n"
              "- 不要因为「某个细节可以更明确」就判 blocker——先看需求正文里是否已经说清。\n"
              "target 填任务号或需求号。\n\n"
            "【输出 JSON】\n"
            '{"score": 8.0, "dimensions": {"完整性": 8, "可执行性": 8, "可测试性": 7, "一致性": 9, "风险控制": 7},\n'
            ' "findings": [{"severity": "blocker|major|minor", "blocking_reason": "uncovered_requirement|other",\n'
            '   "target": "T3", "message": "...", "fix": "..."}],\n'
            ' "summary": "两句话结论"}'
        )
        return self.client.chat_json(SYSTEM_JSON, user, tag="review|judge")


def build(cfg: Dict[str, Any], client: LlmClient) -> LlmPlanner:
    return LlmPlanner(cfg, client)
