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
    {
        # 通用条目：任何「有名单、要统计人数」的场景都成立，不绑定具体主题。
        # 加它是为了让「报名 + 签到 + 统计人数」这类输入能凑齐 3 条精确功能点，
        # 不必靠「把背景叙述抬成功能点」硬凑。
        "key": "roster",
        "title": "名单与人数统计",
        "keywords": ["统计", "汇总", "名单", "人数", "明细"],
        "ears": "WHEN 组织者查看名单或按条件统计人数, THE SYSTEM SHALL 逐条列出关键字段并给出总数，支持导出",
        "acceptance": [
            "GIVEN 已有若干条记录, WHEN 打开名单视图, THEN 逐条列出关键字段且总数与记录条数一致",
            "GIVEN 一条记录都没有, WHEN 统计人数, THEN 返回 0 而不是报错或空白页",
        ],
        "task": ("名单与人数统计", "实现名单列表与人数汇总（总数 + 明细），空数据返回 0", "roster"),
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


# 「这条不做」的口吻：这类原始需求不进功能点，进非目标（明说不做，比悄悄丢掉好）
_EXCLUDED_HINTS = ("不用管", "不做", "别做", "暂不", "先不", "不考虑", "别管", "无需", "不必")
# 「这条是真要求」的口吻：补足功能点下限时优先把它们抬成功能点，背景叙述往后排
_NEED_MARKERS = ("要能", "能不能", "最好", "希望", "需要", "应该", "别让", "得能")


def _raw_text(raw_input: Dict[str, Any]) -> str:
    parts = [str(raw_input.get("title") or "")]
    parts += [str(x) for x in raw_input.get("raw_requirements") or []]
    return "\n".join(parts)


def _is_excluded(line: str) -> bool:
    return any(hint in line for hint in _EXCLUDED_HINTS)


def _lines(raw_input: Dict[str, Any]) -> List[str]:
    return [str(x).strip() for x in raw_input.get("raw_requirements") or [] if str(x).strip()]


def _pick_features(raw_input: Dict[str, Any]) -> List[Dict[str, Any]]:
    """按目录识别功能点，要求**至少两个不同关键词**同时命中。

    单个通用词命中不能算数：社团报名里「提前提醒我一下」（说的是场地）会命中
    「提醒」，于是掺进一条「超期提醒（设备未归还）」；「统计人数」会命中「统计」，
    掺进「月度借用报表导出」。两条假功能一眼就看出是硬凑。
    """
    text = _raw_text(raw_input)
    picked: List[Dict[str, Any]] = []
    for item in FEATURE_CATALOG:
        hits = [kw for kw in item["keywords"] if kw in text]
        if len(hits) >= 2:
            picked.append({**item, "keyword": hits[0], "hits": hits})
    return picked


# 兜底标题用的前缀/虚词：这些词开头会让功能点名字变成「希望能…」，去掉更好认
_TITLE_PREFIX = ("我们", "我", "希望", "需要", "想要", "要求", "应该", "最好",
                 "系统", "这个系统", "另外", "还有", "而且")
_TITLE_SPLIT = re.compile(r"[，,。；;：:！!？?、\n]")


def _generic_title(line: str) -> str:
    """把一条口语需求压成一个能当功能点名字的短语。

    规则引擎不认这份输入的主题时用它兜底：宁可名字糙一点，
    也不能因为「没见过这个主题」就整条链跑不动。
    """
    text = _TITLE_SPLIT.sub("｜", str(line).strip()).split("｜")[0].strip()
    text = text.strip("。；;,.，！!?？ ")
    for prefix in _TITLE_PREFIX:
        if text.startswith(prefix) and len(text) > len(prefix):
            text = text[len(prefix):].strip("：:，, ")
            break
    return (text[:14] or str(line).strip()[:14] or "未命名功能")


def _fallback_features(raw_input: Dict[str, Any], limit: int = 8,
                       lines: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
    """目录里认不出来时的通用兜底：一条原始需求 → 一个功能点。

    产出会被 _pick_features 的调用方合并使用，并在需求规格里标成
    source=「原始需求（规则引擎兜底）」、把验收细化写进未决项——
    不假装这是模板校订过的标准条目。

    不按条数截断到刚够用：丢需求比任务多更难解释，上限只防御性设 8 条
    （再多作业2 的 12 任务上限也装不下，多出来的会列进未决项）。

    lines 给了就只处理这几条（用于「目录已覆盖一部分、剩下几条要兜底」）。
    """
    out: List[Dict[str, Any]] = []
    seen: set[str] = set()
    pool = [str(x).strip() for x in lines] if lines is not None else _lines(raw_input)
    for i, line in enumerate(pool, start=1):
        if not line or _is_excluded(line):
            continue
        title = _generic_title(line)
        if title in seen:
            continue
        seen.add(title)
        out.append({
            "key": f"generic-{i}",
            "title": title,
            "keywords": [],
            "fallback": True,
            "source_line": str(line),
            "ears": f"WHEN 用户触发「{title}」, THE SYSTEM SHALL {str(line).strip().rstrip('。')}",
            "acceptance": [
                f"GIVEN 「{title}」入口可访问, WHEN 按原始需求「{str(line).strip()}」走一遍主路径, "
                f"THEN 返回成功结果且能在列表中查到这一次记录",
                f"GIVEN 必填项缺失或输入非法, WHEN 再次提交「{title}」, "
                f"THEN 拒绝保存并指出具体缺哪一项",
            ],
            "task": (f"实现「{title}」",
                     f"按原始需求「{str(line).strip()}」实现该功能，含正常路径与非法输入处理",
                     f"feature_{i}"),
        })
        if len(out) >= limit:
            break
    return out


def _picked_features(raw_input: Dict[str, Any], min_need: int) -> List[Dict[str, Any]]:
    """目录识别为主干，剩下的原始需求用通用兜底补上，明确不做的进非目标。

    三个要点：
    1. 兜底时**不**在凑够 min_need 就停——那样后面的原始需求会静默消失
       （曾把「打烊后能看当天卖了多少」整条丢掉）。
    2. 目录只认出一部分时，不再整块放弃：目录命中留下，没被关键词覆盖到的原始需求
       补成通用功能点。以前是「不足 min_need 就全退回兜底」，结果社团报名这类
       明明有「报名/签到」两条精确条目的输入，被换成一堆口语标题。
    3. 目录已覆盖住主题、只是条数不到 min_need 时（社团报名只剩报名+签到），
       按「要求口吻优先、句子更长优先」把被覆盖的行抬成通用功能点补到下限——
       宁可多一条粗糙的功能点，也不要因为只有 2 条把整条链卡在结构校验上。
    """
    lines = _lines(raw_input)
    usable = [l for l in lines if not _is_excluded(l)]
    # 输入条数本身就少于下限时，别要求「至少 3 条」——那只能靠编
    need = min(min_need, max(1, len(usable)))

    picked = _pick_features(raw_input)
    if len(picked) >= need:
        return picked

    keywords = [kw for item in picked for kw in item["keywords"]]
    uncovered = [l for l in usable if not any(kw in l for kw in keywords)]
    feats = picked + _fallback_features(raw_input, lines=uncovered)
    if len(feats) >= need:
        return feats

    # 还不够：把已被目录覆盖的行按「像不像一条真要求」排序，逐条抬成通用功能点
    have = {item["title"] for item in feats}
    ordered = sorted(usable, key=lambda l: (0 if any(m in l for m in _NEED_MARKERS) else 1, -len(l)))
    for line in ordered:
        if len(feats) >= need:
            break
        one = _fallback_features(raw_input, lines=[line])
        if one and one[0]["title"] not in have:
            feats.append(one[0])
            have.add(one[0]["title"])
    return feats


def _excluded_lines(raw_input: Dict[str, Any]) -> List[str]:
    """原始需求里明确说「不做」的那几条——它们要进非目标，不能当功能点。"""
    return [line for line in _lines(raw_input) if _is_excluded(line)]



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


def _frontend_task(task_id: str, requirement: Dict[str, Any],
                   frontend: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """前端界面任务：样式按固定设计系统写死，不让实现方自由发挥。

    这条任务承接需求规格里那条「固定前端样式」，描述里点名要用的 token，
    程序校验（frontend_spec.validate_frontend）会反过来核对它有没有真用上。
    """
    import frontend_spec as frontend_mod
    contract = frontend or requirement.get("frontend") or frontend_mod.build()
    system_id = contract.get("id", frontend_mod.DESIGN_SYSTEM_ID)
    tokens = [row["token"] for row in frontend_mod.token_table(contract)]
    named = "、".join(tokens[:12])
    return {
        "task_id": task_id,
        "name": "前端界面与设计系统落地",
        "module": "ui",
        "kind": "code",
        "depends_on": [],
        "description": (
            f"按固定设计系统 {system_id} 实现界面层（契约指纹 {contract.get('fingerprint', '')}）：\n"
            f"1. 颜色/圆角/阴影/字体/动效一律取自 frontend-spec.json 的 token，"
            f"实现里不许出现裸色值；本项目用到的 token 包括 {named} 等；\n"
            f"2. 骨架按 .app 两栏布局：左侧栏宽 var(--sidebar-w)，右侧主区，"
            f"顶栏 .topbar 固定，内容区居中留白；\n"
            f"3. 玻璃表面必须同时有半透明底色与 backdrop-filter: blur(var(--glass-blur))；\n"
            f"4. 浅色与深色两套主题成对声明每个颜色 token，切换主题只改变量不改结构；\n"
            f"5. 图标用内联 SVG（1.7px 描边），不引第三方图标库与外部字体；\n"
            f"6. 直接引用 assets/design-system.css 这份样式资产，不要另写一套。"
        ),
        "requirement_refs": [],
        "acceptance": [
            "GIVEN 打开任一界面, WHEN 统计该界面声明的颜色值, "
            "THEN 全部来自 frontend-spec.json 的 CSS 变量且没有硬编码色值",
            "GIVEN 在浅色主题与深色主题之间切换, WHEN 任一界面重新渲染, "
            "THEN 表面、边框与文字颜色全部随主题变量变化且布局尺寸保持不变",
        ],
        "verification": "pytest tests/test_frontend_tokens.py",
        "effort": "M",
    }


class OfflinePlanner:
    """规则版规划器：接口与 LlmPlanner 完全一致，pipeline 不需要知道用的是哪个。"""

    is_live = False
    mode = "offline"
    model = "offline-rule-engine"

    def __init__(self, cfg: Dict[str, Any]):
        self.cfg = cfg

    # ------------------------------------------------------------ 零、提示词结构化
    def structure_prompt(self, raw_input: Dict[str, Any],
                         cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """把零散想法整理成结构化简报（规则版，与讨论环节同一套取词逻辑）。"""
        import prompt_structuring
        return prompt_structuring.offline_brief(raw_input)

    # ------------------------------------------------------------ 一、候选方案
    def propose_solutions(self, raw_input: Dict[str, Any],
                          ctx: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        picked = _picked_features(raw_input, int(self.cfg.get("min_requirements", 3)))
        constraints = _constraints(raw_input)
        # 原始需求里明说「不用管/先不做」的，进非目标——这样溯源表上它也有交代
        blocked = [f"原始需求明确不做：{line}" for line in _excluded_lines(raw_input)]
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
                "non_goals": list(extra_non_goals) + blocked,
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
        picked = _picked_features(raw_input, int(self.cfg.get("min_requirements", 3)))
        by_title = {f["title"]: f for f in picked}
        requirements: List[Dict[str, Any]] = []
        fallback_titles: List[str] = []
        for i, feat in enumerate(chosen.get("features", []), start=1):
            catalog = by_title.get(feat["title"])
            if catalog and catalog.get("fallback"):
                fallback_titles.append(feat["title"])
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
                "source": (f"原始需求（规则引擎兜底）「{catalog['source_line']}」"
                           if catalog and catalog.get("fallback")
                           else (f"原始需求关键词：{catalog['keyword']}" if catalog else "收敛方案")),
                "acceptance": acceptance,
            })
        min_req = min(int(self.cfg.get("min_requirements", 3)),
                      max(1, len(raw_input.get("raw_requirements") or [])))
        if len(requirements) < min_req:
            raise RuntimeError(
                f"收敛方案只产出 {len(requirements)} 条需求，少于要求的 {min_req} 条；"
                f"请检查输入需求是否太少"
            )
        open_items = [f"{d['id']} {d['topic']}（{d['facet_label']}，只有 {'/'.join(d['holders'])} 支持）"
                      for d in ledger if d.get("status") == "open"]
        if fallback_titles:
            # 兜底条目要明说自己是兜底，别让人以为这是规则引擎校订过的标准口径
            open_items.append(
                "以下需求的验收标准由规则引擎兜底生成，需人工细化到可判定："
                + "、".join(fallback_titles)
                + "（该主题不在规则引擎的功能目录内；接真实模型跑 live 会得到更贴题的写法）")
            # 纯兜底场景下「一条原文 = 一个功能点」，可以直接核对有没有原文被丢掉
            if all(item.get("fallback") for item in by_title.values()):
                adopted = {by_title[f["title"]]["source_line"]
                           for f in chosen.get("features", [])
                           if f["title"] in by_title and by_title[f["title"]].get("fallback")}
                dropped = [str(line).strip() for line in raw_input.get("raw_requirements") or []
                           if str(line).strip() and str(line).strip() not in adopted]
                if dropped:
                    open_items.append(
                        f"以下 {len(dropped)} 条原始需求未进入需求条目，需确认是放弃还是补回："
                        + "；".join(f"「{d}」" for d in dropped))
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
            "description": "按需求定义数据实体与字段；用 SQLite 单文件落盘，"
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

        # 目录里没有的需求（兜底生成的）也要有任务承接，否则覆盖矩阵会缺项、评审会当真阻塞
        covered = {ref for t in tasks for ref in t.get("requirement_refs", [])}
        for req in reqs:
            if req["id"] in covered:
                continue
            if req.get("origin") == "design-system":
                continue  # 前端界面由下面的固定设计系统任务统一承接，不走通用兜底
            slug = req["id"].lower()
            tasks.append({
                "task_id": f"T{next_id}",
                "name": f"实现「{req['title']}」",
                "module": f"feature_{slug}",
                "kind": "code",
                "depends_on": ["T1"],
                "description": req.get("ears") or req["title"],
                "requirement_refs": [req["id"]],
                "acceptance": list(req.get("acceptance") or [
                    "GIVEN 功能已实现, WHEN 走一遍主路径, THEN 结果符合需求描述"]),
                "verification": f"pytest tests/test_feature_{slug}.py",
                "effort": "M",
            })
            all_dev.append(f"T{next_id}")
            next_id += 1

        # 前端界面任务：需求规格里那条「固定前端样式」由它承接，
        # 样式按设计系统写死，界面才不会每次都不一样。
        frontend_req = next((r for r in reqs if r.get("origin") == "design-system"), None)
        if frontend_req:
            ui = _frontend_task(f"T{next_id}", requirement)
            ui["requirement_refs"] = [frontend_req["id"]]
            tasks.append(ui)
            all_dev.append(ui["task_id"])
            next_id += 1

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
        # 里程碑按实际波次生成：硬写「M1 T1-T2」遇到任务数变化就对不上了
        try:
            from design import topological_waves
            waves, _ = topological_waves(tasks)
        except Exception:  # noqa: BLE001 - 算不出波次也不该让设计生成失败
            waves = [[t] for t in tasks]
        return {
            "spec_id": "SPEC-001",
            "title": requirement["title"],
            "goal": requirement["goal"],
            "tasks": tasks,
            "acceptance": [f"{t['task_id']} 通过：{t['verification']}" for t in tasks],
            "milestones": [
                f"第 {i} 波（{len(w)} 个任务可并行）：{'、'.join(w)}"
                for i, w in enumerate(waves, start=1)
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
