# -*- coding: utf-8 -*-
"""设计规格：把需求规格翻译成代码能执行的施工图。

两份东西：
- `design-spec.trace.json` —— 完整版，带 module / kind / requirement_refs / verification / effort，
  评审和作业3 用它解释「这条需求由谁做、怎么验」；
- `design-spec.json`         —— 对外契约版，字段严格按 docs/contract.md，只留 6 个键，
  多一个都不写，避免作业2 的校验器被额外字段绊住。

校验全部由程序做（不交给模型）：
编号唯一、依赖存在、无自环无环、需求全覆盖、每任务有验收与验证方式、任务数在区间内、必须有测试任务。
模型写的设计过不了这些检查就打回重写，最多 max_design_repair 次。
"""

from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

from schemas import normalize_design

import frontend_spec as frontend_mod

EFFORT_POINTS = {"S": 1, "M": 2, "L": 3, "XL": 5}


def topological_waves(tasks: Sequence[Dict[str, Any]]) -> Tuple[List[List[str]], List[str]]:
    """按依赖分层（同层可并行）。有环就抛 ValueError，环路径写进消息。"""
    ids = [t["task_id"] for t in tasks]
    deps = {t["task_id"]: [d for d in t.get("depends_on", []) if d in ids] for t in tasks}
    done: List[str] = []
    waves: List[List[str]] = []
    remaining = {tid: set(d) for tid, d in deps.items()}
    while remaining:
        ready = sorted(tid for tid, d in remaining.items() if not d - set(done))
        if not ready:
            cycle = _find_cycle(remaining)
            raise ValueError(f"任务依赖存在环：{'→'.join(cycle)}")
        waves.append(ready)
        done.extend(ready)
        for tid in ready:
            remaining.pop(tid)
    return waves, done


def _find_cycle(remaining: Dict[str, set]) -> List[str]:
    """从剩下的图里随手找一个环，用于报错信息。"""
    start = sorted(remaining)[0]
    path = [start]
    seen = {start: 0}
    node = start
    while True:
        candidates = [d for d in remaining.get(node, set()) if d in remaining]
        if not candidates:
            return path + [start]
        node = sorted(candidates)[0]
        if node in seen:
            return path[seen[node]:] + [node]
        seen[node] = len(path)
        path.append(node)


def critical_path(tasks: Sequence[Dict[str, Any]]) -> Tuple[List[str], int]:
    """按 effort 点数算最长路：这条链决定整体工期，是该优先保证的链路。"""
    ids = {t["task_id"] for t in tasks}
    points = {t["task_id"]: EFFORT_POINTS.get(str(t.get("effort", "M")).upper(), 2) for t in tasks}
    memo: Dict[str, Tuple[int, List[str]]] = {}

    def longest(tid: str) -> Tuple[int, List[str]]:
        if tid in memo:
            return memo[tid]
        task = next(t for t in tasks if t["task_id"] == tid)
        best_len, best_path = 0, []
        for dep in task.get("depends_on", []):
            if dep in ids:
                length, path = longest(dep)
                if length > best_len:
                    best_len, best_path = length, path
        result = (best_len + points[tid], best_path + [tid])
        memo[tid] = result
        return result

    best = (0, [])
    for tid in ids:
        value = longest(tid)
        if value[0] > best[0]:
            best = value
    return best[1], best[0]


