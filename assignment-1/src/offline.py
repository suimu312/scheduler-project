# -*- coding: utf-8 -*-
"""离线规则引擎：不联网也能把整条链路跑完，产物一律标记 mode=offline。

存在的意义（总规范 3.1「可离线自测」+ 4「真实调用要标明」）：
- 单测要在没有 key、没有网的环境里跑得起来；
- 演示前要能确认「流程本身」是通的，把「模型好不好」和「流程对不对」两件事分开；
- 它不是假装调模型：所有对外产物里 mode=offline、model=offline-rule-engine，
  事件流里 model_called=false，一眼能看出这段没花 token。

规则怎么来的：从零散需求里按关键词识别功能点（登记/查询/提醒/审批/导出），
三个视角在细节上真的不一致（工程视角漏掉提醒与导出、风险视角加审计），
所以第一轮通常过不了 0.6；第二轮拿着分歧账本逐条对齐后收敛。
这套行为是写死的，不随机——同一份输入两次跑，分数一模一样，便于复核。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

# 功能点目录：关键词 → 标准功能点 + EARS 句式 + 验收点
FEATURE_CATALOG: List[Dict[str, Any]] = [
    {
        "key": "register",
        "title": "借用登记",
        "keywords": ["登记", "记录", "借走", "谁借"],
        "ears": "WHEN 实验室成员提交一条设备借用登记（借用人、设备、借出时间、预计归还时间），"
                "THE SYSTEM SHALL 持久化保存该记录并返回唯一登记编号",
        "acceptance": [
            "GIVEN 一张已登记的表, WHEN 借用人提交登记并填写四项必填信息, THEN 系统返回唯一编号且重新查询能看到该条",
            "GIVEN 登记提交缺任一必填项, WHEN 提交, THEN 系统拒绝保存并指出缺失字段",
        ],
        "task": ("借用登记", "实现登记命令/接口：校验必填项、写入存储、返回登记编号", "borrow"),
    },
    {
        "key": "query",
        "title": "设备空闲查询",
        "keywords": ["空闲", "查询", "查一下", "问人", "在不在"],
        "ears": "WHEN 用户按设备或时间段查询占用情况, THE SYSTEM SHALL 返回该设备的当前状态（空闲/借出）"
                "及占用人与预计归还时间",
        "acceptance": [
            "GIVEN 某设备存在未归还登记, WHEN 查询该设备, THEN 返回状态为借出并给出借用人与预计归还时间",
            "GIVEN 某设备无未归还登记, WHEN 查询该设备, THEN 返回状态为空闲",
        ],
        "task": ("空闲查询", "实现按设备/时间段查询占用状态，返回借用人、预计归还时间", "query"),
    },
    {
        "key": "notify",
        "title": "超期提醒",
        "keywords": ["提醒", "超期", "拖", "催"],
        "ears": "WHEN 某条登记的预计归还时间已过且设备仍未归还, THE SYSTEM SHALL 生成一条超期提醒"
                "（借用人、设备、超期天数）并在每次启动时列出",
        "acceptance": [
            "GIVEN 一条已超期未归还的登记, WHEN 运行提醒检查, THEN 输出该条超期提醒且包含超期天数",
            "GIVEN 全部登记均未超期, WHEN 运行提醒检查, THEN 不输出任何提醒",
        ],
        "task": ("超期提醒", "按预计归还时间扫描未归还登记，生成超期提醒清单", "notify"),
    },
    {
        "key": "approve",
        "title": "贵重设备审批",
        "keywords": ["审批", "批", "老师", "同意"],
        "ears": "WHEN 借用目标属于贵重设备清单, THE SYSTEM SHALL 在登记后置为待审批状态，"
                "仅在审批通过后才可标记为已借出",
        "acceptance": [
            "GIVEN 一台标记为贵重的设备, WHEN 提交借用登记, THEN 登记状态为待审批且不可直接借出",
            "GIVEN 一条待审批登记, WHEN 审批通过, THEN 状态变为已借出并记录审批人与时间",
        ],
        "task": ("审批流", "实现贵重设备清单与待审批/已批准状态流转，记录审批人与时间", "approve"),
    },
    {
        "key": "export",
        "title": "月度借用报表导出",
        "keywords": ["导出", "报表", "月底", "学院", "表格", "统计"],
        "ears": "WHEN 管理员选择月份并请求导出, THE SYSTEM SHALL 输出一份 CSV，"
                "按设备汇总借用次数与使用人清单",
        "acceptance": [
            "GIVEN 当月存在多条借用记录, WHEN 导出该月报表, THEN 生成的 CSV 每台设备一行且借用次数与明细一致",
            "GIVEN 当月没有任何借用记录, WHEN 导出, THEN 生成仅含表头的 CSV 而不是报错",
        ],
        "task": ("月度报表导出", "按月份聚合借用次数与使用人，输出 CSV（含表头，空月也要能导）", "report"),
    },
    # 下面两条是通用条目：换一份别的主题（比如社团活动报名）也能被识别出来，
    # 说明规则引擎不是把某一份样例写死在代码里
    {
        "key": "signup",
        "title": "活动报名",
        "keywords": ["报名", "接龙", "名额"],
        "ears": "WHEN 参与者报名某场活动, THE SYSTEM SHALL 校验名额余量并记录报名人信息，"
                "名额已满时明确拒绝",
        "acceptance": [
            "GIVEN 活动还有名额, WHEN 提交报名, THEN 报名成功且名单里能查到",
            "GIVEN 名额已满, WHEN 再提交报名, THEN 拒绝并提示名额已满",
        ],
        "task": ("活动报名", "实现报名校验（名额余量）与报名名单写入", "signup"),
    },
    {
        "key": "checkin",
        "title": "现场签到",
        "keywords": ["签到", "点名"],
        "ears": "WHEN 参与者到场签到, THE SYSTEM SHALL 在报名名单上标记到场并记录签到时间",
        "acceptance": [
            "GIVEN 一条有效报名, WHEN 完成签到, THEN 该条记录标记为已到场",
            "GIVEN 未报名的参与者, WHEN 尝试签到, THEN 提示不在名单内",
        ],
        "task": ("现场签到", "实现签到标记与签到时间记录，覆盖未报名拦截", "checkin"),
    },
]

# 视角附加项：这些不是原始需求里有的，第一轮会变成分歧点
EXTRA_FEATURES: Dict[str, Dict[str, str]] = {
    "backup": {"title": "数据每日备份", "detail": "工程视角建议加一层备份，防止登记表丢失"},
    "deploy": {"title": "一键部署脚本", "detail": "工程视角希望有一条命令起服务"},
    "audit": {"title": "操作审计日志", "detail": "风险视角要求所有写操作留痕"},
    "rbac": {"title": "权限分级", "detail": "风险视角要求借用人/审批人/管理员三角色分离"},
    "mobile": {"title": "手机端入口", "detail": "产品视角希望手机上也能登记"},
}


def _raw_text(raw_input: Dict[str, Any]) -> str:
    parts = [str(raw_input.get("title") or "")]
    parts += [str(x) for x in raw_input.get("raw_requirements") or []]
    return "\n".join(parts)


def _pick_features(raw_input: Dict[str, Any]) -> List[Dict[str, Any]]:
    text = _raw_text(raw_input)
    picked: List[Dict[str, Any]] = []
    for item in FEATURE_CATALOG:
        hit = next((kw for kw in item["keywords"] if kw in text), None)
        if hit:
            picked.append({**item, "keyword": hit})
    return picked


def _constraints(raw_input: Dict[str, Any]) -> List[str]:
    text = _raw_text(raw_input)
    out: List[str] = []
    if "旧" in text or "老" in text or "太老" in text:
        out.append("必须能在实验室现有旧电脑上运行，不依赖额外中间件")
    if "简单" in text or "别搞" in text or "跑起来" in text:
        out.append("优先最小可用版本，不引入数据库服务与容器")
    if "手机" in text:
        out.append("移动端只要求能通过浏览器访问，不要求原生 App")
    if not out:
        out.append("优先最小可用版本")
    return out


def _acceptance_for(picked: Sequence[Dict[str, Any]], extra: Sequence[str] = ()) -> List[str]:
    out: List[str] = []
    for item in picked:
        out.extend(item["acceptance"])
    out.extend(extra)
    return out


def _stable_id(prefix: str, text: str) -> str:
    """确定性编号：同一份输入两次跑得到同一个 spec_id（内置 hash() 带随机盐，不能用）。"""
    import hashlib
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:4].upper()
    return f"{prefix}-{digest}"


class OfflinePlanner:
    """规则版规划器：接口与 LlmPlanner 完全一致，pipeline 不需要知道用的是哪个。"""

    is_live = False
    mode = "offline"
    model = "offline-rule-engine"

    def __init__(self, cfg: Dict[str, Any]):
        self.cfg = cfg

    # ------------------------------------------------------------ 一、候选方案
    def propose_solutions(self, raw_input: Dict[str, Any],
                          ctx: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        picked = _pick_features(raw_input)
        constraints = _constraints(raw_input)
        title = str(raw_input.get("title") or "未命名项目")
        round_no = int((ctx or {}).get("round") or 1)

        if round_no == 1:
            product_keys = {f["key"] for f in picked}
        else:
            # 第二轮起：分歧账本里凡能追溯到原始需求的条目，全体采纳；
            # 追溯不到的（备份/审计/权限/手机端）放弃并写进非目标
            product_keys = {f["key"] for f in picked}

        def build(solution_id: str, persona: str, keys: Sequence[str],
                  extras: Sequence[str], goal: str,
                  extra_constraints: Sequence[str], extra_non_goals: Sequence[str],
                  extra_acceptance: Sequence[str]) -> Dict[str, Any]:
            feats = [f for f in picked if f["key"] in keys]
            features = [{"title": f["title"], "detail": f["ears"]} for f in feats]
            features += [{"title": EXTRA_FEATURES[k]["title"], "detail": EXTRA_FEATURES[k]["detail"]}
                         for k in extras if k in EXTRA_FEATURES]
            return {
                "solution_id": solution_id,
                "persona": persona,
                "goal": goal,
                "features": features,
                "constraints": constraints + [c for c in extra_constraints],
                "non_goals": list(extra_non_goals),
                "acceptance": _acceptance_for(feats, extra_acceptance),
                "open_questions": [],
            }

        all_keys = [f["key"] for f in picked]
        base_goal = f"做一个{title}工具，让借用这件事可登记、可查、可追责"

        if round_no == 1:
            no_notify_export = [k for k in all_keys if k not in ("notify", "export")]
            no_export_mobile = [k for k in all_keys if k not in ("export",)]
            return [
                build(
                    "S1", "产品视角", all_keys,
                    ["mobile"] if "手机" in _raw_text(raw_input) else [],
                    base_goal + "，手机上也能用",
                    [], ["暂不做数据统计大屏"],
                    ["GIVEN 一位没参加过培训的成员, WHEN 打开登记入口, THEN 无需看文档即可完成一次登记"],
                ),
                build(
                    "S2", "交付工程视角", no_notify_export,
                    ["backup", "deploy"],
                    f"用最小成本交付一个{title}的可运行版本，先保证登记与查询两条主链路",
                    ["需要有自动化测试与一条命令的启动方式"],
                    ["暂不做超期提醒与月度报表，二期再加"],
                    ["GIVEN 一台干净机器, WHEN 执行启动命令, THEN 服务在一条命令内可用"],
                ),
                build(
                    "S3", "风险与运维视角", no_export_mobile,
                    ["audit", "rbac"],
                    f"{title}系统要在可追责的前提下支撑登记、查询与审批",
                    ["所有写操作必须留下操作人与时间"],
                    ["暂不做月度报表", "暂不做手机端"],
                    ["GIVEN 任意一次写操作, WHEN 查看审计记录, THEN 能看到操作人、动作与时间"],
                ),
            ]

        # 第二轮起：口径统一，三条方案在功能范围上完全一致
        merged_non_goals = ["数据统计大屏暂不做", "原生手机 App 暂不做"]
        if any("备份" in d.get("topic", "") for d in (ctx or {}).get("disputes", [])):
            merged_non_goals.append("每日自动备份暂不做，先靠导出留存")
        if any("审计" in d.get("topic", "") for d in (ctx or {}).get("disputes", [])):
            merged_non_goals.append("分角色权限与审计日志暂不做，先用简单口令区分审批人")
        goals = [
            base_goal,
            f"{title}：以登记与查询为主链路，审批、提醒、报表按需接上",
            f"{title}在可追责的前提下完成登记、查询、审批、提醒与月度导出",
        ]
        return [
            build(f"S{i+1}", persona, all_keys, [], goals[i],
                  [], merged_non_goals[:],
                  ["GIVEN 一轮完整借还流程, WHEN 依次执行登记、查询、审批、归还、导出, THEN 每一步都能查到对应记录"])
            for i, persona in enumerate(("产品视角", "交付工程视角", "风险与运维视角"))
        ]

    # ------------------------------------------------------------ 二、需求规格
    def synthesize_requirement(self, chosen: Dict[str, Any], raw_input: Dict[str, Any],
                               ledger: Sequence[Dict[str, Any]],
                               status: str = "converged",
                               findings: Optional[Sequence[Dict[str, Any]]] = None) -> Dict[str, Any]:
        picked = _pick_features(raw_input)
        by_title = {f["title"]: f for f in picked}
        requirements: List[Dict[str, Any]] = []
        for i, feat in enumerate(chosen.get("features", []), start=1):
            catalog = by_title.get(feat["title"])
            ears = catalog["ears"] if catalog else (
                f"WHEN 用户使用「{feat['title']}」, THE SYSTEM SHALL {feat.get('detail') or feat['title']}"
            )
            acceptance = list(catalog["acceptance"]) if catalog else [
                f"GIVEN 「{feat['title']}」已就绪, WHEN 按正常路径使用, THEN 结果符合描述"
            ]
            requirements.append({
                "id": f"R{i}",
                "title": feat["title"],
                "ears": ears,
                "priority": "must",
                "source": f"原始需求关键词：{catalog['keyword']}" if catalog else "收敛方案",
                "acceptance": acceptance,
            })
        if len(requirements) < int(self.cfg.get("min_requirements", 3)):
            raise RuntimeError(
                f"收敛方案只产出 {len(requirements)} 条需求，少于要求的 "
                f"{self.cfg.get('min_requirements')} 条；请检查输入需求是否太少"
            )
        open_items = [f"{d['id']} {d['topic']}（{d['facet_label']}，只有 {'/'.join(d['holders'])} 支持）"
                      for d in ledger if d.get("status") == "open"]
        return {
            "spec_id": _stable_id("REQ", str(raw_input.get("title"))),
            "title": str(raw_input.get("title") or "未命名项目"),
            "goal": chosen.get("goal", ""),
            "background": "由零散需求经多轮讨论收敛而来。" + (
                "有未决分歧，已列入未决项。" if open_items else "各视角已就口径达成一致。"),
            "requirements": requirements,
            "constraints": chosen.get("constraints", []),
            "non_goals": chosen.get("non_goals", []),
            "open_items": open_items,
            "status": status,
        }

    # ------------------------------------------------------------ 三、设计规格
    def design_tasks(self, requirement: Dict[str, Any], cfg: Dict[str, Any],
                     findings: Optional[Sequence[Dict[str, Any]]] = None,
                     previous: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        reqs = requirement["requirements"]
        by_title = {r["title"]: r["id"] for r in reqs}
        picked = {f["title"]: f for f in FEATURE_CATALOG}

        tasks: List[Dict[str, Any]] = [{
            "task_id": "T1",
            "name": "数据模型与本地存储",
            "module": "store",
            "kind": "code",
            "depends_on": [],
            "description": "定义设备、借用登记、审批记录三类数据；用 SQLite 单文件落盘，"
                           "提供读写函数与建表迁移入口",
            "requirement_refs": [],
            "acceptance": ["GIVEN 空目录, WHEN 首次启动, THEN 自动建表且不报错"],
            "verification": "pytest tests/test_store.py",
            "effort": "M",
        }]
        # 依赖按「功能 key 或 @store」写，落成 task_id 时再翻译，避免手写序号
        deps_map: Dict[str, List[str]] = {
            "register": ["@store"],
            "query": ["@store"],
            "approve": ["@store", "register"],
            "notify": ["register"],
            "export": ["register", "query"],
            "signup": ["@store"],
            "checkin": ["signup"],
        }
        task_of: Dict[str, str] = {}
        next_id = 2
        for catalog in FEATURE_CATALOG:
            rid = by_title.get(catalog["title"])
            if not rid:
                continue
            tid = f"T{next_id}"
            task_of[catalog["key"]] = tid
            name, desc, module = catalog["task"]
            deps = []
            for ref in deps_map.get(catalog["key"], ["@store"]):
                if ref == "@store":
                    deps.append("T1")
                elif ref in task_of:  # 依赖的功能点这份输入里没识别到，就不挂它
                    deps.append(task_of[ref])
            tasks.append({
                "task_id": tid,
                "name": name,
                "module": module,
                "kind": "code",
                "depends_on": deps,
                "description": desc,
                "requirement_refs": [rid],
                "acceptance": list(catalog["acceptance"]),
                "verification": f"pytest tests/test_{module}.py",
                "effort": "M",
            })
            next_id += 1

        all_dev = [t["task_id"] for t in tasks if t["module"] not in ("test", "docs")]
        tasks.append({
            "task_id": f"T{next_id}",
            "name": "端到端测试与验收脚本",
            "module": "test",
            "kind": "test",
            "depends_on": all_dev,
            "description": "覆盖登记→查询→审批→归还→导出的完整链路，同时覆盖必填校验与空月份导出",
            "requirement_refs": [r["id"] for r in reqs],
            "acceptance": ["GIVEN 全部功能已实现, WHEN 执行测试命令, THEN 全部用例通过"],
            "verification": "pytest tests/",
            "effort": "M",
        })
        next_id += 1
        tasks.append({
            "task_id": f"T{next_id}",
            "name": "启动入口与使用说明",
            "module": "docs",
            "kind": "docs",
            "depends_on": [f"T{next_id - 1}"],
            "description": "提供一条命令启动的入口与 README，写明数据文件位置与常见问题",
            "requirement_refs": [],
            "acceptance": ["GIVEN 一份仓库副本, WHEN 按 README 操作, THEN 能完成一次登记与一次导出"],
            "verification": "python -m app --help 可执行",
            "effort": "S",
        })
        return {
            "spec_id": "SPEC-001",
            "title": requirement["title"],
            "goal": requirement["goal"],
            "tasks": tasks,
            "acceptance": [f"{t['task_id']} 通过：{t['verification']}" for t in tasks],
            "milestones": [
                "M1 存储与登记可跑（T1-T2）",
                "M2 查询与审批可跑（T3-T4）",
                "M3 提醒与报表（T5-T6）",
                "M4 测试与交付（T7-T8）",
            ],
        }

    # ------------------------------------------------------------ 四、评审
    def judge_design(self, design: Dict[str, Any], requirement: Dict[str, Any]) -> Dict[str, Any]:
        tasks = design.get("tasks", [])
        has_test = any(t.get("module") == "test" or t.get("kind") == "test" for t in tasks)
        has_verify = all(t.get("verification") for t in tasks)
        covered = {r for t in tasks for r in t.get("requirement_refs", [])}
        missing = [r["id"] for r in requirement.get("requirements", []) if r["id"] not in covered]
        dimensions = {
            "完整性": 9 if not missing else 6,
            "可执行性": 9 if has_verify else 6,
            "可测试性": 9 if has_test else 5,
            "一致性": 9 if design.get("goal") == requirement.get("goal") else 7,
            "风险控制": 8 if any(t.get("kind") == "test" for t in tasks) else 6,
        }
        score = round(sum(dimensions.values()) / len(dimensions), 2)
        findings = []
        if missing:
            findings.append({"severity": "blocker", "target": ",".join(missing),
                             "message": f"需求 {missing} 没有对应任务，设计不完整",
                             "fix": "为缺失需求补任务并挂上 requirement_refs"})
        if not has_test:
            findings.append({"severity": "major", "target": "-",
                             "message": "没有任何测试任务，无法验收", "fix": "补一条端到端测试任务"})
        if not has_verify:
            findings.append({"severity": "major", "target": "-",
                             "message": "存在没有验证方式的任务", "fix": "为每个任务补 verification 命令"})
        return {"score": score, "dimensions": dimensions, "findings": findings,
                "summary": ("结构检查全部通过，任务粒度与验收方式可施工。"
                            if not findings else
                            f"存在 {len(findings)} 个问题，其中阻塞项 "
                            f"{sum(1 for f in findings if f['severity'] == 'blocker')} 个。")}


def build(cfg: Dict[str, Any]) -> OfflinePlanner:
    return OfflinePlanner(cfg)