def validate_design(spec: Dict[str, Any], requirement: Dict[str, Any],
                    cfg: Dict[str, Any]) -> List[Dict[str, str]]:
    findings: List[Dict[str, str]] = []
    tasks = spec.get("tasks", [])
    ids = [t["task_id"] for t in tasks]
    reqs = requirement.get("requirements", [])
    req_ids = {r["id"] for r in reqs}

    # 设计规格的 requirements 要交给作业2 的 S1：编号必须唯一、每条都要带可测验收。
    # 历史产物是字符串数组，S1 只给 warning 不阻断，这里同样放行，避免旧记录无法复核。
    design_reqs = spec.get("requirements", [])
    design_ids = [r.get("id", "") for r in design_reqs if isinstance(r, dict)]
    if len(set(design_ids)) != len(design_ids):
        dup = sorted({rid for rid in design_ids if design_ids.count(rid) > 1})
        findings.append({"code": "E-REQ-ID", "severity": "blocker", "target": ",".join(dup),
                         "message": f"设计规格的需求编号重复：{dup}",
                         "fix": "按需求规格重新编号 R1..Rn"})
    for item in design_reqs:
        if isinstance(item, str):
            if not item.strip():
                findings.append({"code": "E-REQ-FORMAT", "severity": "blocker",
                                 "target": "requirements", "message": "设计规格的需求条目不能是空文本",
                                 "fix": "按作业2 设计规格模板输出对象数组"})
            continue
        if not isinstance(item, dict):
            findings.append({"code": "E-REQ-FORMAT", "severity": "blocker",
                             "target": "requirements", "message": "设计规格的需求条目必须是对象 {id, text, acceptance}",
                             "fix": "按作业2 设计规格模板输出对象数组"})
            continue
        if not str(item.get("id", "")).strip():
            findings.append({"code": "E-REQ-NO-ID", "severity": "blocker", "target": "requirements",
                             "message": "设计规格的需求条目缺少 id", "fix": "补上与需求规格一致的编号"})
        if not [a for a in item.get("acceptance") or [] if str(a).strip()]:
            findings.append({"code": "E-REQ-NO-ACCEPT", "severity": "blocker",
                             "target": str(item.get("id", "")),
                             "message": "需求没有可测的验收断言，作业2 的 S1 会判 blocker",
                             "fix": "补至少一条 GIVEN/WHEN/THEN"})

    if len(set(ids)) != len(ids):
        dup = sorted({tid for tid in ids if ids.count(tid) > 1})
        findings.append({"code": "E-TASK-ID", "severity": "blocker", "target": ",".join(dup),
                         "message": f"任务编号重复：{dup}", "fix": "重新连续编号 T1..Tn"})
    if len(tasks) < int(cfg.get("min_tasks", 4)):
        findings.append({"code": "E-TASK-COUNT", "severity": "blocker", "target": "tasks",
                         "message": f"任务只有 {len(tasks)} 个，少于 {cfg.get('min_tasks')} 个，粒度太粗",
                         "fix": "拆出可独立交付的子任务"})
    if len(tasks) > int(cfg.get("max_tasks", 12)):
        findings.append({"code": "E-TASK-COUNT", "severity": "major", "target": "tasks",
                         "message": f"任务 {len(tasks)} 个，超过 {cfg.get('max_tasks')} 个，编排成本过高",
                         "fix": "合并同类任务"})
    for task in tasks:
        for dep in task.get("depends_on", []):
            if dep not in ids:
                findings.append({"code": "E-DEP-MISSING", "severity": "blocker",
                                 "target": task["task_id"],
                                 "message": f"依赖的 {dep} 不存在", "fix": "改成已存在的任务号或删除该依赖"})
        if not task.get("acceptance"):
            findings.append({"code": "E-NO-ACCEPT", "severity": "major", "target": task["task_id"],
                             "message": "任务没有验收条目", "fix": "补 GIVEN/WHEN/THEN"})
        if not task.get("verification"):
            findings.append({"code": "E-NO-VERIFY", "severity": "major", "target": task["task_id"],
                             "message": "任务没有验证方式，做完没法判定", "fix": "补一条可执行的验证命令"})
        for ref in task.get("requirement_refs", []):
            if ref not in req_ids:
                findings.append({"code": "E-REF-UNKNOWN", "severity": "major", "target": task["task_id"],
                                 "message": f"requirement_refs 指向不存在的需求 {ref}",
                                 "fix": "改成已存在的需求编号"})

    try:
        topological_waves(tasks)
    except ValueError as exc:
        findings.append({"code": "E-CYCLE", "severity": "blocker", "target": "depends_on",
                         "message": str(exc), "fix": "打断环，把其中一条依赖改成本层的其它任务"})

    covered = {ref for task in tasks for ref in task.get("requirement_refs", [])}
    missing = [r["id"] for r in reqs if r["id"] not in covered]
    if missing:
        findings.append({"code": "E-COVERAGE", "severity": "blocker", "target": ",".join(missing),
                         "message": f"需求 {missing} 没有任何任务承接", "fix": "为每条未覆盖需求补任务"})

    if not any(t.get("kind") == "test" or t.get("module") == "test" for t in tasks):
        findings.append({"code": "E-NO-TEST", "severity": "major", "target": "tasks",
                         "message": "没有测试/验收任务，交付无法自证", "fix": "补一个端到端测试任务"})

    for task in tasks:
        if task.get("requirement_refs"):
            continue
        if task.get("kind") in ("test", "docs") or task.get("module") in ("test", "docs"):
            continue  # 测试与交付任务不承接需求，正常
        dependents = [t["task_id"] for t in tasks if task["task_id"] in t.get("depends_on", [])]
        if not task.get("depends_on") and dependents:
            continue  # 根基础设施（如存储层）：没有前置、别人都依赖它，不挂需求也合理
        findings.append({
            "code": "E-TASK-ORPHAN", "severity": "major", "target": task["task_id"],
            "message": f"{task['task_id']} 没有承接任何需求，可能是范围外的功能（安全/日志/二次确认这类）",
            "fix": "要么挂到对应需求，要么删掉；确实需要的写进需求规格再设计",
        })
    return findings


def build_design_spec(planner: Any, requirement: Dict[str, Any], cfg: Dict[str, Any],
                      events: Any, findings: Sequence[Dict[str, Any]] | None = None,
                      previous: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """生成 + 校验 + 打回重写，直到结构检查通过或用完修复次数。

    校验有两层：
    - ``validate_design``：任务图、覆盖、验收这些「能不能施工」的问题；
    - ``frontend_mod.validate_frontend``：前端任务有没有真的按固定设计系统写样式。
      这一层只报 major——样式没写好可以改，但不该让整条流水线判失败。
    """
    limit = int(cfg.get("max_design_repair", 2))
    feedback = list(findings) if findings else None
    spec: Dict[str, Any] = {}
    for attempt in range(limit + 1):
        raw = planner.design_tasks(requirement, cfg, feedback, previous)
        spec = normalize_design(raw, requirement)
        problems = validate_design(spec, requirement, cfg)
        problems += frontend_mod.validate_frontend(spec, requirement, cfg)
        blockers = [p for p in problems if p["severity"] == "blocker"]
        events.log("design", "architect", "生成设计规格",
                   f"{len(spec['tasks'])} 个任务，结构问题 {len(problems)} 条"
                   f"（阻塞 {len(blockers)}）", model_called=planner.is_live)
        if not problems:
            break
        if not blockers and attempt == 0:
            # 只有非阻塞问题，先交给评审看，不再耗一次模型调用
            break
        if attempt < limit:
            feedback = problems
            previous = spec
            events.log("design", "checker", "打回重写",
                       "；".join(f"{p['target']} {p['message']}" for p in blockers) or "非阻塞问题",
                       model_called=False)
    # 前端样式契约由程序挂上去，不交给模型写：规格里的界面必须长成同一副样子
    spec["frontend"] = requirement.get("frontend") or frontend_mod.build()
    return spec


def to_contract(spec: Dict[str, Any], requirement: Dict[str, Any]) -> Dict[str, Any]:
    """契约版：只保留约定的 6 个字段，字段顺序也照抄。

    ``requirements`` 按作业2 S1 模板口径输出对象数组（id / text / priority /
    acceptance）。内容逐条搬运 requirement-spec，一字不改；只把 ``ears`` 改名为
    ``text``（A 侧模板的字段名）。顶层 ``acceptance`` 仍从 design spec 取。
    """
    req_items: List[Dict[str, Any]] = []
    for item in requirement.get("requirements", []):
        if not isinstance(item, dict):
            continue
        req_items.append({
            "id": item.get("id", ""),
            "text": item.get("ears", ""),
            "priority": item.get("priority", "must"),
            "acceptance": list(item.get("acceptance", [])),
        })
    # S1 在作业2 侧会判 blocker 的两条，作业1 这边先拦一次：编号重复、缺 id。
    # 落到契约里的需求必须编号唯一，否则对接方无法把任务溯源回需求。
    # acceptance 为空不拦：需求规格那边已对「无验收条目」判过 blocker，
    # 这里只保证字段形状对得上，判定权留给作业2 的 S1。
    seen: set = set()
    for item in req_items:
        rid = str(item.get("id") or "")
        if not rid:
            raise ValueError("设计规格的需求条目缺少 id")
        if rid in seen:
            raise ValueError(f"设计规格的需求编号重复：{rid}")
        seen.add(rid)
        if not str(item.get("text") or "").strip():
            raise ValueError(f"设计规格的需求 {rid} 缺少 text")
    return {
        "spec_id": spec.get("spec_id", ""),
        "title": spec.get("title", ""),
        "goal": spec.get("goal", ""),
        "requirements": req_items,
        "tasks": [
            {
                "task_id": t["task_id"],
                "name": t["name"],
                "depends_on": list(t.get("depends_on", [])),
                "description": t.get("description", ""),
            }
            for t in spec.get("tasks", [])
        ],
        "acceptance": list(spec.get("acceptance", [])),
    }


def coverage_matrix(spec: Dict[str, Any], requirement: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows = []
    for item in requirement.get("requirements", []):
        owners = [t["task_id"] for t in spec.get("tasks", [])
                  if item["id"] in t.get("requirement_refs", [])]
        rows.append({"requirement": item["id"], "title": item.get("title", ""),
                     "tasks": owners, "covered": bool(owners)})
    return rows


def to_markdown(spec: Dict[str, Any], requirement: Dict[str, Any]) -> str:
    waves, _order = topological_waves(spec.get("tasks", []))
    path, points = critical_path(spec.get("tasks", []))
    rows = coverage_matrix(spec, requirement)
    lines = [
        f"# 设计规格（施工图）：{spec.get('title', '')}",
        "",
        f"- 规格编号：`{spec.get('spec_id', '')}`　需求基线：`{spec.get('requirement_id', '')}`",
        f"- 目标：{spec.get('goal', '')}",
        f"- 任务数：{len(spec.get('tasks', []))}　并行波次：{len(waves)}　"
        f"关键路径：{' → '.join(path)}（{points} 点）",
        "",
        "## 一、任务清单",
        "",
        "| 任务 | 名称 | 模块 | 依赖 | 承接需求 | 验证方式 | 工作量 |",
        "|---|---|---|---|---|---|---|",
    ]
    for t in spec.get("tasks", []):
        lines.append(
            f"| {t['task_id']} | {t['name']} | {t.get('module', '')} | "
            f"{', '.join(t.get('depends_on', [])) or '—'} | "
            f"{', '.join(t.get('requirement_refs', [])) or '—'} | "
            f"{t.get('verification', '')} | {t.get('effort', 'M')} |"
        )
    lines += ["", "## 二、依赖与并行波次", ""]
    for i, wave in enumerate(waves, start=1):
        lines.append(f"- 波次 {i}（可并行）：{'、'.join(wave)}")
    if path:
        lines.append(f"- 关键路径（决定工期）：{' → '.join(path)}")
    lines += ["", "```mermaid", "flowchart LR"]
    for t in spec.get("tasks", []):
        for dep in t.get("depends_on", []):
            lines.append(f"    {dep} --> {t['task_id']}")
    lines += ["```", "", "## 三、需求覆盖矩阵", "",
              "| 需求 | 内容 | 承接任务 | 覆盖 |", "|---|---|---|---|"]
    for row in rows:
        lines.append(f"| {row['requirement']} | {row['title']} | "
                     f"{', '.join(row['tasks']) or '—'} | {'是' if row['covered'] else '否'} |")
    lines += ["", "## 四、每个任务的施工说明", ""]
    for t in spec.get("tasks", []):
        lines.append(f"### {t['task_id']} {t['name']}")
        lines.append("")
        lines.append(f"- 做法：{t.get('description', '')}")
        lines.append(f"- 验证：`{t.get('verification', '')}`")
        for acc in t.get("acceptance", []):
            lines.append(f"- 验收：{acc}")
        lines.append("")
    if spec.get("milestones"):
        lines += ["## 五、里程碑", ""] + [f"- {m}" for m in spec["milestones"]] + [""]
    if spec.get("acceptance"):
        lines += ["## 六、整体验收", ""] + [f"- {a}" for a in spec["acceptance"]] + [""]
    frontend = spec.get("frontend") or {}
    if frontend:
        lines += ["", "## 七、前端样式契约（固定）", "",
                  f"- 设计系统：`{frontend.get('id', '')}`（{frontend.get('name', '')}）",
                  f"- 契约指纹：`{frontend.get('fingerprint', '')}`",
                  f"- 样式资产：`{frontend.get('asset', '')}`"
                  "（完整内容见 frontend-style.css，契约全文见 frontend-spec.json）",
                  "- 实现方只能引用该契约里的 token 与组件配方，不得自行发明样式。"]
    return "\n".join(lines).rstrip() + "\n"
